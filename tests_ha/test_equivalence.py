"""Équivalence : l'intégration chargée dans HA avec une fiche de test produit les mêmes commandes que le rejeu de
référence (`tests/rejouer_declencheurs.py`, moteur piloté par le runtime sans Home Assistant) sur une période courte
(6 h, pilotage réel dès le départ), aux mêmes instants, pour une fiche à relais et une fiche à têtes en consigne."""
import pytest

import rejouer_declencheurs as R

from .banc_monde import Banc, normaliser_appel

HEURES = 6                       # période courte : la préchauffe du matin de la fiche démarre avant 04:30
FICHES_EQUIVALENCE = ["mixte_relais", "radiateurs_consigne_autonome"]


@pytest.mark.parametrize("nom_fiche", FICHES_EQUIVALENCE)
async def test_memes_commandes_que_le_rejeu_de_reference(hass, freezer, hass_storage, nom_fiche):
    # --- référence : rejeu piloté par l'horloge, pilotage réel posé avant le démarrage (sans déclencher de fonction)
    reference = R.Rejeu(nom_fiche, "actif", HEURES, defauts_colle=True)
    initialiser = reference.initialiser

    def initialiser_pilotage_reel():
        initialiser()
        reference.bus.poser_reglage("input_boolean.chauffage_pilotage_reel", "on")
    reference.initialiser = initialiser_pilotage_reel
    reference.rejouer()
    assert not reference.exceptions and len(reference.appels) > 5

    # --- intégration dans HA, même monde, même scénario
    async with Banc(hass, freezer, hass_storage, nom_fiche, "actif", "on", HEURES) as banc:
        await banc.avancer_jusqu(HEURES * 3600 - R.PAS_S)
        assert banc.moteur.erreurs.total == 0, banc.moteur.erreurs.liste()
        attendu = [[a[0]] + normaliser_appel(a[1:]) for a in reference.appels]
        obtenu = [[a[0]] + normaliser_appel(a[1:]) for a in banc.appels]
        assert [a[1:] for a in obtenu] == [a[1:] for a in attendu]          # mêmes commandes, dans le même ordre
        assert obtenu == attendu                                          # et aux mêmes instants
        assert banc.lectures["calendar.get_events"] > 0
        await hass.config_entries.async_unload(banc.entree.entry_id)
