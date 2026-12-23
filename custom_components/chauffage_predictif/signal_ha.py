"""Colle Home Assistant du suivi du signal Zigbee : lit les capteurs de signal des appareils sans fil, range chaque mesure
dans un niveau (`signal_zigbee.py`), garde la moyenne de chaque jour pour la tendance sur 7 jours et publie les lignes pour
l'onglet « Piles et signal ».

Appareils suivis : têtes, thermomètres (et thermomètre extérieur) du suivi des piles, relais de la chaudière ou des
radiateurs, volets déclarés. Capteurs de signal : ceux déclarés dans la fiche (RSSI, LQI) ; sinon les capteurs de diagnostic
du même appareil dans HA (ZHA : capteur de classe « signal_strength » et capteur de qualité de lien ; Zigbee2MQTT :
« linkquality »). Seuls les appareils dont le signal est lisible sont listés ; si aucun ne l'est, une phrase dit comment activer les capteurs.

Le suivi suit l'option « Suivi des piles » : l'option n'a pas de clé propre (la fiche du moteur n'en accepte pas d'autre).
Les moyennes journalières sont gardées dans un Store `chauffage_predictif.signal`, indépendant de la mémoire apprise."""
import logging
from datetime import timedelta

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import capacites, descriptions, fil_ha, radiateurs_electriques, signal_zigbee
from .const import DOMAIN
from .entite import appareils_piles, pieces_de

_LOGGER = logging.getLogger(__name__)

CLE_STORE = DOMAIN + ".signal"
VERSION_STORE = 1
DELAI_SAUVEGARDE_S = 60
PERIODE = timedelta(minutes=5)
INDISPONIBLES = ("unknown", "unavailable", "")


def actif(options):
    """Le suivi du signal est actif avec le suivi des piles."""
    return descriptions.option_active(descriptions.OPTION_PILES, dict(options))


class SuiviSignal:
    """Un objet par entrée ; `entry.runtime_data.signal`."""

    def __init__(self, hass, entry, moteur):
        self.hass = hass
        self.entry = entry
        self.moteur = moteur
        self.actif = actif(entry.options)
        self._store = Store(hass, VERSION_STORE, CLE_STORE)
        self.jours = {}                 # {clé d'appareil: {jour: [somme, nombre]}}
        self.appareils = []             # lignes publiées
        self.lignes = []
        self.resume = signal_zigbee.TEXTE_AUCUN_SIGNAL
        self._abonnes = []
        self._arrets = []
        self._arret = False

    # ------------------------------------------------------------------ cycle de vie
    async def async_demarrer(self):
        if not self.actif:
            return
        try:
            contenu = await self._store.async_load()
            if isinstance(contenu, dict) and isinstance(contenu.get("jours"), dict):
                self.jours = contenu["jours"]
        except Exception:
            _LOGGER.exception("signal Zigbee : stockage illisible, il est conservé tel quel")
        self._arrets.append(async_track_time_interval(self.hass, self._sur_periode, PERIODE))
        self._arrets.append(async_at_started(self.hass, self._sur_demarrage))
        self.entry.async_on_unload(self.async_arreter)
        self.rafraichir()

    async def async_arreter(self):
        self._arret = True
        for arret in self._arrets:
            if arret is not None:
                arret()
        self._arrets = []
        if self.actif:
            await self._store.async_save({"jours": self.jours})

    @callback
    def _sur_periode(self, _maintenant):
        self.rafraichir()

    @callback
    def _sur_demarrage(self, _hass):
        self.rafraichir()

    def abonner(self, rappel):
        self._abonnes.append(rappel)

        def desabonner():
            if rappel in self._abonnes:
                self._abonnes.remove(rappel)
        return desabonner

    def _notifier(self):
        if not fil_ha.dans_la_boucle(self.hass):         # appelé depuis un autre fil : la boucle de HA s'en charge
            fil_ha.sur_la_boucle(self.hass, self._notifier)
            return
        for rappel in list(self._abonnes):
            try:
                rappel()
            except Exception:
                _LOGGER.exception("abonné du signal en erreur")

    # ------------------------------------------------------------------ appareils à suivre
    def _appareils_a_suivre(self):
        """[{cle, nom, entite, rssi, lqi, obligatoire}] : tous les appareils sans fil ; seuls ceux dont le signal est lisible sont publiés."""
        res = []
        for cle, a in appareils_piles(self.moteur).items():
            res.append({"cle": cle, "nom": a["libelle"], "entite": a["principale"], "rssi": a.get("rssi"),
                        "lqi": a.get("lqi"), "obligatoire": True})
        chaudiere = (self.entry.options.get("chaudiere") or {}).get("relais") or (self.entry.data.get("chaudiere") or {}).get("relais")
        if isinstance(chaudiere, str) and chaudiere:
            res.append({"cle": "relais_chaudiere", "nom": "Relais de la chaudière", "entite": chaudiere, "rssi": None,
                        "lqi": None, "obligatoire": False})
        for _sous, cle_piece, titre, donnees in pieces_de(self.entry):
            for rang, relais in enumerate(radiateurs_electriques.relais_de_piece(donnees), start=1):
                res.append({"cle": "relais_%s_%d" % (cle_piece, rang), "nom": radiateurs_electriques.nom_tete(titre, rang),
                            "entite": relais, "rssi": None, "lqi": None, "obligatoire": False})
        volets = getattr(self.moteur, "volets", None)
        if volets is not None and descriptions.option_active("volets", dict(self.entry.options)):
            for entite in volets.declares:
                res.append({"cle": "volet_" + entite.split(".", 1)[-1], "nom": volets._libelle(entite), "entite": entite,
                            "rssi": None, "lqi": None, "obligatoire": False})
        return res

    def _capteurs(self, a):
        """(entité RSSI, entité LQI, capteurs de diagnostic désactivés) : ceux de la fiche, sinon ceux de l'appareil dans HA."""
        rssi, lqi = a["rssi"], a["lqi"]
        if rssi and lqi:
            return rssi, lqi, False
        registre = er.async_get(self.hass)
        ligne = registre.async_get(a["entite"])
        if ligne is None or ligne.device_id is None:
            return rssi, lqi, False
        entites, etats = [], {}
        for e in er.async_entries_for_device(registre, ligne.device_id, include_disabled_entities=True):
            entites.append({"entity_id": e.entity_id, "disabled_by": str(e.disabled_by) if e.disabled_by else None,
                            "device_class": e.device_class or e.original_device_class})
            etat = self.hass.states.get(e.entity_id)
            if etat is not None:
                etats[e.entity_id] = {"entity_id": e.entity_id, "attributes": dict(etat.attributes)}
        compagnons, desactive = capacites._compagnons(entites, etats)
        rssi = rssi or compagnons.get("rssi")
        lqi = lqi or compagnons.get("lqi")
        return rssi, lqi, bool(desactive and not rssi and not lqi)

    def _lire(self, entite):
        """(valeur, âge en minutes) d'un capteur ; (None, None) s'il est absent ou indisponible."""
        if not entite:
            return None, None
        etat = self.hass.states.get(entite)
        if etat is None or etat.state in INDISPONIBLES:
            return None, None
        try:
            valeur = float(etat.state)
        except (TypeError, ValueError):
            return None, None
        dernier = max(etat.last_updated, getattr(etat, "last_reported", None) or etat.last_updated)
        return valeur, (dt_util.utcnow() - dernier).total_seconds() / 60.0

    # ------------------------------------------------------------------ passage
    def rafraichir(self):
        if self._arret or not self.actif:
            return
        jour = dt_util.as_local(dt_util.utcnow()).date().isoformat()
        publies = []
        for a in self._appareils_a_suivre():
            rssi_e, lqi_e, _desactive = self._capteurs(a)
            rssi, age_rssi = self._lire(rssi_e)
            lqi, age_lqi = self._lire(lqi_e)
            evaluation = signal_zigbee.evaluer(rssi, lqi)
            if evaluation is None:
                continue                              # signal non suivi (pas de capteur lisible) : l'appareil n'est pas listé
            age = age_rssi if evaluation is not None and evaluation["mesure"] == "rssi" else age_lqi
            historique = self.jours.setdefault(a["cle"], {})
            signal_zigbee.noter(historique, jour, evaluation["nombre"])
            suite = signal_zigbee.tendance(historique, evaluation["mesure"])
            ligne = signal_zigbee.ligne_appareil(a["nom"], evaluation, age, suite)
            publies.append({"cle": a["cle"], "nom": a["nom"], "niveau": evaluation["niveau"],
                            "libelle": evaluation["libelle"], "valeur": evaluation["valeur"],
                            "mesure_il_y_a_min": None if age is None else int(age),
                            "tendance": suite["etat"], "texte": ligne})
        # Les plus faibles d'abord, puis l'ordre alphabétique.
        publies.sort(key=lambda p: (-p["niveau"], p["nom"]))
        self.appareils = publies
        self.lignes = [p["texte"] for p in publies]
        self.resume = signal_zigbee.resume(publies)
        self._store.async_delay_save(lambda: {"jours": self.jours}, DELAI_SAUVEGARDE_S)
        self._notifier()

    @property
    def nombre_faibles(self):
        return len([p for p in self.appareils if p["niveau"] is not None and p["niveau"] >= signal_zigbee.NIVEAU_FAIBLE])


def creer(hass, entry, moteur):
    return SuiviSignal(hass, entry, moteur)
