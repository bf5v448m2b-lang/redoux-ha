"""Une maison sans aucun volet dans Home Assistant : l'installation va au bout et l'intégration tourne, que le
pilotage des volets ait été demandé ou non (rien à piloter, aucune entité de volets créée, aucune erreur)."""
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.chauffage_predictif.const import DOMAIN

from .conftest import passer_infos
from .test_detection import valeurs_proposees
from .test_flux import etape, preparer_maison


@pytest.mark.parametrize("type_chauffage", ["radiateurs", "plancher"])
@pytest.mark.parametrize("volets_pilotes", [False, True])
async def test_installation_complete_sans_volets(hass, services_simules, caplog, type_chauffage, volets_pilotes):
    preparer_maison(hass)
    assert not hass.states.async_entity_ids("cover")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r, type_chauffage, volets_pilotes)
    vus = []
    for _ in range(40):
        if r["type"] is FlowResultType.CREATE_ENTRY:
            break
        vus.append(r["step_id"])
        saisie = valeurs_proposees(r["data_schema"])
        if r["step_id"] == "calendrier_choix":
            saisie = {"mode": "existant"}
        r = await etape(hass, fid, saisie)
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert "volets" not in vus                                   # aucun volet à régler
    await hass.async_block_till_done()
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.state is config_entries.ConfigEntryState.LOADED
    assert not (entree.options.get("volets_pilotage") or {}).get("actif")
    # Aucune entité propre au pilotage des volets.
    assert not [e for e in hass.states.async_entity_ids() if e.startswith(("switch.", "sensor.", "binary_sensor."))
                and "chauffage_predictif" in e and "volet" in e]
    assert not [r_ for r_ in caplog.records if r_.levelname in ("ERROR", "CRITICAL") and "chauffage_predictif" in r_.name]
    await hass.config_entries.async_unload(entree.entry_id)
