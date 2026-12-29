"""Réparations (registre des problèmes de HA) : création, effacement, contrôles périodiques.

`signaler` crée ou met à jour une réparation d'identifiant stable ; `effacer` la retire quand le problème disparaît.
`async_controler` recalcule tous les problèmes de configuration (logique pure dans `controles.py`) et efface ceux qui ont
disparu. Les textes sont dans `translations/fr.json` (section `issues`) ; les corrections depuis l'écran sont dans
`repairs.py`. Une réparation ne coupe jamais le chauffage : elle explique et propose une correction."""
import copy
import datetime as dt
import json
import logging
import pathlib
import re
from datetime import timedelta

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import config_modele, controles, descriptions, exploitation, flux_pur, langues, mise_en_service, pac, radiateurs_electriques, reglages_conseilles
from .const import CLE_MODE, DOMAIN, MODE_ACTIF
from .moteur import chauffage_fiche, correspondance

_LOGGER = logging.getLogger(__name__)
DUREE = re.compile(r"\d+ h")                    # « 5 h » dans une réparation est une durée, jamais une heure

# Les entités de HA (ZHA, intégrations lentes) apparaissent parfois longtemps après le démarrage : on ne juge
# qu'une « entité disparue » 2 minutes après le démarrage de HA, puis toutes les 30 minutes.
DELAI_PREMIER_CONTROLE_S = 120
PERIODE_CONTROLE = timedelta(minutes=30)
# Réparations signalées par d'autres modules (tableau de bord, mise à jour du code, arrêt de sécurité) : le contrôle
# périodique n'y touche pas ; il n'efface que `controles.IDS_GERES` et `controles.PREFIXES_GERES`.
IDS_EXTERNES = (controles.ID_TABLEAU,)
# Les réparations d'exploitation sont aussi recalculées quand le moteur publie, au plus une fois par minute.
DELAI_MINIMUM_EXPLOITATION = timedelta(minutes=1)
NOM_REGULATEUR = correspondance.PREFIXE_INTERNE + "regulateur"
NOM_PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
NOMS_SURVEILLES = (NOM_REGULATEUR, NOM_PERTURBATION)
# Clés de `hass.data` (séparées de `hass.data[DOMAIN]`, qui appartient au cycle de vie de l'intégration).
CLE_LIBELLES = DOMAIN + "_libelles_ecran"
CLE_DEBUTS = DOMAIN + "_debuts_moteur"


def signaler(hass: HomeAssistant, identifiant, cle_traduction, avertissement=True, *, corrigeable=False, data=None,
             **marqueurs):
    """Crée ou met à jour une réparation, dans la langue de Home Assistant. `corrigeable` : un « fix flow » existe (`repairs.py`, `data` lui est remis)."""
    traduire = langues.de(hass, DOMAIN)
    ir.async_create_issue(
        hass, DOMAIN, identifiant, is_fixable=bool(corrigeable), data=data,
        severity=ir.IssueSeverity.WARNING if avertissement else ir.IssueSeverity.ERROR,
        translation_key=cle_traduction, translation_placeholders={
            k: str(v) if DUREE.fullmatch(str(v)) else traduire(str(v)) for k, v in marqueurs.items()} or None)


def effacer(hass: HomeAssistant, identifiant):
    ir.async_delete_issue(hass, DOMAIN, identifiant)


def effacer_tout(hass: HomeAssistant):
    """À la suppression de l'intégration : plus aucune réparation du domaine."""
    registre = ir.async_get(hass)
    for (domaine, identifiant) in list(registre.issues):
        if domaine == DOMAIN:
            ir.async_delete_issue(hass, DOMAIN, identifiant)


def _ids_existants(hass):
    registre = ir.async_get(hass)
    res = []
    for (domaine, identifiant) in registre.issues:
        if domaine == DOMAIN:
            res.append(identifiant)
    return res


def sous_entrees_de(entry):
    res = []
    for s in entry.subentries.values():
        res.append({"subentry_type": s.subentry_type, "title": s.title, "unique_id": s.unique_id,
                    "data": copy.deepcopy(dict(s.data))})
    return res


def _lire_libelles():
    """Libellés d'écran lus dans la traduction française (exécuteur : lecture de fichier)."""
    chemin = pathlib.Path(__file__).parent / "translations" / "fr.json"
    return controles.libelles_depuis_traduction(json.loads(chemin.read_text(encoding="utf-8")))


def _noms_commandes_concurrentes(hass: HomeAssistant, entites):
    """Noms d'usage des automatisations et scripts qui utilisent l'une de ces entités (jamais d'identifiant)."""
    try:
        from homeassistant.components import automation, script
    except ImportError:
        return []
    noms = []
    for entite in entites:
        trouves = list(automation.automations_with_entity(hass, entite)) + list(script.scripts_with_entity(hass, entite))
        for identifiant in trouves:
            etat = hass.states.get(identifiant)
            nom = etat.name if etat is not None else identifiant.split(".", 1)[-1].replace("_", " ")
            if nom not in noms:
                noms.append(nom)
    return noms


def _entites_commandees(options, sous):
    """Le relais de la chaudière (s'il y en a un) et chaque tête : ce que le chauffage commande."""
    entites = []
    chaudiere = (options or {}).get("chaudiere")
    if isinstance(chaudiere, dict) and chaudiere.get("commande") != "aucune" and chaudiere.get("relais"):
        entites.append(chaudiere["relais"])
    for s in sous:
        if s.get("subentry_type") != config_modele.TYPE_PIECE:
            continue
        for tete in (s.get("data") or {}).get("tetes") or []:
            if isinstance(tete, dict) and tete.get("entite") and tete["entite"] not in entites:
                entites.append(tete["entite"])
        for relais in (s.get("data") or {}).get("relais_radiateurs") or []:       # radiateurs électriques
            if isinstance(relais, str) and relais not in entites:
                entites.append(relais)
        for unite in pac.unites_de_piece(s.get("data")):                          # pompe à chaleur
            if unite not in entites:
                entites.append(unite)
    return entites


def etat_exploitation(hass: HomeAssistant, entry, options=None, sous=None):
    """Relevé de ce que `exploitation.py` juge (états publiés du moteur, automatisations, fuseaux)."""
    moteur = getattr(entry, "runtime_data", None)
    options = options if options is not None else copy.deepcopy(dict(entry.options))
    sous = sous if sous is not None else sous_entrees_de(entry)
    maintenant = dt_util.utcnow()
    etat = {"actif": entry.options.get(CLE_MODE) == MODE_ACTIF, "demarre": False, "regulateur": None, "erreurs": [],
            "debut": hass.data.get(CLE_DEBUTS, {}).get(entry.entry_id), "fuseau": dt_util.get_default_time_zone(),
            "perturbation": {"on": False, "depuis": None}, "concurrentes": [],
            "electrique": radiateurs_electriques.est_electrique(options), "pac": pac.est_pac(options),
            "decalage_systeme": dt.datetime.now().astimezone().utcoffset(), "decalage_ha": dt_util.now().utcoffset()}
    if moteur is not None:
        etat["demarre"] = bool(moteur.demarre)
        etat["regulateur"] = moteur.attributs(NOM_REGULATEUR)
        etat["erreurs"] = moteur.erreurs.liste()
        valeur = moteur.bus.lire_reglage(NOM_PERTURBATION)
        pilote = getattr(moteur, "pac", None)
        # Pompe à chaleur : une pause posée par le pilote (climatisation, consigne tenue) est normale et se lève seule.
        if valeur is not None and str(valeur) == "on" and not (pilote is not None and pilote.pause_apprentissage):
            etat["perturbation"] = {"on": True, "depuis": getattr(valeur, "last_changed", None)}
    if etat["actif"]:
        etat["concurrentes"] = _noms_commandes_concurrentes(hass, _entites_commandees(options, sous))
    return etat


def problemes_exploitation(hass: HomeAssistant, entry, options=None, sous=None):
    """Problèmes d'exploitation actuels (verrou, moteur, minuterie, apprentissage, automatisations, fuseau)."""
    etat = etat_exploitation(hass, entry, options, sous)
    return exploitation.problemes(etat, dt_util.utcnow())


def valeurs_reglages_surveilles(moteur):
    """{suffixe: valeur} des réglages chiffrés surveillés (`reglages_conseilles.SURVEILLES`), lus dans le moteur."""
    valeurs = {}
    if moteur is None:
        return valeurs
    for ligne in descriptions.NOMBRES:
        if reglages_conseilles.conseillee(ligne[0]) is not None:
            valeurs[ligne[0]] = moteur.valeur(ligne[1])
    return valeurs


def problemes_reglages(moteur, type_chauffage=None):
    """Réparation « réglage plus bas que conseillé » (avertissement, non bloquante)."""
    return reglages_conseilles.probleme(reglages_conseilles.utiles(valeurs_reglages_surveilles(moteur), type_chauffage),
                                        type_chauffage in (True, "electrique"))


def async_controler_reglages(hass: HomeAssistant, entry):
    """Recalcule seulement la réparation des réglages sous leur valeur conseillée (appelé quand une valeur change)."""
    problemes = problemes_reglages(getattr(entry, "runtime_data", None), radiateurs_electriques.type_chauffage(entry.options))
    if problemes:
        for p in problemes:
            _signaler_probleme(hass, entry, p)
    elif controles.ID_REGLAGE_BAS in _ids_existants(hass):
        effacer(hass, controles.ID_REGLAGE_BAS)


def _problemes_detection(hass: HomeAssistant, sous):
    """Re-détection des appareils (lot S3) : changements de capacités ou d'entités depuis la configuration."""
    from . import capacites
    from .flux_outils import collecter_registres
    pieces = [s for s in sous if s.get("subentry_type") == config_modele.TYPE_PIECE]
    if not pieces:
        return []
    registres = collecter_registres(hass)
    ecarts = []
    for s in pieces:
        ecarts += capacites.ecarts(s["data"], registres)
    return controles.problemes_detection(ecarts, sous)


def calculer_problemes(hass: HomeAssistant, entry, avec_entites=True):
    """Liste des problèmes actuels (voir `controles.py`)."""
    options = copy.deepcopy(dict(entry.options))
    sous = sous_entrees_de(entry)
    fiche = config_modele.entree_vers_fiche(dict(entry.data), options, sous)
    erreurs = chauffage_fiche.charger(fiche)[1]
    problemes = controles.problemes_configuration(erreurs, config_modele.anomalies(sous), sous,
                                                  hass.data.get(CLE_LIBELLES))
    existe = lambda nom: hass.states.get(nom) is not None
    if avec_entites:
        problemes += controles.problemes_calendrier(options, existe)
        problemes += controles.problemes_entites_disparues(controles.references_entites(options, sous), existe)
        problemes += _problemes_detection(hass, sous)
    etat = hass.states.get(controles.NOM_REGULATEUR_PYSCRIPT)
    # L'autre moteur ne compte que s'il pilote pour de vrai (« reel ») : en simulation, aucune réparation.
    publie = None if etat is None or not flux_pur.etat_reel(etat.state, etat.attributes.get("mode")) else etat.last_updated
    moteur_pr = getattr(entry, "runtime_data", None)
    reel = entry.options.get(CLE_MODE) == MODE_ACTIF and moteur_pr is not None and (
        moteur_pr.pilotage_reel_coupe_autre_moteur or str(moteur_pr.valeur(NOM_PILOTAGE_REEL)) == "on")
    problemes += controles.probleme_pyscript(reel, publie, dt_util.utcnow())
    moteur = getattr(entry, "runtime_data", None)
    if moteur is not None:
        problemes += controles.probleme_memoire(moteur.memoire.protegee, moteur.memoire.erreur)
        problemes += problemes_reglages(moteur, radiateurs_electriques.type_chauffage(options))
        problemes += problemes_exploitation(hass, entry, options, sous)
    # Mise en service : têtes actuelles passées, pour ne jamais signaler une tête retirée de la configuration.
    problemes += mise_en_service.problemes(options, mise_en_service.tetes_de_entree(entry))
    return problemes


def _signaler_probleme(hass, entry, p):
    signaler(hass, p["id"], p["cle"], p["gravite"] == controles.AVERTISSEMENT, corrigeable=p["corrigeable"],
             data=dict(p["data"], entry_id=entry.entry_id) if p["corrigeable"] else None, **p["marqueurs"])


def async_controler_exploitation(hass: HomeAssistant, entry):
    """Recalcule seulement les réparations d'exploitation (appelé quand le moteur publie)."""
    if garde_autre_moteur(hass, entry):
        async_controler(hass, entry, avec_entites=False)
        return
    presents = []
    for p in problemes_exploitation(hass, entry):
        presents.append(p["id"])
        _signaler_probleme(hass, entry, p)
    for identifiant in _ids_existants(hass):
        if identifiant in controles.IDS_EXPLOITATION and identifiant not in presents:
            effacer(hass, identifiant)
    return presents


NOM_PILOTAGE_REEL = "input_boolean.chauffage_pilotage_reel"


def garde_autre_moteur(hass: HomeAssistant, entry):
    """Un autre moteur de chauffage est (ré)apparu alors que le pilotage réel est allumé : on l'éteint (deux moteurs
    commanderaient en même temps) ; la réparation reste ouverte tant que l'autre moteur publie. Renvoie vrai si le
    pilotage réel vient d'être éteint."""
    moteur = getattr(entry, "runtime_data", None)
    if moteur is None:
        return False
    if not descriptions.autre_moteur_recent(hass):
        moteur.pilotage_reel_coupe_autre_moteur = False
        return False
    if entry.options.get(CLE_MODE) == MODE_ACTIF and str(moteur.valeur(NOM_PILOTAGE_REEL)) == "on":
        moteur.ecrire_reglage(NOM_PILOTAGE_REEL, "off")
        moteur.pilotage_reel_coupe_autre_moteur = True
        return True
    return False


def async_controler(hass: HomeAssistant, entry, avec_entites=True):
    """Crée / met à jour les réparations des problèmes présents, efface celles dont le problème a disparu."""
    garde_autre_moteur(hass, entry)
    problemes = calculer_problemes(hass, entry, avec_entites)
    presents = []
    for p in problemes:
        presents.append(p["id"])
        _signaler_probleme(hass, entry, p)
    for identifiant in _ids_existants(hass):
        if identifiant in presents or identifiant in IDS_EXTERNES or not controles.est_gere(identifiant):
            continue
        if not avec_entites and (identifiant == controles.ID_CALENDRIER
                                 or identifiant.startswith(controles.PREFIXE_ENTITE_DISPARUE)):
            continue
        effacer(hass, identifiant)
    return presents


def brancher(hass: HomeAssistant, entry):
    """À l'installation de l'entrée : contrôle immédiat (sans l'existence des entités), puis après le démarrage de HA
    (+ délai) et toutes les 30 minutes. Renvoie la fonction d'arrêt (à passer à `entry.async_on_unload`)."""
    arrets = []
    hass.data.setdefault(CLE_DEBUTS, {})[entry.entry_id] = dt_util.utcnow()
    async_controler(hass, entry, avec_entites=False)
    suivi = {"dernier": None, "attente": None}

    async def charger_libelles():
        try:
            hass.data[CLE_LIBELLES] = await hass.async_add_executor_job(_lire_libelles)
        except (OSError, ValueError):
            _LOGGER.warning("libellés des écrans illisibles : les réparations utilisent des titres de repli")
            return
        async_controler(hass, entry, avec_entites=False)
    arrets.append(hass.async_create_task(charger_libelles()).cancel)

    @callback
    def recalculer(_maintenant=None):
        suivi["attente"] = None
        suivi["dernier"] = dt_util.utcnow()
        async_controler_exploitation(hass, entry)

    @callback
    def sur_moteur(nom, _ancienne, _nouvelle):
        """Le moteur a publié : recalcul des réparations d'exploitation, au plus une fois par minute."""
        if nom not in NOMS_SURVEILLES or suivi["attente"] is not None:
            return
        if suivi["dernier"] is not None:
            reste = DELAI_MINIMUM_EXPLOITATION - (dt_util.utcnow() - suivi["dernier"])
            if reste > timedelta(0):
                suivi["attente"] = async_call_later(hass, reste.total_seconds(), recalculer)
                return
        recalculer()

    moteur = getattr(entry, "runtime_data", None)
    if moteur is not None:
        arrets.append(moteur.abonner(sur_moteur))

    @callback
    def controle(_maintenant=None):
        async_controler(hass, entry, avec_entites=True)

    @callback
    def apres_delai(_hass):
        arrets.append(async_call_later(hass, DELAI_PREMIER_CONTROLE_S, controle))
        arrets.append(async_track_time_interval(hass, controle, PERIODE_CONTROLE))

    arret_demarrage = async_at_started(hass, apres_delai)

    def arreter():
        if arret_demarrage is not None:
            arret_demarrage()
        if suivi["attente"] is not None:
            suivi["attente"]()
            suivi["attente"] = None
        for a in arrets:
            a()
        hass.data.get(CLE_DEBUTS, {}).pop(entry.entry_id, None)
    return arreter
