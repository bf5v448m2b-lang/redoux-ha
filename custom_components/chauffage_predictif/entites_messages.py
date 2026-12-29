"""Entités de réglage des messages du téléphone (importance, plages). Elles existent seulement si un téléphone est choisi."""
import datetime as dt

from homeassistant.components.select import SelectEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.time import TimeEntity
from homeassistant.exceptions import ServiceValidationError

from . import aeration, descriptions, messages_ha, messages_pur
from .const import DOMAIN
from .entite import EntiteChauffage, appareil_principal

ICONES = {"alertes": "mdi:bell-alert-outline", "infos": "mdi:bell-outline", "ouvrir": "mdi:window-open-variant",
          "fermer": "mdi:window-closed-variant", "prevision": "mdi:weather-night", "calme": "mdi:bell-outline",
          "sourdine": "mdi:bell-alert-outline", "discret": "mdi:bell-minus-outline", "jour": "mdi:clock-plus-outline"}
IMPORTANCES = (messages_pur.ALERTES, messages_pur.INFOS, messages_pur.OUVRIR, messages_pur.FERMER)
INTERRUPTEURS = ("prevision",) + messages_pur.INTERRUPTEURS
ETEINTES = {"calme": "mdi:bell-sleep-outline", "sourdine": "mdi:bell-sleep", "discret": "mdi:bell-alert-outline"}
# Ces deux réglages disent « désactiver à certaines heures » ; leur interrupteur dit l'inverse : allumé, rien n'est limité.
INVERSES = ("calme", "sourdine")


class _Reglage(EntiteChauffage):
    PLATEFORME = ""

    def __init__(self, entry, moteur, cle):
        super().__init__(entry, moteur, self.PLATEFORME, "messages_" + cle, "messages_" + cle, appareil_principal(entry),
                         descriptions.CONFIG, ICONES.get(cle, "mdi:clock-outline"))
        self._cle = cle

    async def async_added_to_hass(self):
        self.async_on_remove(self.moteur.messages.abonner(self.async_write_ha_state))

    def _valeur(self):
        return self.moteur.messages.valeur(self._cle)

    def _regler(self, valeur):
        self.moteur.messages.regler(self._cle, valeur)
        self.async_write_ha_state()


class Importance(_Reglage, SelectEntity):
    PLATEFORME = "select"
    _attr_options = messages_pur.NIVEAUX

    @property
    def current_option(self):
        return self._valeur()

    async def async_select_option(self, option):
        self._regler(option)


class Plage(_Reglage, SwitchEntity):
    PLATEFORME = "switch"

    @property
    def is_on(self):
        return bool(self._valeur()) != (self._cle in INVERSES)

    @property
    def icon(self):
        return self._attr_icon if self.is_on else ETEINTES.get(self._cle, self._attr_icon)

    async def async_turn_on(self, **kwargs):
        self._regler(self._cle not in INVERSES)

    async def async_turn_off(self, **kwargs):
        self._regler(self._cle in INVERSES)


class Heure(_Reglage, TimeEntity):
    PLATEFORME = "time"

    @property
    def native_value(self):
        return dt.time.fromisoformat(self._valeur())

    async def async_set_value(self, value):
        if self._cle == "prevision_heure" and not aeration.ANNONCE_MIN <= value.hour + value.minute / 60 <= aeration.ANNONCE_MAX:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="heure_prevision")
        self._regler(value.strftime("%H:%M"))


def creer(classe, entry, moteur, cles):
    return [classe(entry, moteur, cle) for cle in cles] if messages_ha.voulus(entry.options) else []
