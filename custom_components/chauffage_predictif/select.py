"""Listes de choix de réglage : zone de chaque pièce (changer = déplacer la pièce, mémoire apprise intacte)."""
from homeassistant.components.select import SelectEntity

from . import descriptions, reglages, volets_pur
from . import reglages_pur as rp
from .entite import EntiteChauffage, appareil_piece, nettoyer_registre, pieces_de
from .entites_volets import EntiteReglageVolets, reglages_volets_voulus


class SelectionZonePiece(EntiteChauffage, SelectEntity):
    def __init__(self, entry, moteur, cle, titre, donnees):
        super().__init__(entry, moteur, "select", cle + "_zone", None, appareil_piece(entry, cle, titre, donnees),
                         descriptions.CONFIG, "mdi:floor-plan")
        self._cle = cle
        self._attr_translation_key = None
        self._attr_name = "Zone de %s" % titre

    @property
    def options(self):
        return list(rp.libelles_zones(reglages.zones_de(self.entry)))

    @property
    def current_option(self):
        zones = reglages.zones_de(self.entry)
        code = rp.zone_de_piece(zones, self._cle)
        for libelle, c in rp.libelles_zones(zones).items():
            if c == code:
                return libelle
        return None

    async def async_select_option(self, option):
        await reglages.deplacer_piece(self.hass, self.entry, self._cle, option)


class SelectionPeriodeVolets(EntiteReglageVolets, SelectEntity):
    """Période des volets : automatique, toujours chaude ou toujours froide (noms traduits dans `translations`)."""
    _attr_options = list(volets_pur.PERIODES)

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "select", "periode", "mdi:sun-thermometer")

    @property
    def current_option(self):
        return self._valeur()

    async def async_select_option(self, option):
        if option not in volets_pur.PERIODES:
            return
        await self.moteur.volets.async_regler_valeur("periode", option)
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    voulus = set()
    if reglages_volets_voulus(entry, moteur):
        e = SelectionPeriodeVolets(entry, moteur)
        voulus.add(e._attr_unique_id)
        async_add_entities([e])
    if reglages.zones_de(entry):
        for sous_id, cle, titre, donnees in pieces_de(entry):
            e = SelectionZonePiece(entry, moteur, cle, titre, donnees)
            voulus.add(e._attr_unique_id)
            async_add_entities([e], config_subentry_id=sous_id)
    nettoyer_registre(hass, entry, "select", voulus)
