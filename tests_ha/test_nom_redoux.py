"""Nouveau nom affiché « Redoux » : une installation existante change de titre sans perdre ses identifiants ni se recharger."""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr

from custom_components.chauffage_predictif.const import ANCIEN_TITRE, TITRE
from .conftest import creer_entree


async def test_ancien_titre_renomme(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, title=ANCIEN_TITRE)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    assert TITRE == "Redoux" and entree.title == TITRE and entree.state is ConfigEntryState.LOADED
    etat = hass.states.get("sensor.chauffage_predictif_etat")
    assert etat is not None and etat.attributes["friendly_name"].startswith("Redoux")
    assert hass.states.get("switch.chauffage_predictif_pilotage_reel") is not None
    noms = [a.name for a in dr.async_entries_for_config_entry(dr.async_get(hass), entree.entry_id)]
    assert TITRE in noms and ANCIEN_TITRE not in noms


async def test_titre_choisi_garde(hass, services_simules):
    entree = creer_entree()
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, title="Ma maison")
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    assert entree.title == "Ma maison"
