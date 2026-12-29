"""Étapes « Mémoire » et « Mise en service » du menu d'options (spécification, § 2 D et 12).

Contrat avec le flux d'options du lot 5 : `await etape_memoire(flux, user_input)` et `await etape_mise_en_service(flux,
user_input)`. HA ne rappelle que `async_step_<step_id>` du flux : tous les écrans « Mémoire » portent donc le step_id
`memoire` ; la phase en cours (menu, sauvegarde, fichier, confirmation) est gardée sur le flux (`flux._memoire_etat`) et
les textes variables passent par les marqueurs `titre` et `texte`.
Rien n'est jamais effacé : la mémoire remplacée est archivée (`memoire_archive_AAAAMMJJ`)."""
import json

from homeassistant.helpers.json import json_dumps
import copy

import voluptuous as vol
from homeassistant.components import file_upload
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from . import config_modele, descriptions, mise_en_service, programme, radiateurs_electriques, schemas, transfert_memoire
from .const import CLE_MEMOIRE_VEILLE, CLE_MODE, DOMAIN, MODE_ACTIF, VERSION_MEMOIRE
from .memoire import Memoire
from .moteur import chauffage_fiche, correspondance
from .moteur_ha import fiche_depuis_entree
from .transfert_memoire import ErreurImport

NOM_PYSCRIPT_ETAT_PILES = "input_button.piles_"


def _lire_fichier(hass: HomeAssistant, file_id):
    """Dans l'exécuteur : texte du fichier téléversé (supprimé ensuite par HA)."""
    with file_upload.process_uploaded_file(hass, file_id) as chemin:
        if chemin.stat().st_size > transfert_memoire.TAILLE_MAX_FICHIER:
            raise ErreurImport("Le fichier est trop gros pour être un diagnostic.")
        return chemin.read_text(encoding="utf-8")


def pieces_connues(entry):
    res = {}
    for s in entry.subentries.values():
        if s.subentry_type == config_modele.TYPE_PIECE:
            res[s.data.get("cle", s.unique_id)] = s.data.get("nom") or str(s.data.get("cle"))
    return res


async def remplacer_memoire(hass: HomeAssistant, entry, memoire):
    """Remplace la mémoire (archive l'ancienne) puis recharge l'entrée ; renvoie la clé d'archive."""
    moteur = getattr(entry, "runtime_data", None)
    gestionnaire = moteur.memoire if moteur is not None else Memoire(hass)
    cle = await gestionnaire.async_remplacer(memoire)
    hass.config_entries.async_schedule_reload(entry.entry_id)
    return cle


PHASES_ACTIONS = ("telecharger", "fichier", "veille", "pyscript", "retour")


def _etat(flux):
    if getattr(flux, "_memoire_etat", None) is None:
        flux._memoire_etat = {"phase": "menu", "erreur": None, "memoire": None, "source": "", "detail": ""}
    return flux._memoire_etat


def _ecran(flux, etat, titre, texte, champs, erreurs=None, schema=""):
    return flux.async_show_form(step_id="memoire", data_schema=vol.Schema(champs), errors=erreurs or {},
                                description_placeholders={"titre": titre, "texte": texte, "schema": schema})


async def etape_memoire(flux, user_input=None):
    """Écrans « Mémoire » : menu, sauvegarde (explication), restauration depuis un fichier, depuis la veille, reprise
    depuis l'ancien moteur, confirmation. Retourne un résultat de flux."""
    if user_input is None and getattr(flux, "_memoire_etat", None) is not None and flux._memoire_etat["phase"] != "menu":
        flux._memoire_etat = None       # entrée par le menu des options : on repart du menu
    etat = _etat(flux)
    phase = etat["phase"]
    if phase == "menu" and user_input is not None:
        return await _action(flux, etat, user_input.get("action"))
    if phase == "menu":
        return _menu(flux, etat)
    if phase == "telecharger":
        etat["phase"] = "menu"
        return _menu(flux, etat)
    if phase == "fichier":
        return await _fichier(flux, etat, user_input)
    if phase == "rapprocher":
        return await _rapprocher(flux, etat, user_input)
    if phase == "appareils":
        return await _rapprocher_appareils(flux, etat, user_input)
    return await _confirmer(flux, etat, user_input)


def _menu(flux, etat, erreurs=None):
    options = []
    libelles = {"telecharger": "Sauvegarder (télécharger)", "fichier": "Restaurer depuis un fichier",
                "veille": "Restaurer la copie de la veille", "pyscript": "Reprendre depuis l'ancien système de chauffage",
                "retour": "Retour"}
    for a in PHASES_ACTIONS:
        options.append(selector.SelectOptionDict(value=a, label=libelles[a]))
    champs = {vol.Required("action", default="telecharger"): selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.LIST))}
    return _ecran(flux, etat, "Mémoire apprise",
                  "La mémoire contient ce que le chauffage a appris de votre maison. Elle n'est jamais effacée : "
                  "toute restauration archive d'abord l'ancienne.", champs, erreurs, schemas.image("memoire"))


async def _action(flux, etat, action):
    if action == "retour":
        flux._memoire_etat = None
        return await flux.async_step_init()
    if action == "telecharger":
        etat["phase"] = "telecharger"
        return _ecran(flux, etat, "Sauvegarder la mémoire",
                      "Ouvrez Paramètres, Appareils et services, Redoux, cliquez sur les trois points (⋮) "
                      "à côté de l'entrée, puis « Télécharger les diagnostics ». Le fichier contient la mémoire complète ; "
                      "les adresses d'appareils et les noms de notification y sont masqués. Gardez-le : vous pourrez le "
                      "rétablir ici. Validez pour revenir au menu.", {})
    if action == "fichier":
        etat["phase"] = "fichier"
        return await _fichier(flux, etat, None)
    if action == "veille":
        memoire = await Memoire(flux.hass).async_charger_veille()
        if memoire is None:
            return _menu(flux, etat, {"base": "pas_de_copie_veille"})
        try:
            transfert_memoire.valider_memoire(memoire)
        except ErreurImport:
            return _menu(flux, etat, {"base": "copie_veille_illisible"})
        return await _proposer(flux, etat, memoire, "de la copie de la veille")
    return await _pyscript(flux, etat)


async def _fichier(flux, etat, user_input):
    erreurs = {}
    detail = ""
    if user_input is not None:
        try:
            texte = await flux.hass.async_add_executor_job(_lire_fichier, flux.hass, user_input["fichier"])
            memoire = transfert_memoire.valider_memoire(
                transfert_memoire.extraire_memoire(transfert_memoire.lire_texte(texte)))
            return await _proposer(flux, etat, memoire, "du fichier")
        except ErreurImport as erreur:
            erreurs["base"] = "fichier_refuse"
            detail = " " + str(erreur)
        except (OSError, UnicodeDecodeError):
            erreurs["base"] = "fichier_illisible"
    champs = {vol.Required("fichier"): selector.FileSelector(selector.FileSelectorConfig(accept=".json,application/json"))}
    return _ecran(flux, etat, "Restaurer depuis un fichier",
                  "Choisissez le fichier de diagnostics téléchargé auparavant. Rien n'est remplacé avant votre "
                  "confirmation à l'étape suivante." + detail, champs, erreurs)


async def _pyscript(flux, etat):
    moteur = getattr(flux.config_entry, "runtime_data", None)
    if moteur is None:
        return flux.async_abort(reason="moteur_non_charge")
    persistees = []
    for nom in correspondance.INTERNES:
        if moteur.bus.est_persiste(nom):
            persistees.append(nom)
    boutons = []
    for e in flux.hass.states.async_all("input_button"):
        if e.entity_id.startswith(correspondance.PREFIXE_BOUTON_PILE):
            boutons.append(e.entity_id)
    etats = {}
    for nom in transfert_memoire.noms_a_lire_pyscript(persistees, boutons):
        e = flux.hass.states.get(nom)            # lecture seule : jamais d'écriture dans l'ancien moteur
        if e is not None:
            # Attributs ramenés à du JSON simple (comme HA les publie) : certains objets ne se copient pas tels quels.
            attributs = json.loads(json_dumps(dict(e.attributes)))
            etats[nom] = {"etat": e.state, "attributs": attributs, "maj": e.last_updated.isoformat()}
    if not etats:
        return _menu(flux, etat, {"base": "pas_de_moteur_pyscript"})
    memoire = transfert_memoire.memoire_depuis_etats(etats, persistees, dt_util.now().isoformat())
    try:
        transfert_memoire.valider_memoire(memoire)
    except ErreurImport:
        return _menu(flux, etat, {"base": "moteur_pyscript_incompatible"})
    # Reprise de l'ancien moteur : le compte des 7 jours avant la prise de main du modèle de l'émetteur repart d'aujourd'hui.
    return await _proposer(flux, etat, transfert_memoire.repartir_compte_jours(memoire), "de l'ancien système de chauffage")


async def _proposer(flux, etat, memoire, source):
    etat["memoire"] = memoire
    etat["source"] = source
    etat["rapprochements"] = {}
    etat["lignes_appareils"] = []
    connues = pieces_connues(flux.config_entry)
    inconnues, libres = transfert_memoire.pieces_a_rapprocher(memoire, connues)
    if inconnues and libres:
        # Pièces de la mémoire sans équivalent (clé différente) : on demande à quelle pièce configurée elles correspondent.
        etat["inconnues"] = inconnues
        etat["libres"] = libres
        etat["phase"] = "rapprocher"
        return await _rapprocher(flux, etat, None)
    return await _apres_pieces(flux, etat)


async def _apres_pieces(flux, etat):
    """Après les pièces : les appareils du suivi des piles (têtes, thermomètres) dont la clé diffère, puis la confirmation."""
    connus = appareils_connus(flux.config_entry)
    inconnus, libres = transfert_memoire.appareils_a_rapprocher(etat["memoire"], connus)
    etat["appareils_choix"] = {}
    if inconnus and libres:
        etat["appareils_inconnus"] = inconnus
        etat["appareils_libres"] = libres
        etat["appareils_propositions"] = transfert_memoire.proposer_appareils(etat["memoire"], connus, inconnus, libres)
        etat["appareils_libelles"] = transfert_memoire.libelles_appareils(etat["memoire"])
        etat["phase"] = "appareils"
        return await _rapprocher_appareils(flux, etat, None)
    etat["phase"] = "confirmer"
    return await _confirmer(flux, etat, None)


def appareils_connus(entry):
    """{clé d'appareil du suivi des piles: libellé} de la configuration (têtes et thermomètres) ; vide si la fiche est invalide."""
    try:
        fiche, erreurs = chauffage_fiche.charger(fiche_depuis_entree(entry))
    except Exception:
        return {}
    if erreurs:
        return {}
    return dict((cle, a["libelle"]) for cle, a in chauffage_fiche.appareils_piles(fiche).items())


async def _rapprocher_appareils(flux, etat, user_input):
    """Écran « Appareils à faire correspondre » : un appareil du suivi des piles sans équivalent par écran, la proposition (par
    pièce et par rang, puis par nom) est présélectionnée ; puis renommage des clés d'appareils."""
    connus = appareils_connus(flux.config_entry)
    choix = etat["appareils_choix"]
    inconnus = etat["appareils_inconnus"]
    if user_input is not None:
        valeur = user_input.get("appareil_correspond")
        if valeur in etat["appareils_libres"] and valeur not in choix.values():
            choix[inconnus[len(choix)]] = valeur
        else:
            choix[inconnus[len(choix)]] = None                      # « Ne pas reprendre »
    restants = [c for c in etat["appareils_libres"] if c not in choix.values()]
    if len(choix) >= len(inconnus) or not restants:
        for cle in inconnus:
            choix.setdefault(cle, None)
        etat["lignes_appareils"] = transfert_memoire.phrases_appareils(choix, etat["appareils_libelles"], connus)
        etat["memoire"] = transfert_memoire.renommer_appareils(etat["memoire"], choix)
        etat["phase"] = "confirmer"
        return await _confirmer(flux, etat, None)
    courant = inconnus[len(choix)]
    propose = etat["appareils_propositions"].get(courant)
    options = []
    for cle in restants:
        options.append(selector.SelectOptionDict(value=cle, label=connus.get(cle) or cle))
    options.append(selector.SelectOptionDict(value=transfert_memoire.AUCUNE, label="Ne pas reprendre"))
    defaut = propose if propose in restants else transfert_memoire.AUCUNE
    champs = {vol.Required("appareil_correspond", default=defaut): selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.LIST))}
    nom = etat["appareils_libelles"].get(courant) or courant.replace("_", " ")
    texte = (("Le suivi des piles de la mémoire contient « %s », qui n'existe pas sous ce nom dans votre configuration. À quel "
              "appareil correspond-il ? Un choix est déjà proposé d'après la pièce et le nom. (appareil %d sur %d)") % (nom, len(choix) + 1, len(inconnus)))
    return _ecran(flux, etat, "Appareils à faire correspondre", texte, champs)


async def _rapprocher(flux, etat, user_input):
    """Écran « Pièces à faire correspondre » : une pièce inconnue de la mémoire par écran, puis renommage des clés."""
    connues = pieces_connues(flux.config_entry)
    choix = etat["rapprochements"]
    if user_input is not None:
        valeur = user_input.get("correspond")
        if valeur in etat["libres"] and valeur not in choix.values():
            choix[etat["inconnues"][len(choix)]] = valeur
        else:
            choix[etat["inconnues"][len(choix)]] = None            # « Ne pas reprendre »
    restantes = [c for c in etat["libres"] if c not in choix.values()]
    if len(choix) >= len(etat["inconnues"]) or not restantes:
        for cle in etat["inconnues"]:
            choix.setdefault(cle, None)                             # plus de pièce libre : le reste n'est pas repris
        etat["memoire"] = transfert_memoire.renommer_pieces(etat["memoire"], choix)
        return await _apres_pieces(flux, etat)
    courante = etat["inconnues"][len(choix)]
    options = []
    for cle in restantes:
        options.append(selector.SelectOptionDict(value=cle, label=connues.get(cle) or cle))
    options.append(selector.SelectOptionDict(value=transfert_memoire.AUCUNE, label="Ne pas reprendre"))
    champs = {vol.Required("correspond", default=transfert_memoire.AUCUNE): selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.LIST))}
    texte = ("La mémoire contient une pièce nommée « %s », qui n'existe pas dans votre configuration. "
             "À quelle pièce correspond-elle ? (pièce %d sur %d)" % (courante, len(choix) + 1, len(etat["inconnues"])))
    return _ecran(flux, etat, "Pièces à faire correspondre", texte, champs)


async def _confirmer(flux, etat, user_input):
    resume = transfert_memoire.resume(etat["memoire"], pieces_connues(flux.config_entry), etat.get("rapprochements"),
                                      etat.get("lignes_appareils"))
    erreurs = {}
    if user_input is not None:
        if user_input.get("annuler"):
            flux._memoire_etat = None
            return await etape_memoire(flux, None)
        if resume["bloquant"]:
            erreurs["base"] = "memoire_autre_maison"
        elif user_input.get("confirmer") is not True:
            erreurs["base"] = "confirmation_requise"
        else:
            await remplacer_memoire(flux.hass, flux.config_entry, etat["memoire"])
            flux._memoire_etat = None
            return flux.async_create_entry(title="", data=copy.deepcopy(dict(flux.config_entry.options)))
    texte = "Mémoire %s :\n\n%s\n\n%s\n\nLa mémoire actuelle sera archivée (jamais effacée), puis le chauffage sera rechargé." % (
        etat["source"], resume["texte"], resume["bloquant"] or "")
    champs = {vol.Required("confirmer", default=False): bool, vol.Optional("annuler", default=False): bool}
    return _ecran(flux, etat, "Confirmer le remplacement de la mémoire", texte, champs, erreurs)


# Schéma affiché selon l'étape (S2 peut les ajuster ; `schemas.py` donne l'image, ou le lien en repli).
SCHEMA_ETAPE = {mise_en_service.OBSERVATION: "trois_temps_observation", mise_en_service.SIMULATION: "trois_temps_simulation",
                mise_en_service.A_COMPLETER: "mise_en_service", mise_en_service.PRET: "mise_en_service",
                mise_en_service.REEL: "trois_temps_reel"}
NOM_PILOTAGE_REEL = "input_boolean.chauffage_pilotage_reel"


def _pilotage_reel_en_marche(flux):
    moteur = getattr(flux.config_entry, "runtime_data", None)
    try:
        return moteur is not None and str(moteur.valeur(NOM_PILOTAGE_REEL)) == "on"
    except Exception:
        return False


async def etape_mise_en_service(flux, user_input=None):
    """Un seul sujet : ce qui reste à faire avant le pilotage réel. Têtes et simulation sont mesurées ; la personne
    ne coche que le relais, la sécurité du plancher et, tête par tête, « je continue quand même »."""
    options = dict(flux.config_entry.options)
    if options.get(CLE_MODE) != MODE_ACTIF:
        return flux.async_abort(reason="mise_en_service_observation")
    tetes = mise_en_service.tetes_de_entree(flux.config_entry)
    if user_input is not None:
        return flux.async_create_entry(title="", data=mise_en_service.appliquer(
            options, user_input, dt_util.utcnow(), tetes))
    type_ = radiateurs_electriques.type_chauffage(options)
    cases = mise_en_service.etat_cases(options)
    etat = mise_en_service.etat(options, dt_util.utcnow(), tetes, _pilotage_reel_en_marche(flux),
                                programme.zones_sans_grille(flux.hass, flux.config_entry),
                                descriptions.autre_moteur_recent(flux.hass))
    champs = {}
    for c in mise_en_service.cases_requises(options):
        champs[vol.Optional(c, default=cases[c])] = bool
    resultats = (options.get(mise_en_service.CLE_ESSAI_TETES) or {}).get("resultats") or {}
    libelles = []
    acceptees = []
    for t in tetes:
        if etat["tetes"].get(t["entite"]) not in (mise_en_service.T_ECHOUE, mise_en_service.T_ACCEPTEE):
            continue
        raison = str((resultats.get(t["entite"]) or {}).get("raison") or "raison inconnue").rstrip(".")
        libelles.append(selector.SelectOptionDict(
            value=t["entite"], label="%s « %s » a échoué à l'essai (%s). Je continue quand même." % (
                {"electrique": "Le radiateur", "pac": "L'unité"}.get(type_, "La tête"), mise_en_service.libelle_tete(t), raison)))
        if etat["tetes"][t["entite"]] == mise_en_service.T_ACCEPTEE:
            acceptees.append(t["entite"])
    if libelles:
        champs[vol.Optional("tetes_acceptees", default=acceptees)] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=libelles, multiple=True, mode=selector.SelectSelectorMode.LIST))
    if etat["reste_a_faire"]:
        reste = "\n".join("- " + p for p in etat["reste_a_faire"])
    else:
        reste = "Tout est en ordre : le pilotage réel peut être activé."
    return flux.async_show_form(step_id="mise_en_service_" + type_ if radiateurs_electriques.sans_eau(options) else "mise_en_service",
                                data_schema=vol.Schema(champs),
                                description_placeholders={"schema": schemas.image(schemas.pour_type(SCHEMA_ETAPE[etat["etape"]], type_)),
                                                          "reste": reste})
