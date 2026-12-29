"""Réglages modifiables depuis le tableau de bord (partie Home Assistant).

Changer la zone d'une pièce, le nom ou le repère calendrier d'une zone, le prix du kWh, le suivi des piles : chaque fonction met
à jour la sous-entrée ou les options de l'entrée (jamais la mémoire apprise) ; l'entrée est ensuite rechargée une seule
fois (voir `__init__._recharger`). Quand un repère calendrier change, les événements du calendrier qui portent l'ancien nom
sont repérés (notification + carte du tableau) et un bouton les renomme. La logique pure est dans `reglages_pur.py`."""
import copy
import datetime as dt
import logging

from homeassistant.components import persistent_notification
from homeassistant.components.calendar import CalendarEntityFeature
from homeassistant.core import HomeAssistant, async_get_hass
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import config_modele, langues, messages_ha, modes_calendrier, reglages_pur as rp
from .const import DOMAIN
from .flux_calendrier import entite_calendrier

_LOGGER = logging.getLogger(__name__)

CLE_STORE = DOMAIN + ".renommages_calendrier"
VERSION_STORE = 1
CLE_SUIVI = DOMAIN + "_renommages"
SIGNAL = DOMAIN + "_renommages_%s"


def refuser(message):
    """Refus clair, en français, affiché tel quel dans l'interface."""
    raise ServiceValidationError(langues.de(async_get_hass(), DOMAIN)(message))


# ------------------------------------------------------------------ lecture de l'entrée

def zones_de(entry):
    """[{"code", "nom", "pieces", "sous_id"}] des zones de l'entrée."""
    res = []
    for sous in entry.subentries.values():
        if sous.subentry_type == config_modele.TYPE_ZONE:
            d = sous.data
            res.append({"code": d.get("code"), "nom": d.get("nom") or d.get("code"),
                        "pieces": list(d.get("pieces") or []), "sous_id": sous.subentry_id})
    return res


def sous_zone(entry, sous_id):
    sous = entry.subentries.get(sous_id)
    if sous is None or sous.subentry_type != config_modele.TYPE_ZONE:
        refuser("Cette zone n'existe plus.")
    return sous


# ------------------------------------------------------------------ changements de configuration

async def deplacer_piece(hass: HomeAssistant, entry, cle, libelle_zone):
    """Range la pièce `cle` dans la zone nommée `libelle_zone` ; elle quitte son ancienne zone."""
    zones = zones_de(entry)
    code = rp.libelles_zones(zones).get(libelle_zone)
    if code is None:
        refuser("Cette zone n'existe pas.")
    for code_zone, membres in rp.zones_apres_deplacement(zones, cle, code):
        for z in zones:
            if z["code"] == code_zone:
                sous = entry.subentries[z["sous_id"]]
                hass.config_entries.async_update_subentry(entry, sous, data=dict(sous.data, pieces=membres))


async def changer_nom_zone(hass: HomeAssistant, entry, sous_id, valeur):
    sous = sous_zone(entry, sous_id)
    nom, err = rp.valider_nom_zone(valeur)
    if err:
        refuser(err)
    hass.config_entries.async_update_subentry(entry, sous, title=nom, data=dict(sous.data, nom=nom))


async def changer_nom_court(hass: HomeAssistant, entry, sous_id, valeur):
    """Change le repère calendrier d'une zone ; si l'ancien commençait des événements du calendrier, le renommage est proposé."""
    sous = sous_zone(entry, sous_id)
    ancien = sous.data.get("code")
    code, err = rp.valider_nom_court(valeur, zones_de(entry), ancien)
    if err:
        refuser(err)
    if code == ancien:
        return
    hass.config_entries.async_update_subentry(entry, sous, data=dict(sous.data, code=code), unique_id=code)
    await signaler_renommage(hass, entry, ancien, code)


async def changer_prix(hass: HomeAssistant, entry, valeur):
    prix, err = rp.prix_valide(valeur)
    if err:
        refuser(err)
    options = copy.deepcopy(dict(entry.options))
    gaz = dict(options.get("options", {}).get("gaz") or {})
    gaz["prix_kwh"] = prix
    sections = dict(options.get("options") or {})
    sections["gaz"] = gaz
    options["options"] = sections
    hass.config_entries.async_update_entry(entry, options=options)


async def changer_option(hass: HomeAssistant, entry, nom, actif):
    options = copy.deepcopy(dict(entry.options))
    sections = dict(options.get("options") or {})
    sections[nom] = bool(actif)
    options["options"] = sections
    hass.config_entries.async_update_entry(entry, options=options)


# ------------------------------------------------------------------ renommages en attente (conservés au redémarrage)

class SuiviRenommages:
    def __init__(self, hass):
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self.donnees = {}

    async def async_charger(self):
        lu = await self._store.async_load()
        self.donnees = dict(lu) if isinstance(lu, dict) else {}

    def liste(self, entry_id):
        return [dict(r) for r in self.donnees.get(entry_id) or []]

    async def async_ecrire(self, entry_id, liste):
        if liste:
            self.donnees[entry_id] = liste
        else:
            self.donnees.pop(entry_id, None)
        await self._store.async_save(self.donnees)


async def suivi_de(hass) -> SuiviRenommages:
    suivi = hass.data.get(CLE_SUIVI)
    if suivi is None:
        suivi = SuiviRenommages(hass)
        await suivi.async_charger()
        hass.data[CLE_SUIVI] = suivi
    return suivi


def id_notification(entry):
    return "%s_renommage_%s" % (DOMAIN, entry.entry_id)


async def phrases_en_attente(hass, entry):
    """Phrases (avec le nombre d'événements concernés) de tous les renommages en attente ; [] s'il n'y en a pas."""
    suivi = await suivi_de(hass)
    phrases = []
    for r in suivi.liste(entry.entry_id):
        try:
            trouves = await evenements_a_renommer(hass, entry, [r])
            n = len(trouves)
        except ServiceValidationError:
            n = None
        phrases.append(rp.phrase_renommage(r["ancien"], r["nouveau"], n))
    return phrases


def phrases_sans_lecture(hass, entry):
    """Phrases des renommages en attente sans compter les événements (calendrier trop lent ou illisible)."""
    suivi = hass.data.get(CLE_SUIVI)
    if suivi is None:
        return []
    return [rp.phrase_renommage(r["ancien"], r["nouveau"], None) for r in suivi.liste(entry.entry_id)]


async def _publier(hass, entry):
    """Notification persistante (ou retrait) et signal aux entités (binaire « renommage en attente »)."""
    phrases = await phrases_en_attente(hass, entry)
    if phrases:
        messages_ha.afficher(hass, "\n\n".join(phrases) + "\n\nAppuyez sur « Renommer les événements » dans la page Accueil de Redoux.",
                             "Calendrier à mettre à jour", id_notification(entry))
    else:
        persistent_notification.async_dismiss(hass, id_notification(entry))
    async_dispatcher_send(hass, SIGNAL % entry.entry_id)


async def signaler_renommage(hass, entry, ancien, nouveau):
    suivi = await suivi_de(hass)
    await suivi.async_ecrire(entry.entry_id, rp.fusionner_renommage(suivi.liste(entry.entry_id), ancien, nouveau))
    await _publier(hass, entry)


# ------------------------------------------------------------------ renommage des événements du calendrier

def _calendrier(hass, entry, droit):
    """Entité calendrier configurée ; refus clair si elle manque ou si elle ne permet pas `droit`."""
    entity_id = (entry.options.get("calendrier") or {}).get("entite")
    entite = entite_calendrier(hass, entity_id) if entity_id else None
    if entite is None:
        refuser("Le calendrier du chauffage est introuvable : choisissez-le d'abord.")
    if droit is not None and not entite.supported_features & droit:
        refuser("Ce calendrier ne permet pas de modifier les événements : renommez-les à la main.")
    return entite


async def evenements_a_renommer(hass, entry, renommages):
    """{uid: (événement, nouveau titre)} des événements dont le titre est « ANCIEN - mode reconnu ». Une série répétée
    compte pour un seul événement (même uid)."""
    entite, langue = _calendrier(hass, entry, None), langues.de(hass, DOMAIN).langue
    maintenant = dt_util.now()
    debut = maintenant - dt.timedelta(days=rp.FENETRE_AVANT_J)
    fin = maintenant + dt.timedelta(days=rp.FENETRE_APRES_J)
    res = {}
    for evt in await entite.async_get_events(hass, debut, fin):
        if not evt.uid or evt.uid in res:
            continue
        for r in renommages:
            titre = rp.nouveau_titre(modes_calendrier.lire(evt.summary, langue), r["ancien"], r["nouveau"])
            if titre is not None:
                res[evt.uid] = (evt, modes_calendrier.ecrire(titre, langue))
                break
    return res


def _debut_serie(entite, evt):
    """Début réel de la série : lu dans le calendrier local si possible, sinon début de l'occurrence trouvée."""
    try:
        for e in entite._calendar.events:
            if e.uid == evt.uid and e.recurrence_id is None:
                return e.dtstart
    except Exception:
        pass
    return evt.start


async def renommer_evenements(hass: HomeAssistant, entry):
    """Renomme les événements concernés (séries entières) ; renvoie le nombre d'événements renommés."""
    suivi = await suivi_de(hass)
    renommages = suivi.liste(entry.entry_id)
    if not renommages:
        refuser("Aucun renommage n'est en attente.")
    entite = _calendrier(hass, entry, CalendarEntityFeature.UPDATE_EVENT)
    trouves = await evenements_a_renommer(hass, entry, renommages)
    faits = 0
    echecs = 0
    for uid, (evt, titre) in trouves.items():
        debut = _debut_serie(entite, evt)
        try:
            await entite.async_update_event(uid, {"summary": titre, "dtstart": debut, "dtend": debut + (evt.end - evt.start)})
            faits += 1
        except Exception as erreur:
            echecs += 1
            _LOGGER.warning("Renommage d'un événement du calendrier refusé : %s", erreur)
    texte = rp.phrase_resultat(faits)
    if echecs:
        texte += " %d n'ont pas pu être modifiés : la demande reste en attente." % echecs
        messages_ha.afficher(hass, texte, "Calendrier mis à jour", id_notification(entry))
    else:
        await suivi.async_ecrire(entry.entry_id, [])
        messages_ha.afficher(hass, texte, "Calendrier mis à jour", id_notification(entry))
    async_dispatcher_send(hass, SIGNAL % entry.entry_id)
    return faits
