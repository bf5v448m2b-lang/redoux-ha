"""Boutons : recalculer, pile changée (un par appareil suivi) et annuler la dernière remise à zéro."""
from homeassistant.components.button import ButtonEntity

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import descriptions, reglages
from .const import BOUTON_RECALCULER
from .entite import (EntiteChauffage, appareil_piece, appareil_principal, appareils_piles, nettoyer_registre,
                     pieces_de)

NOM_ANNULER = "input_button.piles_annuler"


class BoutonRenommerEvenements(EntiteChauffage, ButtonEntity):
    """Renomme dans le calendrier les événements portant l'ancien repère calendrier d'une zone (disponible s'il y en a à renommer)."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "button", "renommer_evenements", "renommer_evenements", appareil_principal(entry),
                         descriptions.CONFIG, "mdi:calendar-edit")
        self._attente = False

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, reglages.SIGNAL % self.entry.entry_id, self._signal))
        await self._lire()

    @callback
    def _signal(self):
        self.hass.async_create_task(self._lire())

    async def _lire(self):
        suivi = await reglages.suivi_de(self.hass)
        self._attente = bool(suivi.liste(self.entry.entry_id))
        self.async_write_ha_state()

    @property
    def available(self):
        return self._attente

    async def async_press(self):
        await reglages.renommer_evenements(self.hass, self.entry)


class BoutonRendreMain(EntiteChauffage, ButtonEntity):
    """Pompe à chaleur : oublie ce qui a été choisi à la main sur les unités (arrêt, mode, température)."""

    def __init__(self, entry, moteur):
        super().__init__(entry, moteur, "button", "pac_rendre_main", "pac_rendre_main", appareil_principal(entry), None, "mdi:hand-back-left-off")

    async def async_press(self):
        await self.moteur.pac.async_rendre_main()


class BoutonChauffage(EntiteChauffage, ButtonEntity):
    def __init__(self, entry, moteur, suffixe, cle_trad, nom_moteur, icone, libelle=None, categorie=None, appareil=None):
        super().__init__(entry, moteur, "button", suffixe, cle_trad, appareil or appareil_principal(entry), categorie, icone)
        self.nom_moteur = nom_moteur
        if libelle is not None:
            self._attr_translation_key = None
            self._attr_name = self.traduire(libelle)

    async def async_press(self):
        await self.moteur.appuyer(self.nom_moteur)


async def async_setup_entry(hass, entry, async_add_entities):
    moteur = entry.runtime_data
    entites = [BoutonChauffage(entry, moteur, "recalculer", "recalculer", BOUTON_RECALCULER, "mdi:calculator-variant",
                               categorie=descriptions.CONFIG)]
    # Les boutons « Pile changée » existent toujours (décision D8 de la spécification des correctifs) : changer une pile a des effets sur les
    # mesures même sans le suivi des piles. « Annuler » et la vue Piles restent liés à l'option.
    if descriptions.option_active(descriptions.OPTION_PILES, entry.options):
        entites.append(BoutonChauffage(entry, moteur, "piles_annuler", "piles_annuler", NOM_ANNULER, "mdi:undo-variant"))
    entites.append(BoutonRenommerEvenements(entry, moteur))
    if moteur.pac is not None:
        entites.append(BoutonRendreMain(entry, moteur))
    boutons = descriptions.boutons_piles(appareils_piles(moteur))
    async_add_entities(entites)
    voulus = set(e._attr_unique_id for e in entites)
    # Un bouton par appareil suivi, rattaché à sa pièce (tête_<pièce>_<n>, thermometre_<pièce>) ; sinon appareil principal.
    pieces = {}
    for sous_id, cle, titre, donnees in pieces_de(entry):
        pieces[cle] = (sous_id, titre, donnees)
    for suffixe, nom_moteur, libelle in boutons:
        cle_appareil = suffixe[len("piles_"):]
        cle_piece = None
        if cle_appareil.startswith("tete_"):
            cle_piece = cle_appareil[len("tete_"):].rsplit("_", 1)[0]
        elif cle_appareil.startswith("thermometre_"):
            cle_piece = cle_appareil[len("thermometre_"):]
        sous_id = None
        appareil = None
        if cle_piece in pieces:
            sous_id, titre, donnees = pieces[cle_piece]
            appareil = appareil_piece(entry, cle_piece, titre, donnees)
        bouton = BoutonChauffage(entry, moteur, suffixe, "pile_changee", nom_moteur, "mdi:battery-sync",
                                 libelle="Pile changée : " + libelle, appareil=appareil)
        voulus.add(bouton._attr_unique_id)
        if sous_id is None:
            async_add_entities([bouton])
        else:
            async_add_entities([bouton], config_subentry_id=sous_id)
    nettoyer_registre(hass, entry, "button", voulus)
