"""Interrupteurs : chauffage général, pilotage réel (verrouillé tant que la mise en service n'est pas faite)…"""
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError

from . import descriptions, fonctions, mise_en_service, reglages, volets_pur
from .const import DOMAIN, MODE_ACTIF
from .entite import EntiteChauffage, EntiteReglage, appareil_principal, nettoyer_registre


class InterrupteurChauffage(EntiteReglage, SwitchEntity):
    def __init__(self, entry, moteur, ligne):
        suffixe, nom, icone, categorie = ligne
        super().__init__(entry, moteur, "switch", suffixe, nom, appareil_principal(entry), categorie, icone)
        self._suffixe = suffixe

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.moteur.valeur(self.nom_reglage) is None:     # comme une aide « interrupteur » à sa création
            self.moteur.ecrire_reglage(self.nom_reglage, "off")

    @property
    def available(self):
        if self._suffixe == "pilotage_reel":
            return descriptions.pilotage_reel_disponible(self.entry.options, self.entry.options.get("mode") == MODE_ACTIF,
                                                         mise_en_service.tetes_de_entree(self.entry),
                                                         autre_moteur=descriptions.autre_moteur_recent(self.hass))
        return True

    @property
    def is_on(self):
        return str(self.moteur.valeur(self.nom_reglage)) == "on"

    async def async_turn_on(self, **kwargs):
        if self._suffixe == "pilotage_reel" and descriptions.autre_moteur_recent(self.hass):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="pilotage_reel_autre_moteur")
        self.moteur.ecrire_reglage(self.nom_reglage, "on")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.moteur.ecrire_reglage(self.nom_reglage, "off")
        self.async_write_ha_state()


class InterrupteurOptionPiles(EntiteChauffage, SwitchEntity):
    """Suivi des piles : option `piles` de l'entrée (la modification recharge l'entrée une fois)."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "suivi_piles", "suivi_piles", appareil_principal(entry),
                         descriptions.CONFIG, "mdi:battery-heart-variant")

    @property
    def is_on(self):
        return descriptions.option_active(descriptions.OPTION_PILES, self.entry.options)

    async def async_turn_on(self, **kwargs):
        await reglages.changer_option(self.hass, self.entry, descriptions.OPTION_PILES, True)

    async def async_turn_off(self, **kwargs):
        await reglages.changer_option(self.hass, self.entry, descriptions.OPTION_PILES, False)


class InterrupteurVolets(EntiteChauffage, SwitchEntity):
    """Pilotage réel des volets : éteint par défaut ; refusé si un autre système pilote déjà les volets."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "pilotage_reel_volets", "pilotage_reel_volets", appareil_principal(entry),
                         None, "mdi:window-shutter-auto")
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.volets.abonner(self._sur_volets)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_volets(self):
        self.async_write_ha_state()

    @property
    def is_on(self):
        return self.moteur.volets.pilotage_reel_voulu

    async def async_turn_on(self, **kwargs):
        if not await self.moteur.volets.async_regler_pilotage_reel(True):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="volets_autre_pilote")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.moteur.volets.async_regler_pilotage_reel(False)
        self.async_write_ha_state()


class InterrupteurFonctionVolets(EntiteChauffage, SwitchEntity):
    """Une fonction des volets (ouverture du matin, protection solaire, chaînes…) : valeur rangée dans les options des
    volets, changée sans recharger l'intégration et lue à chaque passage du pilotage."""

    def __init__(self, entry, moteur, cle):
        suffixe = "volets_fonction_" + cle
        super().__init__(entry, moteur, "switch", suffixe, suffixe, appareil_principal(entry), None, ICONES_FONCTIONS.get(cle))
        self._cle = cle
        self._desabonner = None

    async def async_added_to_hass(self):
        self._desabonner = self.moteur.volets.abonner(self._sur_volets)

    async def async_will_remove_from_hass(self):
        if self._desabonner is not None:
            self._desabonner()
            self._desabonner = None

    @callback
    def _sur_volets(self):
        self.async_write_ha_state()

    @property
    def is_on(self):
        return self.moteur.volets.fonction_active(self._cle)

    async def async_turn_on(self, **kwargs):
        await self.moteur.volets.async_regler_fonction(self._cle, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.moteur.volets.async_regler_fonction(self._cle, False)
        self.async_write_ha_state()


class InterrupteurPiloterVolets(EntiteChauffage, SwitchEntity):
    """Case « Piloter les volets » : coche ou décoche le réglage (l'intégration se recharge, les entités changent)."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "switch", "piloter_volets", "piloter_volets", appareil_principal(entry), None,
                         "mdi:window-shutter-cog")

    @property
    def is_on(self):
        return self.moteur.volets.actif

    async def async_turn_on(self, **kwargs):
        if not self.moteur.volets.regler_piloter(True):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="volets_aucun_choisi_interrupteur")

    async def async_turn_off(self, **kwargs):
        self.moteur.volets.regler_piloter(False)


ICONES_FONCTIONS = {"matin": "mdi:window-shutter-open", "soir": "mdi:window-shutter", "solaire": "mdi:weather-sunny",
                    "humain": "mdi:hand-back-right", "absence": "mdi:home-export-outline", "presence": "mdi:motion-sensor",
                    "chaine_matin": "mdi:link-variant",
                    "chaine_soir": "mdi:link-variant"}


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    entites = []
    if descriptions.option_active(fonctions.VOLETS, entry.options) and moteur.volets.declares:   # lecture des volets active, au moins un volet
        entites.append(InterrupteurPiloterVolets(entry, moteur))
        for cle in volets_pur.CLES_FONCTIONS:
            entites.append(InterrupteurFonctionVolets(entry, moteur, cle))
    if moteur.volets.actif:
        entites.append(InterrupteurVolets(entry, moteur))
    for ligne in descriptions.INTERRUPTEURS:
        if descriptions.option_active(descriptions.OPTION_DE_L_INTERRUPTEUR.get(ligne[0]), entry.options):
            entites.append(InterrupteurChauffage(entry, moteur, ligne))
    entites.append(InterrupteurOptionPiles(entry, moteur))
    async_add_entities(entites)
    nettoyer_registre(hass, entry, "switch", set(e._attr_unique_id for e in entites))
