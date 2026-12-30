"""Capteurs : appareil principal, zones de programmation et pièces (descriptions dans `descriptions.py`)."""
import copy
from datetime import timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import bilan_pieces, config_modele, decisions, descriptions, fil_ha, pac
from .const import DOMAIN
from .entite import (EntiteCalculee, EntiteChauffage, appareil_piece, appareil_principal, codes_zones, nettoyer_registre, pieces_de)


class CapteurChauffage(EntiteCalculee, SensorEntity):
    # P12 : `zones` (détail de chaque pièce, plus de 16 Ko avec 10 pièces) reste lisible dans l'état mais n'entre pas dans
    # l'historique de HA, qui refuserait tous les attributs au-delà de sa limite ; `zones_resume` le remplace pour l'historique.
    _unrecorded_attributes = frozenset({"zones"})

    def __init__(self, entry, moteur, description, appareil):
        super().__init__(entry, moteur, description, appareil)
        classe = description["classe"]
        if classe is not None:
            self._attr_device_class = SensorDeviceClass(classe)
        if description.get("code"):
            self._attr_translation_placeholders = {"zone": config_modele.titre_zone(description["code"])}
        if description["options"]:
            self._attr_options = list(description["options"])
        if description["unite"] and classe != "temperature":
            self._attr_native_unit_of_measurement = self.traduire(description["unite"])
        elif classe == "temperature":
            self._attr_native_unit_of_measurement = "°C"
        if description["mesure"]:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        valeur = self._lire()
        code = self.description["options"] or self.description["code_etat"]
        return valeur if code or not isinstance(valeur, str) else self.traduire(valeur)

    def _attributs(self):
        # Le capteur d'état du régulateur porte les attributs complets (lus par le suivi) ; d'autres capteurs (mise en
        # service, configuration) publient quelques attributs choisis (`attributs_de`).
        if self.description.get("attributs_de"):
            return decisions.serialisable(self.description["attributs_de"](self.moteur))
        if not self.description["attributs"]:
            return None
        attributs = decisions.serialisable(self.moteur.attributs(descriptions.interne("regulateur")))
        if isinstance(attributs, dict) and "zones" in attributs:
            attributs["zones_resume"] = decisions.resume_zones(attributs["zones"])
        return attributs

    @property
    def extra_state_attributes(self):
        return self._attributs()


class CapteurVolets(EntiteChauffage, SensorEntity):
    """Volets : « reel » ou « simulation » ; le journal des 40 dernières décisions est en attribut."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["simulation", "reel"]

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "volets", "volets", appareil_principal(entry), None,
                         "mdi:window-shutter")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.volets.abonner(self._sur_volets)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_volets(self):
        fil_ha.sur_la_boucle(self.hass, self.async_write_ha_state)

    @property
    def native_value(self):
        return self.moteur.volets.mode

    @property
    def extra_state_attributes(self):
        volets = self.moteur.volets
        attributs = dict(volets.publication)
        attributs["journal"] = volets.journal
        attributs["aucune_commande_car"] = list(volets.sans_commande)
        return attributs


class CapteurPac(EntiteChauffage, SensorEntity):
    """Pompe à chaleur : mode voulu du groupe extérieur ; les lignes de chaque unité, la raison du mode, les ordres du jour et le
    journal sont en attributs (onglet « Pompe à chaleur »)."""

    _unrecorded_attributes = frozenset({"journal", "unites", "pieces"})
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["arret", "chauffage", "climatisation", "mixte"]

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "pac", "pac", appareil_principal(entry), None, "mdi:heat-pump")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.pac.abonner(self.async_write_ha_state)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @property
    def native_value(self):
        return pac.mode_affiche(self.moteur.pac.publication)

    @property
    def extra_state_attributes(self):
        return self.moteur.pac.attributs_publies()


class CapteurBilan(EntiteChauffage, SensorEntity):
    """Bilan des pièces sur 24 heures : l'état est l'écart habituel moyen en Confort ; les phrases sont en attribut."""

    _attr_native_unit_of_measurement = "°C"
    _attr_suggested_display_precision = 1

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "bilan", "bilan", appareil_principal(entry), None, "mdi:clipboard-check-outline")
        self._memoire, self._bilans, self._attente = {}, {}, False
        self._store = Store(moteur.hass, 1, DOMAIN + ".bilan_pieces")

    async def async_added_to_hass(self):
        lu = await self._store.async_load()
        self._memoire = lu if isinstance(lu, dict) else {}
        self.async_on_remove(async_track_time_interval(self.hass, self._noter, timedelta(minutes=bilan_pieces.PAS_MIN)))
        self._calculer()

    @callback
    def _noter(self, _maintenant):
        zones = (self.moteur.attributs(descriptions.interne("regulateur")) or {}).get("zones")
        if isinstance(zones, dict) and bilan_pieces.noter(self._memoire, dt_util.utcnow(), {c: z for c, z in zones.items() if isinstance(z, dict)}):
            if not self._attente:                    # une minuterie déjà lancée n'est pas repoussée : sinon rien ne s'écrirait
                self._attente = True
                self._store.async_delay_save(self._copie, 900)
            self._calculer()
            self.async_write_ha_state()

    def _copie(self):
        self._attente = False
        return copy.deepcopy(self._memoire)

    async def async_will_remove_from_hass(self):
        await self._store.async_save(copy.deepcopy(self._memoire))

    def _calculer(self):
        self._bilans = {cle: bilan_pieces.bilan(r) for cle, r in (self._memoire.get("pieces") or {}).items()}

    @property
    def native_value(self):
        ecarts = [b["ecart"] for b in self._bilans.values() if b]
        return round(sum(ecarts) / len(ecarts), 2) if ecarts else None

    @property
    def extra_state_attributes(self):
        return {"pieces": {cle: bilan_pieces.phrase(b) for cle, b in self._bilans.items()}}


class CapteurPresence(EntiteChauffage, SensorEntity):
    """Nombre de zones en Confort temporaire ou en présence, et journal."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "presence", "presence", appareil_principal(entry), None, "mdi:home-account")

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.presence.abonner(self.async_write_ha_state))

    @property
    def native_value(self):
        return len([c for c, _n in self.moteur.presence.zones if self.moteur.presence.en_cours(c)])

    @property
    def extra_state_attributes(self):
        return {"zones": {nom: self.moteur.presence.texte(code) for code, nom in self.moteur.presence.zones},
                "journal": list(self.moteur.presence.memoire.get("journal") or [])}


class CapteurAeration(EntiteChauffage, SensorEntity):
    """Prochaine plage pour ouvrir les fenêtres, et ce qui est prévu dans chaque pièce."""
    _attr_device_class = "enum"
    _attr_options = ["rien", "prevue", "maintenant"]
    _unrecorded_attributes = frozenset({"pieces", "explication", "intemperie"})

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "aeration", "aeration", appareil_principal(entry), None, "mdi:window-open-variant")

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.aeration.abonner(self.async_write_ha_state))

    @property
    def native_value(self):
        return self.moteur.aeration.publication["etat"]

    @property
    def extra_state_attributes(self):
        return {c: v for c, v in self.moteur.aeration.publication.items() if c != "etat"}


class CapteurDelestage(EntiteChauffage, SensorEntity):
    """Radiateurs électriques mis en attente parce que la maison consomme trop."""

    _attr_native_unit_of_measurement = "radiateurs"

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "delestage", "delestage", appareil_principal(entry), None, "mdi:transmission-tower-off")

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.delestage.abonner(self.async_write_ha_state))

    @property
    def native_value(self):
        return len(self.moteur.delestage.etat()["en_attente"])

    @property
    def extra_state_attributes(self):
        return self.moteur.delestage.etat()


class CapteurDecalages(EntiteChauffage, SensorEntity):
    """Têtes dont le décalage est appris : l'état compte les têtes qui ont une valeur ; les phrases par pièce (« Décalage
    appris : −5,5 °C (4 mesures) ») sont en attribut et servent à la carte de l'onglet Pièces."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "decalages_tetes", "decalages_tetes", appareil_principal(entry),
                         descriptions.DIAGNOSTIC, "mdi:thermometer-auto")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.decalages.abonner(self._sur_decalages)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_decalages(self):
        fil_ha.sur_la_boucle(self.hass, self.async_write_ha_state)

    @property
    def native_value(self):
        return self.moteur.decalages.nombre_apprises()

    @property
    def extra_state_attributes(self):
        return {"pieces": self.moteur.decalages.textes_par_piece(), "tetes_suivies": len(self.moteur.decalages.tetes)}


class CapteurSignal(EntiteChauffage, SensorEntity):
    """Signal Zigbee des appareils sans fil : nombre d'appareils au signal faible ou très faible ; les lignes lisibles et le
    détail de chaque appareil sont en attributs (onglet « Piles et signal »)."""
    _unrecorded_attributes = frozenset({"appareils", "lignes"})
    _attr_native_unit_of_measurement = "appareils"

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "signal_zigbee", "signal_zigbee", appareil_principal(entry), None,
                         "mdi:battery-charging-wireless")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.signal.abonner(self._sur_signal)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_signal(self):
        fil_ha.sur_la_boucle(self.hass, self.async_write_ha_state)

    @property
    def native_value(self):
        return self.moteur.signal.nombre_faibles

    @property
    def extra_state_attributes(self):
        signal = self.moteur.signal
        return {"resume": signal.resume, "lignes": list(signal.lignes), "appareils": decisions.serialisable(signal.appareils)}


class CapteurOrdresRadio(EntiteChauffage, SensorEntity):
    """Ordres radio envoyés aux appareils pendant la dernière heure ; le total du jour, les cinq appareils les plus
    sollicités et une ligne par appareil sont en attributs (onglet « Piles et signal »)."""
    _unrecorded_attributes = frozenset({"lignes", "plus_sollicites"})
    _attr_native_unit_of_measurement = "ordres"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "sensor", "ordres_radio", "ordres_radio", appareil_principal(entry),
                         descriptions.DIAGNOSTIC, "mdi:radio-tower")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.file_radio.abonner(self._sur_ordres)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_ordres(self):
        fil_ha.sur_la_boucle(self.hass, self.async_write_ha_state)

    @property
    def native_value(self):
        return self.moteur.file_radio.ordres_derniere_heure()

    @property
    def extra_state_attributes(self):
        return self.moteur.file_radio.publication()


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    voulus = set()
    principales = [CapteurOrdresRadio(entry, moteur)]
    if moteur.signal.actif:
        principales.append(CapteurSignal(entry, moteur))
    if moteur.volets.actif:
        principales.append(CapteurVolets(entry, moteur))
    if moteur.pac is not None:
        principales.append(CapteurPac(entry, moteur))
    principales.append(CapteurBilan(entry, moteur))
    principales.append(CapteurAeration(entry, moteur))
    if moteur.presence.active:
        principales.append(CapteurPresence(entry, moteur))
    if moteur.delestage is not None:
        principales.append(CapteurDelestage(entry, moteur))
    if moteur.decalages.actif:
        principales.append(CapteurDecalages(entry, moteur))
    for d in descriptions.descriptions_principales():
        if d["plateforme"] == "sensor" and descriptions.option_active(d["option"], entry.options):
            principales.append(CapteurChauffage(entry, moteur, d, appareil_principal(entry)))
    for code in codes_zones(entry):
        principales.append(CapteurChauffage(entry, moteur, descriptions.descriptions_zone(code), appareil_principal(entry)))
    for e in principales:
        voulus.add(e._attr_unique_id)
    async_add_entities(principales)
    appareils = None
    for sous_id, cle, titre, donnees in pieces_de(entry):
        nom_sonde = donnees.get("sonde_nom") or titre
        entites = []
        for d in descriptions.descriptions_piece(cle, nom_sonde):
            if d["plateforme"] == "sensor":
                entites.append(CapteurChauffage(entry, moteur, d, appareil_piece(entry, cle, titre, donnees)))
        for e in entites:
            voulus.add(e._attr_unique_id)
        async_add_entities(entites, config_subentry_id=sous_id)
    nettoyer_registre(hass, entry, "sensor", voulus)
