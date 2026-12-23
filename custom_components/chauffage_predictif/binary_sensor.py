"""Capteurs binaires : chauffe demandée, fenêtre, piles, observation, et chauffe par pièce."""
import asyncio
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import descriptions, reglages
from .entite import EntiteCalculee, EntiteChauffage, appareil_piece, appareil_principal, nettoyer_registre, pieces_de


class CapteurBinaireChauffage(EntiteCalculee, BinarySensorEntity):
    def __init__(self, entry, moteur, description, appareil):
        super().__init__(entry, moteur, description, appareil)
        if description["classe"] is not None:
            self._attr_device_class = BinarySensorDeviceClass(description["classe"])

    @property
    def is_on(self):
        return self._lire()


DELAI_LECTURE_S = 60  # lecture du calendrier au-delà : abandonnée (le chargement n'attend jamais)


class CapteurRenommage(EntiteChauffage, BinarySensorEntity):
    """Allumé tant qu'un repère calendrier de zone a changé sans que les événements du calendrier aient été renommés ;
    l'attribut `message` porte la phrase affichée par la carte du tableau de bord."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "binary_sensor", "renommage_en_attente", "renommage_en_attente",
                         appareil_principal(entry), descriptions.DIAGNOSTIC, "mdi:calendar-edit")
        self._phrases = []

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, reglages.SIGNAL % self.entry.entry_id, self._signal))
        # Lecture du calendrier en tâche de fond : elle ne doit jamais retenir le chargement de l'intégration.
        self.entry.async_create_background_task(self.hass, self._actualiser(), "chauffage_predictif_renommage")

    @callback
    def _signal(self):
        self.entry.async_create_background_task(self.hass, self._actualiser(), "chauffage_predictif_renommage")

    async def _actualiser(self):
        try:
            async with asyncio.timeout(DELAI_LECTURE_S):
                self._phrases = await reglages.phrases_en_attente(self.hass, self.entry)
        except TimeoutError:
            # Calendrier trop lent : la phrase reste sans nombre plutôt que de bloquer.
            self._phrases = reglages.phrases_sans_lecture(self.hass, self.entry)
        self.async_write_ha_state()

    @property
    def is_on(self):
        return bool(self._phrases)

    @property
    def extra_state_attributes(self):
        return {"message": "\n\n".join(self._phrases)}


class CapteurCommandeVolets(EntiteChauffage, BinarySensorEntity):
    """Vrai pendant 90 s après chaque ordre à un volet : sert à filtrer ses propres automatisations."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "binary_sensor", "commande_volets", "commande_volets", appareil_principal(entry),
                         descriptions.DIAGNOSTIC, "mdi:window-shutter-cog")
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
        return self.moteur.volets.commande_en_cours


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    voulus = set()
    principales = []
    if moteur.volets.actif:
        principales.append(CapteurCommandeVolets(entry, moteur))
    for d in descriptions.descriptions_principales():
        if d["plateforme"] == "binary_sensor" and descriptions.option_active(d["option"], entry.options):
            principales.append(CapteurBinaireChauffage(entry, moteur, d, appareil_principal(entry)))
    principales.append(CapteurRenommage(entry, moteur))
    for e in principales:
        voulus.add(e._attr_unique_id)
    async_add_entities(principales)
    for sous_id, cle, titre, donnees in pieces_de(entry):
        entites = []
        for d in descriptions.descriptions_piece(cle, donnees.get("sonde_nom") or titre):
            if d["plateforme"] == "binary_sensor":
                entites.append(CapteurBinaireChauffage(entry, moteur, d, appareil_piece(entry, cle, titre, donnees)))
        for e in entites:
            voulus.add(e._attr_unique_id)
        async_add_entities(entites, config_subentry_id=sous_id)
    nettoyer_registre(hass, entry, "binary_sensor", voulus)
