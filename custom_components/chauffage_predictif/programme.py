"""Programme de la semaine : grilles par zone, calendrier local dédié « Programme chauffage », lecture des deux calendriers.

- Les grilles (`grille.py`) sont gardées dans un `Store` de HA (clé `chauffage_predictif.grilles`), indépendant de la
  mémoire apprise.
- Le programme est écrit sous forme d'événements répétés chaque semaine dans un calendrier local réservé à
  l'intégration (option `calendrier.programme`). Garde-fou : l'intégration n'écrit que dans ce calendrier, jamais dans
  celui de l'utilisateur (`calendrier.entite`, souvent CalDAV : HA n'y sait que créer).
- Le moteur lit les deux calendriers : `async_get_events_fusionnes` fusionne leurs événements dans la réponse attendue."""
import asyncio
import datetime as dt
import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import calendrier_modele as cm
from . import config_modele, langues, modes_calendrier
from . import grille as gr
from .const import (CLE_GRILLES, CLE_SANS_RECHARGEMENT, DOMAIN, DOMAINE_CALENDRIER_LOCAL, NOM_CALENDRIER_PROGRAMME,
                    VERSION_GRILLES)

_LOGGER = logging.getLogger(__name__)

CLE_VERROU = DOMAIN + "_programme_verrou"    # clé de `hass.data` : verrou de la création du calendrier du programme
CLE_DONNEES = DOMAIN + "_programme"         # clé de `hass.data` : {"store", "zones", "derniere", "echecs_exceptions", "echecs_programme"}
CHAMP_NOM_LOCAL = "calendar_name"           # champs du flux de configuration de `local_calendar`
CHAMP_IMPORT_LOCAL = "import"
VALEUR_VIDE_LOCAL = "create_empty"
SEMAINES_AVANT = 1                          # fenêtre de recherche des séries à supprimer : une semaine avant, deux après
SEMAINES_APRES = 2


def _refuser(cle, **placeholders):
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key=cle, translation_placeholders=placeholders)


# ------------------------------------------------------------------ entrée et options
def entree_chargee(hass: HomeAssistant):
    entrees = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entrees:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="moteur_absent")
    return entrees[0]


def entite_programme(entry):
    """Entité du calendrier du programme enregistrée dans les options, ou None."""
    valeur = (dict(entry.options).get("calendrier") or {}).get("programme")
    return valeur if isinstance(valeur, str) and valeur else None


def entite_principale(entry):
    """Calendrier de l'utilisateur (celui où se posent absences et exceptions), ou None."""
    valeur = (dict(entry.options).get("calendrier") or {}).get("entite")
    return valeur if isinstance(valeur, str) and valeur else None


def _objet_calendrier(hass, entity_id):
    """Objet entité de HA pour un calendrier, ou None."""
    try:
        from homeassistant.components.calendar.const import DATA_COMPONENT
        composant = hass.data.get(DATA_COMPONENT)
    except ImportError:
        composant = hass.data.get("calendar")
    return composant.get_entity(entity_id) if composant is not None else None


def verifier_calendrier_programme(hass, entry):
    """Garde-fou : renvoie l'objet entité du calendrier du programme s'il est sûr d'y écrire, sinon refuse avec un
    message clair. Sûr = enregistré sous `calendrier.programme`, différent du calendrier de l'utilisateur, de la
    plateforme `local_calendar`, chargé."""
    entite = entite_programme(entry)
    if entite is None:
        _refuser("programme_calendrier_absent")
    if entite == entite_principale(entry):
        _refuser("programme_calendrier_refuse")
    registre = er.async_get(hass).async_get(entite)
    if registre is None or registre.platform != DOMAINE_CALENDRIER_LOCAL:
        _refuser("programme_calendrier_refuse")
    objet = _objet_calendrier(hass, entite)
    if objet is None:
        _refuser("programme_calendrier_indisponible")
    return objet


def calendrier_pret(hass, entry):
    try:
        verifier_calendrier_programme(hass, entry)
    except ServiceValidationError:
        return False
    return True


# ------------------------------------------------------------------ stockage des grilles
async def async_charger(hass: HomeAssistant):
    """Charge les grilles enregistrées (une seule fois par démarrage) ; les grilles illisibles sont écartées."""
    donnees = hass.data.setdefault(CLE_DONNEES, {})
    if "store" in donnees:
        return donnees
    store = Store(hass, VERSION_GRILLES, CLE_GRILLES)
    contenu = await store.async_load()
    contenu = contenu if isinstance(contenu, dict) else {}
    zones = {}
    for code, g in (contenu.get("zones") or {}).items():
        try:
            zones[code] = gr.normaliser(g)
        except ValueError:
            _LOGGER.warning("grille de la zone %s illisible : écartée", code)
    derniere = contenu.get("derniere")
    donnees.update({"store": store, "zones": zones, "derniere": derniere if derniere in zones else None})
    return donnees


async def _sauver(donnees):
    await donnees["store"].async_save({"zones": donnees["zones"], "derniere": donnees["derniere"]})


def grilles_enregistrees(hass):
    """Copie des grilles enregistrées {code: grille} (vide tant que le stockage n'est pas chargé)."""
    donnees = hass.data.get(CLE_DONNEES) or {}
    return {code: gr.normaliser(g) for code, g in (donnees.get("zones") or {}).items()}


def _zones(entry):
    from .reglages import zones_de
    return [{"code": z["code"], "nom": z["nom"]} for z in zones_de(entry) if z.get("code")]


# ------------------------------------------------------------------ lecture
async def async_lire(hass: HomeAssistant):
    """`{"zones", "grilles", "calendrier_programme", "calendrier_pret", "non_enregistrees", "proposees"}`.

    Une zone sans grille reçoit la copie de la dernière zone enregistrée ; s'il n'y en a aucune, la semaine proposée
    (`grille.proposee`, la zone figure alors dans `proposees`). Cette grille n'est pas enregistrée tant que
    l'utilisateur n'a pas validé (`non_enregistrees`)."""
    entry = entree_chargee(hass)
    donnees = await async_charger(hass)
    zones = _zones(entry)
    enregistrees = donnees["zones"]
    modele = enregistrees.get(donnees["derniere"]) if donnees["derniere"] else None
    grilles = {}
    non_enregistrees = []
    proposees = []
    for z in zones:
        code = z["code"]
        if code in enregistrees:
            grilles[code] = gr.normaliser(enregistrees[code])
        else:
            non_enregistrees.append(code)
            if modele is not None:
                grilles[code] = gr.copie_modele(modele, donnees["derniere"])
            else:
                grilles[code] = gr.proposee()
                proposees.append(code)
    return {"zones": zones, "grilles": grilles, "calendrier_programme": entite_programme(entry),
            "calendrier_pret": calendrier_pret(hass, entry), "non_enregistrees": non_enregistrees,
            "proposees": proposees}


def zones_sans_grille(hass: HomeAssistant, entry):
    """Noms des zones dont la semaine n'est pas encore enregistrée (liste vide si le programme n'est pas chargé)."""
    enregistrees = (hass.data.get(CLE_DONNEES) or {}).get("zones")
    if enregistrees is None:
        return []
    return [z["nom"] or z["code"] for z in _zones(entry) if z["code"] not in enregistrees]


# ------------------------------------------------------------------ création du calendrier
def calendrier_local_du_nom(hass: HomeAssistant, nom):
    """Entité du « Calendrier local » déjà créé sous ce nom (par une installation précédente), ou None."""
    for entree in hass.config_entries.async_entries(DOMAINE_CALENDRIER_LOCAL):
        if (entree.data or {}).get(CHAMP_NOM_LOCAL) != nom:
            continue
        for e in er.async_get(hass).entities.values():
            if e.config_entry_id == entree.entry_id and e.domain == "calendar":
                return e.entity_id
    return None


async def async_creer_calendrier_local(hass: HomeAssistant, nom):
    """Crée un « Calendrier local » vide par son propre assistant ; renvoie l'entité calendrier créée ou None."""
    try:
        r = await hass.config_entries.flow.async_init(
            DOMAINE_CALENDRIER_LOCAL, context={"source": "user"},
            data={CHAMP_NOM_LOCAL: nom, CHAMP_IMPORT_LOCAL: VALEUR_VIDE_LOCAL})
    except Exception as erreur:      # intégration absente ou flux refusé : message simple pour l'utilisateur
        _LOGGER.warning("Création du calendrier local impossible : %s", erreur)
        return None
    if r.get("type") != "create_entry":
        return None
    return await async_attendre_entite_calendrier(hass, r.get("result"))


ATTENTE_CALENDRIER_S = 15.0       # le calendrier local se met en place après la création de son entrée
PAS_ATTENTE_CALENDRIER_S = 0.2


async def async_attendre_entite_calendrier(hass: HomeAssistant, entree, delai=ATTENTE_CALENDRIER_S):
    """Entité calendrier d'une entrée « Calendrier local » qui vient d'être créée. Son entité n'existe qu'une fois
    l'entrée chargée, un peu après la création : on l'attend (au plus `delai` secondes). None si elle n'arrive pas."""
    if entree is None:
        return None
    for _ in range(int(delai / PAS_ATTENTE_CALENDRIER_S) + 1):
        for e in er.async_get(hass).entities.values():
            if e.config_entry_id == entree.entry_id and e.domain == "calendar":
                return e.entity_id
        await asyncio.sleep(PAS_ATTENTE_CALENDRIER_S)
    _LOGGER.warning("Calendrier local créé, mais son entité n'est pas apparue à temps")
    return None


async def async_creer_calendrier(hass: HomeAssistant):
    """Crée le calendrier « Programme chauffage » et l'enregistre dans les options (sans rechargement de l'entrée).

    Déjà créé et utilisable : ne fait rien de plus. Renvoie `{"calendrier_programme", "cree"}`."""
    entry = entree_chargee(hass)
    if calendrier_pret(hass, entry):
        return {"calendrier_programme": entite_programme(entry), "cree": False}
    # Après une réinstallation, le calendrier du programme existe déjà (Calendrier local refuse un 2e calendrier du même
    # nom) : on le reprend, avec le programme qu'il contient. Il porte le nom réservé à Redoux.
    nom = langues.de(hass, DOMAIN)(NOM_CALENDRIER_PROGRAMME)
    entite = calendrier_local_du_nom(hass, NOM_CALENDRIER_PROGRAMME) or calendrier_local_du_nom(hass, nom) \
        or await async_creer_calendrier_local(hass, nom)
    if entite is None:
        _refuser("programme_creation_impossible")
    options = dict(entry.options)
    calendrier = dict(options.get("calendrier") or {})
    calendrier["programme"] = entite
    options["calendrier"] = calendrier
    hass.data[CLE_SANS_RECHARGEMENT] = True          # le moteur lit le programme à chaque appel : pas de rechargement
    hass.config_entries.async_update_entry(entry, options=options)
    return {"calendrier_programme": entite, "cree": True}


# ------------------------------------------------------------------ écriture d'une zone
def _lundi_de_la_semaine():
    maintenant = dt_util.now()
    return maintenant.date() - dt.timedelta(days=maintenant.weekday())


def _minutes(texte):
    heures, minutes = texte.split(":")
    return int(heures) * 60 + int(minutes)


def evenements_zone(code, grille, lundi, langue=langues.SOURCE):
    """Arguments de `async_create_event` pour toutes les périodes d'une zone : un événement par période et par jour,
    répété chaque semaine, commençant la semaine de `lundi` ; une fin à minuit est le lendemain 00:00."""
    fuseau = dt_util.get_default_time_zone()
    res = []
    for jour, liste in gr.periodes(grille).items():
        date = lundi + dt.timedelta(days=cm.JOURS.index(jour))
        for mode, debut, fin in liste:
            h, m = divmod(_minutes(debut), 60)
            debut_dt = dt.datetime.combine(date, dt.time(h, m), tzinfo=fuseau)
            minutes_fin = _minutes(fin)
            if minutes_fin == 0:
                fin_dt = dt.datetime.combine(date + dt.timedelta(days=1), dt.time(0), tzinfo=fuseau)
            else:
                fin_dt = dt.datetime.combine(date, dt.time(*divmod(minutes_fin, 60)), tzinfo=fuseau)
            res.append({"dtstart": debut_dt, "dtend": fin_dt, "summary": modes_calendrier.ecrire(cm.titre_evenement(code, mode), langue),
                        "rrule": "FREQ=WEEKLY;BYDAY=" + cm.CODES_RRULE[jour]})
    return res


async def _supprimer_evenements_zone(hass, objet, code):
    """Supprime du calendrier du programme toutes les séries dont le titre commence par « CODE - »."""
    prefixe = code + " - "
    fuseau = dt_util.get_default_time_zone()
    lundi = _lundi_de_la_semaine()
    debut = dt.datetime.combine(lundi - dt.timedelta(weeks=SEMAINES_AVANT), dt.time(0), tzinfo=fuseau)
    fin = dt.datetime.combine(lundi + dt.timedelta(weeks=SEMAINES_APRES), dt.time(0), tzinfo=fuseau)
    uids = []
    for e in await objet.async_get_events(hass, debut, fin):
        if (e.summary or "").startswith(prefixe) and e.uid not in uids:
            uids.append(e.uid)
    for uid in uids:
        await objet.async_delete_event(uid)          # sans recurrence_id : toute la série
    return len(uids)


def creation_necessaire(hass: HomeAssistant):
    """Vrai si le prochain enregistrement doit d'abord créer le calendrier du programme (et l'écrire dans les options)."""
    return entite_programme(entree_chargee(hass)) is None


async def async_enregistrer(hass: HomeAssistant, zone, grille):
    """Valide, enregistre et écrit le programme d'une zone. Renvoie `{"evenements": n, "grille": grille}`.

    Écrire deux fois la même grille ne crée aucun doublon : les événements de la zone sont d'abord supprimés."""
    entry = entree_chargee(hass)
    if zone not in [z["code"] for z in _zones(entry)]:
        _refuser("programme_zone_inconnue", zone=str(zone))
    if entite_programme(entry) is None:
        # Premier enregistrement : le calendrier réservé au programme est créé ici (ou repris s'il existe déjà).
        async with hass.data.setdefault(CLE_VERROU, asyncio.Lock()):
            if entite_programme(entry) is None:
                await async_creer_calendrier(hass)
    objet = verifier_calendrier_programme(hass, entry)
    try:
        grille = gr.normaliser(grille)
    except ValueError as erreur:
        _refuser("programme_grille_invalide", detail=str(erreur))
    donnees = await async_charger(hass)
    donnees["zones"][zone] = grille
    donnees["derniere"] = zone
    await _sauver(donnees)
    await _supprimer_evenements_zone(hass, objet, zone)
    ecrits = 0
    for evenement in evenements_zone(zone, grille, _lundi_de_la_semaine(), langues.de(hass, DOMAIN).langue):
        await objet.async_create_event(**evenement)
        ecrits += 1
    await _relire_calendrier(entry)
    return {"evenements": ecrits, "grille": grille}


async def _relire_calendrier(entry):
    """Demande au moteur de relire les calendriers tout de suite (il ne surveille que celui de l'utilisateur, le reste
    attend son contrôle périodique de 5 minutes). Sans effet visible en cas d'échec : le contrôle périodique suit."""
    try:
        await entry.runtime_data.executer_service("chauffage_calendar_test", {})
    except Exception as erreur:
        _LOGGER.warning("relecture immédiate du calendrier impossible (%s) : prise en compte au prochain contrôle", erreur)


# ------------------------------------------------------------------ lecture des deux calendriers (moteur)
def a_fusionner(entry, donnees):
    """Entité du calendrier du programme à lire en plus, si l'appel `calendar.get_events` du moteur vise le calendrier
    de l'utilisateur et qu'un programme est enregistré ; sinon None."""
    programme = entite_programme(entry)
    principal = entite_principale(entry)
    if programme is None or programme == principal or not isinstance(donnees, dict):
        return None
    return programme if donnees.get("entity_id") == principal and principal is not None else None


# Réparations de la lecture des calendriers : créées après ECHECS_AVANT_REPARATION lectures ratées d'affilée (une lecture
# se fait toutes les 5 minutes ; une panne passagère, au démarrage de HA par exemple, ne crée rien), effacées dès que le
# calendrier répond de nouveau. Ce ne sont pas des réparations « gérées » du contrôle périodique : seule la lecture les efface.
ECHECS_AVANT_REPARATION = 3
ID_EXCEPTIONS_MUET = "calendrier_exceptions_muet"
ID_PROGRAMME_MUET = "calendrier_programme_muet"


def _nom_calendrier(hass, entite):
    etat = hass.states.get(entite)
    nom = etat.attributes.get("friendly_name") if etat is not None else None
    return str(nom) if nom else "le calendrier"


def _suivre_lecture(hass, etat, cle, identifiant, entite, reussie, erreur, libelle_log, reste):
    """Compte les lectures ratées d'un calendrier ; la réparation naît au seuil et disparaît à la première lecture réussie."""
    from . import reparations
    if reussie:
        etat[cle] = 0
        reparations.effacer(hass, identifiant)
        return
    etat[cle] = int(etat.get(cle) or 0) + 1
    if etat[cle] == 1:
        _LOGGER.warning("%s illisible (%s) : %s", libelle_log, erreur, reste)
    if etat[cle] >= ECHECS_AVANT_REPARATION:
        reparations.signaler(hass, identifiant, identifiant, True, nom=_nom_calendrier(hass, entite))


def reecrire_titres(hass: HomeAssistant, reponse):
    """Une seule zone : les événements dont le titre est seulement un mode (« Absent ») deviennent « <CODE> - Absent », le
    format que lit le moteur figé. Plusieurs zones ou aucune : réponse inchangée."""
    reponse = modes_calendrier.lire_reponse(reponse, langues.de(hass, DOMAIN).langue)
    entrees = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entrees:
        return reponse
    codes = [z["code"] for z in _zones(entrees[0])]
    return config_modele.reecrire_titres_reponse(reponse, codes[0]) if len(codes) == 1 else reponse


async def async_get_events_fusionnes(hass: HomeAssistant, donnees, programme):
    """Voir `_lire_fusionnes` ; les titres « mode seul » sont ensuite complétés (une seule zone)."""
    return reecrire_titres(hass, await _lire_fusionnes(hass, donnees, programme))


async def _lire_fusionnes(hass: HomeAssistant, donnees, programme):
    """`calendar.get_events` sur le calendrier de l'utilisateur, puis sur celui du programme ; renvoie la réponse du
    premier avec les événements du second ajoutés.

    Un calendrier qui ne répond pas ne bloque pas l'autre : la grille reste lue seule si le calendrier des exceptions est
    muet (réponse construite sur le calendrier de l'utilisateur, sans événement de lui), et inversement ; une réparation
    signale le calendrier muet après quelques lectures ratées. Les deux muets : l'erreur du calendrier de l'utilisateur
    remonte comme avant (le moteur garde alors son dernier planning de moins de 24 h)."""
    principal = donnees["entity_id"]
    etat = hass.data.setdefault(CLE_DONNEES, {})
    reponse = None
    erreur_principal = None
    try:
        reponse = await hass.services.async_call("calendar", "get_events", donnees, blocking=True, return_response=True)
    except Exception as erreur:
        erreur_principal = erreur
    evenements_p = None
    erreur_programme = None
    try:
        donnees_p = dict(donnees)
        donnees_p["entity_id"] = programme
        reponse_p = await hass.services.async_call("calendar", "get_events", donnees_p, blocking=True, return_response=True)
        evenements_p = list(((reponse_p or {}).get(programme) or {}).get("events") or [])
    except Exception as erreur:
        erreur_programme = erreur
    if erreur_principal is not None and erreur_programme is not None:
        raise erreur_principal
    _suivre_lecture(hass, etat, "echecs_exceptions", ID_EXCEPTIONS_MUET, principal, erreur_principal is None, erreur_principal,
                    "calendrier de l'utilisateur", "seul le calendrier du programme est lu")
    _suivre_lecture(hass, etat, "echecs_programme", ID_PROGRAMME_MUET, programme, erreur_programme is None, erreur_programme,
                    "calendrier du programme", "seul votre calendrier est lu")
    if erreur_principal is not None:
        return {principal: {"events": evenements_p}}
    if erreur_programme is not None:
        return reponse
    if not isinstance(reponse, dict) or not isinstance(reponse.get(principal), dict) \
            or not isinstance(reponse[principal].get("events"), list):
        return reponse
    fusion = dict(reponse)
    fusion[principal] = dict(reponse[principal])
    fusion[principal]["events"] = list(reponse[principal]["events"]) + evenements_p
    return fusion
