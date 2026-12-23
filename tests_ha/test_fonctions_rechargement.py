"""Rechargement de l'entrée en pilotage réel (activation d'une fonction depuis le panneau) : aucun ordre coupé, renvoyé ou
ajouté, aucune réparation « chauffage arrêté », mémoire apprise gardée."""
import pytest
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import async_mock_service

import rejouer_declencheurs as R

from custom_components.chauffage_predictif import moteur_ha
from custom_components.chauffage_predictif.const import DOMAIN

from .banc_monde import Banc, normaliser_appel

HEURES = 6
INSTANT_RECHARGEMENT_S = 4 * 3600 + 600          # la préchauffe du matin est en cours (elle démarre avant 04:30)


@pytest.mark.parametrize("nom_fiche", ["mixte_relais", "radiateurs_consigne_autonome"])
async def test_rechargement_en_pilotage_reel_ne_change_aucun_ordre(hass, freezer, hass_storage, nom_fiche):
    # Référence : le rejeu sans aucun rechargement.
    reference = R.Rejeu(nom_fiche, "actif", HEURES, defauts_colle=True)
    initialiser = reference.initialiser

    def initialiser_pilotage_reel():
        initialiser()
        reference.bus.poser_reglage("input_boolean.chauffage_pilotage_reel", "on")
    reference.initialiser = initialiser_pilotage_reel
    reference.rejouer()
    assert not reference.exceptions and len(reference.appels) > 5
    attendu = [[a[0]] + normaliser_appel(a[1:]) for a in reference.appels]
    async with Banc(hass, freezer, hass_storage, nom_fiche, "actif", "on", HEURES) as banc:
        await banc.avancer_jusqu(INSTANT_RECHARGEMENT_S)
        avant = len(banc.appels)
        assert 0 < avant < len(attendu)                     # des ordres sont déjà partis, d'autres suivront
        moteur_avant = banc.moteur
        memoire_avant = banc.entree.runtime_data.exporter()["cles"]
        appels_coupure = []
        original = moteur_ha.async_couper_relais

        async def espion(hass_, entry):
            appels_coupure.append(entry.entry_id)
            return await original(hass_, entry)
        moteur_ha.async_couper_relais = espion
        try:
            assert await hass.config_entries.async_reload(banc.entree.entry_id)
            await hass.async_block_till_done()
            assert await banc.moteur.async_attendre_repos()
        finally:
            moteur_ha.async_couper_relais = original
        assert banc.moteur is not moteur_avant              # le moteur a bien été rechargé
        assert appels_coupure == []                          # aucune coupure du relais
        assert len(banc.appels) == avant                     # le rechargement lui-même n'envoie aucun ordre
        assert [i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("chauffage_arrete")] == []
        memoire_apres = banc.entree.runtime_data.exporter()["cles"]
        assert set(memoire_avant) <= set(memoire_apres)      # la mémoire apprise est restée
        await banc.avancer_jusqu(HEURES * 3600 - R.PAS_S)
        assert banc.moteur.erreurs.total == 0, banc.moteur.erreurs.liste()
        obtenu = [[a[0]] + normaliser_appel(a[1:]) for a in banc.appels]
        assert [a[1:] for a in obtenu] == [a[1:] for a in attendu]       # mêmes ordres, dans le même ordre
        assert obtenu == attendu                                         # et aux mêmes instants
        await hass.config_entries.async_unload(banc.entree.entry_id)


@pytest.fixture
def covers(hass):
    return {"close": async_mock_service(hass, "cover", "close_cover"), "open": async_mock_service(hass, "cover", "open_cover")}


async def test_rechargement_ne_renvoie_aucun_ordre_aux_volets(hass, services_simules, covers, freezer):
    """Volets pilotés pour de vrai : après un ordre du matin, un rechargement n'en renvoie aucun et garde la mémoire du jour."""
    from .test_volets_pilotage import ete, monter, situation_chaude
    freezer.move_to(ete(7))                                  # heure figée pendant tout le test, rechargement compris
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True)
    with situation_chaude():
        await volets.async_cycle()
        assert covers["close"] != []                         # l'ordre de fermeture est parti
        ordres = len(covers["close"]) + len(covers["open"])
        jour = dict(volets.memoire)
        for appel in covers["close"]:                         # le volet obéit : son état suit l'ordre, comme chez la personne
            hass.states.async_set(appel.data["entity_id"], "closed", {"current_position": 0})
        await hass.async_block_till_done()
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
        nouveau = entree.runtime_data
        assert nouveau.volets is not volets and nouveau.volets.pilotage_reel_voulu       # l'interrupteur « réel » est resté allumé
        await nouveau.volets.async_cycle()
        await hass.async_block_till_done()
    assert len(covers["close"]) + len(covers["open"]) == ordres        # aucun ordre de plus
    assert nouveau.volets.memoire.get("jour_ouverture") == jour.get("jour_ouverture") is not None
    await hass.config_entries.async_unload(entree.entry_id)
