"""Décisions de la colle, isolées de Home Assistant pour être testées seules (module PUR).

- quels appels de service le moteur a le droit de faire selon le mode (observation : lectures seulement) ;
- préfixe des notifications, redirection des noms de réglages vers les entités propres de l'intégration ;
- journal borné des commandes retenues ;
- plan des déclencheurs (quelles périodes, quels horaires, quels noms de HA surveiller) ;
- conversion d'un état de HA en `Valeur` du runtime, consignes initiales.
"""
import collections
import copy
import datetime as dt
import json

from .const import (CONSIGNES_INITIALES, LECTURES_PERMISES, MODE_ACTIF, MODE_OBSERVATION, PREFIXE_ENTITE,
                    TAILLE_JOURNAL_COMMANDES)
from .moteur import correspondance

PASSER = "passer"
RETENIR = "retenir"

PREFIXE_NOTIFICATION = PREFIXE_ENTITE

# Domaine d'un réglage du moteur -> domaine de l'entité propre ; services conservés tels quels.
DOMAINES_PROPRES = {"input_boolean": "switch", "input_number": "number", "input_button": "button"}


# Avertissements du moteur écrits pour une chaudière à gaz. Un banc vérifie que ces textes existent toujours dans le moteur.
TITRE_RESUME = "Chauffage - résumé du jour"
GAZ_TROP_TOT, ENERGIE_TROP_TOT = "gaz dépensé trop tôt", "énergie dépensée trop tôt"


def adapter_avertissement(domaine, donnees, options):
    """Avertissement du moteur avant son envoi, ou None s'il n'a pas d'objet. Le résumé du soir ne parle que de la marche de la
    chaudière : sans relais ni capteur de marche (radiateurs électriques, pompe à chaleur, chaudière autonome), il annoncerait
    « 0 h 00 de marche » tous les jours. Et sans gaz, une préchauffe trop précoce dépense de l'énergie, pas du gaz."""
    if domaine not in ("persistent_notification", "notify") or not (donnees or {}).get("message"):
        return donnees
    options = options or {}
    chaudiere = options.get("chaudiere") or {}
    if donnees.get("title") == TITRE_RESUME and chaudiere.get("commande") == "aucune" and not chaudiere.get("marche"):
        return None
    if options.get("type_chauffage") in ("electrique", "pac") and GAZ_TROP_TOT in str(donnees["message"]):
        return dict(donnees, message=str(donnees["message"]).replace(GAZ_TROP_TOT, ENERGIE_TROP_TOT))
    return donnees


def est_lecture(domaine, service):
    return (domaine, service) in LECTURES_PERMISES


def entity_id_propre(nom):
    """Identifiant de l'entité de l'intégration qui porte le réglage `nom` du moteur."""
    genre, detail = correspondance.cible(nom)
    if genre != correspondance.PROPRE:
        raise ValueError("pas un réglage de l'utilisateur : " + nom)
    plateforme, suffixe = detail
    return plateforme + "." + PREFIXE_ENTITE + suffixe


def identifiant_notification(identifiant):
    """Préfixe l'identifiant d'une notification (jamais de collision avec celles de l'utilisateur)."""
    texte = str(identifiant)
    if texte.startswith(PREFIXE_NOTIFICATION):
        return texte
    return PREFIXE_NOTIFICATION + texte


def _noms_vises(donnees):
    cible = donnees.get("entity_id")
    if cible is None:
        return []
    if isinstance(cible, (list, tuple)):
        return list(cible)
    return [cible]


def rediriger(domaine, service, donnees):
    """Redirige un appel visant des réglages du moteur vers les entités propres ; renvoie (domaine, service, donnees).

    Les noms visés sont tous des réglages (redirection) ou aucun (appel inchangé) ; un mélange est une erreur."""
    noms = _noms_vises(donnees)
    propres = []
    for nom in noms:
        if isinstance(nom, str) and "." in nom and correspondance.cible(nom)[0] == correspondance.PROPRE:
            propres.append(nom)
    if not propres:
        return domaine, service, dict(donnees)
    if len(propres) != len(noms):
        raise ValueError("appel mêlant des réglages du moteur et d'autres entités")
    if domaine not in DOMAINES_PROPRES:
        raise ValueError("domaine inattendu pour un réglage du moteur : " + str(domaine))
    nouvelles = dict(donnees)
    cibles = []
    for nom in propres:
        cibles.append(entity_id_propre(nom))
    nouvelles["entity_id"] = cibles if isinstance(donnees.get("entity_id"), (list, tuple)) else cibles[0]
    return DOMAINES_PROPRES[domaine], service, nouvelles


NOM_PILOTAGE_REEL = "input_boolean.chauffage_pilotage_reel"
NOM_MEMOIRE_REGULATEUR = correspondance.PREFIXE_INTERNE + "regulateur_memoire"
SORTIE_PILOTAGE_MAX_S = 15 * 60          # comme RELAIS_SORTIE_MAX_MIN du moteur


def decider(mode, domaine, service, donnees):
    """Décision pour un appel de service du moteur : (PASSER | RETENIR, domaine, service, donnees).

    Observation : seules les lectures passent (jamais modifiées) ; tout le reste est retenu.
    Actif : les notifications persistantes reçoivent un identifiant préfixé ; les réglages du moteur sont redirigés
    vers les entités propres ; le reste passe tel quel."""
    donnees = dict(donnees or {})
    if mode != MODE_ACTIF:
        if mode != MODE_OBSERVATION:
            raise ValueError("mode de marche inconnu : " + repr(mode))
        if est_lecture(domaine, service):
            return PASSER, domaine, service, donnees
        return RETENIR, domaine, service, donnees
    if domaine == "persistent_notification" and donnees.get("notification_id") is not None:
        donnees["notification_id"] = identifiant_notification(donnees["notification_id"])
    domaine, service, donnees = rediriger(domaine, service, donnees)
    return PASSER, domaine, service, donnees


def serialisable(valeur):
    """Copie profonde d'une donnée d'appel, convertie en types JSON (dates et objets en texte)."""
    return json.loads(json.dumps(valeur, default=str, ensure_ascii=False))


# P12 (S2) : `zones` du capteur d'état dépasse la limite de l'historique de HA (16 Ko) dès 10 pièces ; il est donc exclu de
# l'historique (`_unrecorded_attributes` du capteur) et remplacé, pour l'historique, par `zones_resume` : seulement ce que le
# suivi relit par pièce (température, cibles, chauffe, vanne, état, prochaine relance). Valeurs recopiées telles quelles.
CLES_ZONE_RESUME = ("temperature", "cible_optimisee", "cible_demandee", "chauffe", "vanne_ouverte", "mode_demande", "etat")
CLES_RELANCE_RESUME = ("debut_evenement", "cible", "demarrage_calcule")


def resume_zones(zones):
    """`{pièce: {clés de CLES_ZONE_RESUME, prochaine_relance: {clés de CLES_RELANCE_RESUME}}}` ; {} si `zones` n'est pas
    un dictionnaire. Une clé absente de la pièce reste absente (rien n'est inventé)."""
    resume = {}
    if not isinstance(zones, dict):
        return resume
    for nom in zones:
        z = zones[nom]
        if not isinstance(z, dict):
            continue
        r = {}
        for cle in CLES_ZONE_RESUME:
            if cle in z:
                r[cle] = z[cle]
        relance = z.get("prochaine_relance")
        if isinstance(relance, dict):
            rr = {}
            for cle in CLES_RELANCE_RESUME:
                if cle in relance:
                    rr[cle] = relance[cle]
            r["prochaine_relance"] = rr
        resume[nom] = r
    return resume


class Anneau:
    """Journal borné (les plus anciennes entrées sont oubliées)."""

    def __init__(self, taille=TAILLE_JOURNAL_COMMANDES):
        self._entrees = collections.deque(maxlen=taille)
        self.total = 0

    def ajouter(self, entree):
        self._entrees.append(serialisable(entree))
        self.total += 1

    def liste(self):
        return copy.deepcopy(list(self._entrees))

    def __len__(self):
        return len(self._entrees)


def entree_commande(maintenant, domaine, service, donnees):
    return {"heure": maintenant.isoformat(), "domaine": domaine, "service": service, "donnees": donnees}


def plan_declencheurs(declencheurs):
    """Ce que la colle doit brancher : périodes distinctes, horaires distincts, noms de HA à surveiller.

    Les noms internes et les réglages sont signalés par le bus ; seuls les noms de HA ont besoin d'un suivi d'états."""
    periodes = []
    for appel, delai in declencheurs.periodes:
        if delai not in periodes:
            periodes.append(delai)
    periodes.sort()
    horaires = []
    for appel, minute, heure in declencheurs.crons:
        if (heure, minute) not in horaires:
            horaires.append((heure, minute))
    horaires.sort()
    noms = []
    for d in declencheurs.etats:
        candidats = list(d.noms)
        if d.expression is not None:
            candidats.append(d.expression[0])
        for nom in candidats:
            if correspondance.cible(nom)[0] == correspondance.HA and nom not in noms:
                noms.append(nom)
    noms.sort()
    return {"periodes": periodes, "horaires": horaires, "noms_ha": noms}


def appels_periode(declencheurs, delai):
    """Appels du moteur liés à une période donnée (ordre fixe)."""
    appels = []
    for appel, d in declencheurs.periodes:
        if d == delai:
            appels.append(appel)
    return declencheurs.trier(appels)


def appels_horaire(declencheurs, heure, minute):
    appels = []
    for appel, m, h in declencheurs.crons:
        if h == heure and m == minute:
            appels.append(appel)
    return declencheurs.trier(appels)


def appels_premiere_echeance(declencheurs):
    """Premier passage des périodes `period(now, …)` : elles se déclenchent aussitôt, après les « startup »."""
    appels = []
    for appel, delai in declencheurs.periodes:
        appels.append(appel)
    return declencheurs.trier(appels)


def valeur_depuis_etat(runtime, etat):
    """`Valeur` du runtime depuis un état de HA (objet portant state, attributes, entity_id et les dates)."""
    if etat is None:
        return None
    return runtime.Valeur(str(etat.state), copy.deepcopy(dict(etat.attributes)), etat.entity_id,
                          getattr(etat, "last_updated", None), getattr(etat, "last_changed", None),
                          getattr(etat, "last_reported", None))


def reglages_initiaux(options):
    """Consignes saisies à l'assistant (`options["consignes"]`) : {nom du réglage du moteur: valeur en texte}.

    Seules les clés connues et numériques sont retenues ; rien n'est inventé pour les absentes."""
    consignes = (options or {}).get("consignes")
    sortie = {}
    if not isinstance(consignes, dict):
        return sortie
    for cle in CONSIGNES_INITIALES:
        valeur = consignes.get(cle)
        if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
            continue
        sortie[CONSIGNES_INITIALES[cle]] = str(float(valeur))
    return sortie


def pilotait(contenu, maintenant):
    """Vrai si la mémoire du moteur (`exporter`, ou son stockage) dit que Redoux commandait le chauffage : « Pilotage réel »
    allumé, ou tout juste quitté (sortie pas encore vue par le moteur, ou arrêt du relais encore attendu). Faux en
    simulation : les relais appartiennent à un autre chauffage. Mémoire absente ou illisible : faux, comme au démarrage."""
    contenu = contenu if isinstance(contenu, dict) else {}
    reglage = (contenu.get("reglages") or {}).get(NOM_PILOTAGE_REEL) or {}
    if str(reglage.get("v")) == "on":
        return True
    memoire = ((contenu.get("cles") or {}).get(NOM_MEMOIRE_REGULATEUR) or {}).get("a") or {}
    if memoire.get("reel_prec"):
        return True
    return _sortie_recente(memoire.get("relais_sortie"), maintenant)


def pilotait_temoin(temoin, maintenant):
    """Même question, d'après le témoin du pilotage (`memoire.TemoinPilotage`)."""
    return bool(temoin.get("pilotage")) or _sortie_recente(temoin.get("quitte_le"), maintenant)


def _sortie_recente(horodatage, maintenant):
    try:
        sortie = dt.datetime.fromisoformat(horodatage)
        return (maintenant - sortie).total_seconds() <= SORTIE_PILOTAGE_MAX_S
    except (TypeError, ValueError):
        return False


def jour_local(horodatage_iso):
    """Date (AAAA-MM-JJ) d'un horodatage ISO, ou None s'il est illisible."""
    try:
        return dt.datetime.fromisoformat(horodatage_iso).date().isoformat()
    except (TypeError, ValueError):
        return None
