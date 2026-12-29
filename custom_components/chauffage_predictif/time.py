"""Heures de réglage : ouverture des volets (pièces de vie, chambres) et plages des messages du téléphone."""
import datetime as dt

from homeassistant.components.time import TimeEntity

from . import entites_messages, messages_pur, volets_pur
from .entite import nettoyer_registre
from .entites_volets import EntiteReglageVolets, reglages_volets_voulus

# clé du réglage, icône
HEURES_VOLETS = (("heure_vie", "mdi:window-shutter-open"), ("heure_chambres", "mdi:bed-clock"))


class HeureVolets(EntiteReglageVolets, TimeEntity):
    def __init__(self, entry, moteur, cle, icone):
        super().__init__(entry, moteur, "time", cle, icone)

    @property
    def native_value(self):
        defaut = volets_pur.HEURE_VIE_DEFAUT if self._cle == "heure_vie" else volets_pur.HEURE_CHAMBRES_DEFAUT
        heure, minute = volets_pur.heure_hhmm(self._valeur(), defaut)
        return dt.time(heure, minute)

    async def async_set_value(self, value):
        await self.moteur.volets.async_regler_valeur(self._cle, "%02d:%02d" % (value.hour, value.minute))
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    entites = []
    if reglages_volets_voulus(entry, moteur):
        entites = [HeureVolets(entry, moteur, cle, icone) for cle, icone in HEURES_VOLETS]
    entites += entites_messages.creer(entites_messages.Heure, entry, moteur, messages_pur.HEURES)
    async_add_entities(entites)
    nettoyer_registre(hass, entry, "time", set(e._attr_unique_id for e in entites))
