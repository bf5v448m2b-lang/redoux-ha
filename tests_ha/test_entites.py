"""Entités du lot 4 dans HA : identifiants préfixés, appareils par pièce, réglages, pilotage réel indisponible."""
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .test_integration import installer


async def test_entites_et_appareils(hass, services_simules):
    entree, moteur = await installer(hass)
    registre = er.async_get(hass)
    entites = er.async_entries_for_config_entry(registre, entree.entry_id)
    assert len(entites) > 40
    for e in entites:
        assert e.entity_id.split(".")[1].startswith("chauffage_predictif_"), e.entity_id
    ids = [e.entity_id for e in entites]
    assert "sensor.chauffage_predictif_etat" in ids and "number.chauffage_predictif_confort" in ids
    assert hass.states.get("number.chauffage_predictif_confort") is not None
    appareils = dr.async_entries_for_config_entry(dr.async_get(hass), entree.entry_id)
    assert len(appareils) == 1 + len(entree.subentries) - sum(1 for s in entree.subentries.values() if s.subentry_type == "zone")
    # En observation, le pilotage réel n'est pas proposé.
    assert hass.states.get("switch.chauffage_predictif_pilotage_reel").state == "unavailable"
    # Un réglage écrit par l'entité arrive dans le moteur.
    await hass.services.async_call("number", "set_value", {"entity_id": "number.chauffage_predictif_confort", "value": 21},
                                   blocking=True)
    assert float(moteur.valeur("input_number.chauffage_confort")) == 21.0
    await hass.config_entries.async_unload(entree.entry_id)
