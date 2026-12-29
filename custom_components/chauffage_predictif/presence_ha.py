"""Présence et Confort temporaire dans Home Assistant : lit les capteurs et les gestes faits sur place, appelle `presence_pur`, et
complète le programme que lit le moteur (`completer`, appelé à chaque lecture du calendrier). Aucun calendrier n'est modifié.

Un geste sur place est un changement d'état que personne n'a commandé par Home Assistant : ni compte utilisateur, ni automatisation,
ni appel de service récent vers cet appareil (écran, assistant vocal, volets pilotés, autre intégration), même par un groupe, une scène
ou un bouton du même appareil. La fin d'une course n'en est jamais un. Dans le doute, ce n'est pas un geste. Limite : un ordre donné par
l'application du fabricant ne passe pas par Home Assistant, rien ne le distingue d'une main.

Zone d'un geste : celle de la pièce dont le volet est déclaré ; pour les autres appareils, celle de la pièce de Home Assistant où
l'appareil est rangé. Avec une seule zone, tout lui revient."""
import copy
import datetime as dt
import logging

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import decouverte, presence_pur, radiateurs_electriques, reglages
from .const import CLE_SANS_RECHARGEMENT, DOMAIN
from .entite import pieces_de

_LOGGER = logging.getLogger(__name__)

CLE_OPTIONS = "presence"
CLE_STORE, VERSION_STORE = DOMAIN + ".presence", 1
PERIODE = dt.timedelta(minutes=1)
ILLISIBLES = ("unavailable", "unknown")
APRES_APPEL_S = 300                    # après un ordre de Home Assistant, l'appareil finit de bouger et de se signaler
APRES_RETOUR_S = 120                   # de retour après une coupure, un appareil redit son état : ce n'est pas un geste
ENTRE_GESTES_S = 180                   # une course de volet donne plusieurs changements : un seul geste
ECART_POSITION = 5
NOMS_GESTES = {"cover": "volet manœuvré", "light": "lumière", "switch": "interrupteur", "event": "bouton", "binary_sensor": "ouverture"}
DOMAINES_APPAREILS = tuple(NOMS_GESTES)
EN_COURSE = ("opening", "closing")
DOMAINES_ORDRES = DOMAINES_APPAREILS + ("homeassistant", "button", "select", "number")      # une cible large de ceux-ci vaut pour tous


def section(options):
    valeur = (options or {}).get(CLE_OPTIONS)
    return dict(valeur) if hasattr(valeur, "get") else {}


def reglages_purs(options):
    s = section(options)
    heure = dt_util.parse_time(str(s.get("pivot") or "")) or dt.time(int(presence_pur.PIVOT_DEFAUT_H))
    return {"active": bool(s.get("active")), "pivot": heure.hour + heure.minute / 60.0,
            "marge_min": float(s.get("marge_min", presence_pur.MARGE_DEFAUT_MIN)), "meme_absent": bool(s.get("meme_absent"))}


def volets_des_pieces(entry):
    """{volet: clé de pièce} des volets déclarés dans les fenêtres."""
    return {f["volet"]: cle for _s, cle, _t, donnees in pieces_de(entry) for f in donnees.get("fenetres") or [] if (f or {}).get("volet")}


def zones_des_appareils(hass, entry, entites):
    """({entité: code de zone}, [entités que l'on ne sait pas situer])."""
    zones = reglages.zones_de(entry)
    if len(zones) == 1:
        return {e: zones[0]["code"] for e in entites}, []
    code_de = {cle: z["code"] for z in zones for cle in z["pieces"]}
    aires = [{"area_id": a.id, "name": a.name} for a in ar.async_get(hass).async_list_areas()]
    piece_de_aire = {}
    for _s, cle, titre, donnees in pieces_de(entry):
        aire = decouverte.piece_ha_correspondante(dict(donnees, titre=titre), aires)
        if aire is not None:
            piece_de_aire[aire] = cle
    registre, appareils, volets = er.async_get(hass), dr.async_get(hass), volets_des_pieces(entry)
    places, perdues = {}, []
    for entite in entites:
        cle = volets.get(entite)
        if cle is None:
            ligne = registre.async_get(entite)
            aire = ligne.area_id if ligne is not None else None
            if aire is None and ligne is not None and ligne.device_id:
                appareil = appareils.async_get(ligne.device_id)
                aire = appareil.area_id if appareil is not None else None
            cle = piece_de_aire.get(aire)
        if code_de.get(cle):
            places[entite] = code_de[cle]
        else:
            perdues.append(entite)
    return places, perdues


class PilotePresence:
    """Un objet par entrée ; `entry.runtime_data.presence`."""

    def __init__(self, hass, entry, moteur):
        self.hass, self.entry, self.moteur = hass, entry, moteur
        self.memoire = {}
        self._connue = None                # mémoire au dernier enregistrement : un passage sans effet n'écrit rien sur la carte
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self._evenements = None            # dernier programme lu, sans nos ajouts
        self._capteurs, self._appareils = {}, {}      # {entité: code de zone}
        self._appels, self._tous, self._retours, self._gestes = {}, None, {}, {}
        self._abonnes, self._arrets = [], []
        self._relecture = False
        self._arret = False

    # ------------------------------------------------------------------ réglages et programme
    @property
    def zones(self):
        return [(z["code"], z["nom"]) for z in reglages.zones_de(self.entry) if z.get("code")]

    @property
    def active(self):
        return bool(section(self.entry.options).get("active"))

    @property
    def duree_h(self):
        valeur = section(self.entry.options).get("duree_h")
        return float(valeur) if valeur else presence_pur.DUREES.get(
            radiateurs_electriques.type_chauffage(self.entry.options), presence_pur.DUREE_DEFAUT_H)

    def programme(self):
        """{code: périodes}, ou None tant que le calendrier n'a pas été lu."""
        if self._evenements is None:
            return None
        return presence_pur.periodes(self._evenements, [c for c, _n in self.zones], dt_util.get_default_time_zone())

    def completer(self, reponse):
        """Réponse de `calendar.get_events` avec les Conforts temporaires en cours."""
        if not isinstance(reponse, dict) or len(reponse) != 1:
            return reponse
        entite, bloc = next(iter(reponse.items()))
        if not isinstance(bloc, dict) or not isinstance(bloc.get("events"), list):
            return reponse
        self._evenements = list(bloc["events"])
        codes = [c for c, _n in self.zones]
        return {entite: dict(bloc, events=presence_pur.appliquer(self._evenements, codes, self.memoire, dt_util.now()))}

    # ------------------------------------------------------------------ vie
    async def async_charger(self):
        """Avant le démarrage du moteur : sa première lecture du calendrier tient déjà compte des demandes en cours."""
        contenu = await self._store.async_load()
        self.memoire = contenu if isinstance(contenu, dict) else {}

    async def async_demarrer(self):
        s = section(self.entry.options)
        capteurs, appareils = list(s.get("capteurs") or []), list(s.get("appareils") or [])
        self._capteurs = zones_des_appareils(self.hass, self.entry, capteurs)[0]
        self._appareils = zones_des_appareils(self.hass, self.entry, list(dict.fromkeys(list(volets_des_pieces(self.entry)) + appareils)))[0]
        self._personnes = list(s.get("personnes") or [])
        self._arrets.append(async_track_time_interval(self.hass, self._passer, PERIODE))
        self._arrets.append(async_at_started(self.hass, self._sur_demarrage))
        self.entry.async_on_unload(self.async_arreter)

    @callback
    def _sur_demarrage(self, _hass):
        if self.active and not self._arret:
            self._arrets.append(self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._sur_appel))
            suivis = list(self._capteurs) + self._personnes
            if suivis:
                self._arrets.append(async_track_state_change_event(self.hass, suivis, self._passer))
            if self._appareils:
                self._arrets.append(async_track_state_change_event(self.hass, list(self._appareils), self._sur_appareil))
        self._passer()

    async def async_arreter(self):
        if self._arret:
            return
        self._arret = True
        for arret in self._arrets:
            arret()
        self._arrets = []
        await self._store.async_save(self.memoire)

    def abonner(self, rappel):
        self._abonnes.append(rappel)
        return lambda: self._abonnes.remove(rappel) if rappel in self._abonnes else None

    @callback
    def _change(self, relire):
        """Après un passage : si la mémoire a changé, elle est enregistrée et montrée ; le moteur relit si le programme change."""
        if not relire and self.memoire == self._connue:
            return
        self._connue = copy.deepcopy(self.memoire)
        self._store.async_delay_save(lambda: copy.deepcopy(self.memoire), 1 if relire else 60)
        for rappel in list(self._abonnes):
            rappel()
        if relire and not self._relecture and not self._arret:
            self._relecture = True
            self.entry.async_create_background_task(self.hass, self._relire(), DOMAIN + "_presence")

    async def _relire(self):
        self._relecture = False
        try:
            await self.moteur.executer_service("chauffage_calendar_test", {})
            await self.moteur.executer_service("chauffage_regulateur_test", {})
        except Exception:  # noqa: BLE001  (le contrôle périodique du moteur relira dans 5 minutes)
            _LOGGER.warning("programme non relu tout de suite", exc_info=True)

    # ------------------------------------------------------------------ passages
    def _quelqu_un(self):
        """Vrai, faux (tous sortis) ou None (inconnu ou personne n'est suivi)."""
        etats = [self.hass.states.get(p) for p in self._personnes]
        lus = [None if e is None or e.state in ILLISIBLES else e.state in ("home", "on") for e in etats]
        return True if any(lus) else False if lus and None not in lus else None

    @callback
    def _passer(self, *_arguments):
        if self._arret:
            return
        actifs = {}
        for entite, code in self._capteurs.items():
            etat = self.hass.states.get(entite)
            if etat is not None and etat.state == "on":
                actifs.setdefault(code, []).append(entite)
        self._change(presence_pur.passer(self.memoire, dt_util.now(), self.programme(), dict(self.zones), reglages_purs(self.entry.options),
                                         actifs, self._quelqu_un()))

    def _physique(self, entite):
        ligne = er.async_get(self.hass).async_get(entite)
        return ligne.device_id if ligne is not None else None

    def _vises(self, entite, vus):
        """Appareils suivis que fait bouger un ordre à cette entité : elle-même, les membres d'un groupe, et ceux du même appareil
        physique, que son bouton « position favorite » déplace aussi."""
        if entite in vus:
            return set()
        vus.add(entite)
        res = {entite} if entite in self._appareils else set()
        physique = self._physique(entite)
        if physique:
            res.update(e for e in self._appareils if self._physique(e) == physique)
        etat = self.hass.states.get(entite)
        membres = etat.attributes.get("entity_id") if etat is not None else None
        for membre in membres if isinstance(membres, (list, tuple, set)) else []:
            res |= self._vises(membre, vus)
        return res

    @callback
    def _sur_appel(self, evenement):
        """Tout ordre passé par Home Assistant met ses appareils de côté. Une cible qui n'est pas une liste d'entités vaut pour tous,
        une scène aussi : celle d'une box ne dit pas ce qu'elle fait bouger."""
        donnees = evenement.data.get("service_data") or {}
        domaine, maintenant = evenement.data.get("domain"), dt_util.utcnow()
        cibles = donnees.get("entity_id")
        cibles = cibles.split(",") if isinstance(cibles, str) else list(cibles or [])
        cibles = [c.strip().lower() for c in cibles if isinstance(c, str)]
        large = "all" in cibles or any(donnees.get(c) for c in ("area_id", "device_id", "label_id", "floor_id"))
        if domaine == "scene" or any(c.startswith("scene.") for c in cibles) or (large and domaine in DOMAINES_ORDRES):
            self._tous = maintenant
        vus = set()
        for cible in cibles:
            for entite in self._vises(cible, vus):
                self._appels[entite] = maintenant

    def _geste(self, entite, ancien, nouveau, maintenant):
        """Le changement d'état est-il un geste fait sur place ?"""
        if nouveau is None or ancien is None:
            return False
        if ancien.state in ILLISIBLES or nouveau.state in ILLISIBLES:
            self._retours[entite] = maintenant
            return False
        if ancien.state == nouveau.state:
            avant, apres = ancien.attributes.get("current_position"), nouveau.attributes.get("current_position")
            if avant is None or apres is None or abs(apres - avant) < ECART_POSITION:
                return False
        if nouveau.context.user_id is not None or nouveau.context.parent_id is not None:
            self._appels[entite] = maintenant
            return False
        if ancien.state in EN_COURSE:                # la suite d'une course : seul son départ dit qui l'a lancée
            return False
        for quand, delai in ((self._appels.get(entite), APRES_APPEL_S), (self._tous, APRES_APPEL_S), (self._retours.get(entite), APRES_RETOUR_S),
                             (self._gestes.get(entite), ENTRE_GESTES_S)):
            if quand is not None and (maintenant - quand).total_seconds() < delai:
                return False
        return True

    @callback
    def _sur_appareil(self, evenement):
        entite, maintenant = evenement.data["entity_id"], dt_util.utcnow()
        if self._arret or not self._geste(entite, evenement.data.get("old_state"), evenement.data.get("new_state"), maintenant):
            return
        self._gestes[entite] = maintenant
        code, programme = self._appareils[entite], self.programme()
        if programme is None or code not in programme:
            return
        self._change(presence_pur.action(self.memoire, code, dict(self.zones).get(code, code), dt_util.now(), programme[code],
                                         reglages_purs(self.entry.options), entite, NOMS_GESTES[entite.split(".", 1)[0]]))

    # ------------------------------------------------------------------ Confort temporaire
    def en_cours(self, code):
        return presence_pur.demandes(self.memoire, dt_util.now()).get(code)

    def texte(self, code):
        return presence_pur.texte_zone(self.memoire, code, dt_util.now())

    @callback
    def demander(self, code):
        presence_pur.demander_confort(self.memoire, code, dict(self.zones).get(code, code), dt_util.now(), self.duree_h,
                                      (self.programme() or {}).get(code) or [])
        self._change(True)

    @callback
    def annuler(self, code):
        presence_pur.annuler(self.memoire, code, dict(self.zones).get(code, code), dt_util.now(), reglages_purs(self.entry.options)["pivot"])
        self._change(True)

    @callback
    def regler_duree(self, valeur):
        options = copy.deepcopy(dict(self.entry.options))
        options[CLE_OPTIONS] = dict(section(options), duree_h=float(valeur))
        if options != dict(self.entry.options):
            self.hass.data[CLE_SANS_RECHARGEMENT] = int(self.hass.data.get(CLE_SANS_RECHARGEMENT) or 0) + 1
            self.hass.config_entries.async_update_entry(self.entry, options=options)
