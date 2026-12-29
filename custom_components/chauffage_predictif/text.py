"""Champs de texte de réglage : nom et repère calendrier de chaque zone (refus clair si le texte ne convient pas)."""
from homeassistant.components.text import TextEntity, TextMode

from . import config_modele, descriptions, reglages
from . import reglages_pur as rp
from .entite import EntiteChauffage, appareil_principal, nettoyer_registre


class TexteZone(EntiteChauffage, TextEntity):
    """`champ` : « nom » ou « code » (repère calendrier). Identifiant stable : la sous-entrée de la zone."""
    _attr_mode = TextMode.TEXT
    _attr_native_min = 1

    def __init__(self, entry, moteur, sous_id, zone, champ):
        super().__init__(entry, moteur, "text", "zone_%s_%s" % (champ, sous_id.lower()), None, appareil_principal(entry),
                         descriptions.CONFIG, "mdi:tag-text-outline")
        self._sous_id = sous_id
        self._champ = champ
        self._attr_translation_key = None
        if champ == "nom":
            self._attr_name = self.traduire("Nom de la zone %s" % zone["nom"])
            self._attr_native_max = rp.NOM_ZONE_MAX
        else:
            self._attr_name = self.traduire("Repère calendrier de la zone %s" % zone["nom"])
            self._attr_native_max = config_modele.CODE_ZONE_MAX

    @property
    def native_value(self):
        sous = self.entry.subentries.get(self._sous_id)
        if sous is None:
            return None
        return sous.data.get("nom" if self._champ == "nom" else "code")

    async def async_set_value(self, value):
        if self._champ == "nom":
            await reglages.changer_nom_zone(self.hass, self.entry, self._sous_id, value)
        else:
            await reglages.changer_nom_court(self.hass, self.entry, self._sous_id, value)


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    entites = []
    for z in reglages.zones_de(entry):
        entites.append(TexteZone(entry, moteur, z["sous_id"], z, "nom"))
        entites.append(TexteZone(entry, moteur, z["sous_id"], z, "code"))
    async_add_entities(entites)
    nettoyer_registre(hass, entry, "text", set(e._attr_unique_id for e in entites))
