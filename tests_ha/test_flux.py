"""Tests des flux de configuration dans HA : assistant initial, options, sous-entrées pièce et zone."""
import copy

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.chauffage_predictif.const import DOMAIN

from .conftest import champ_plat, creer_entree, passer_infos


def preparer_maison(hass):
    """Une pièce HA « Séjour » avec un thermomètre et une tête (appareils distincts) + relais, calendrier, météo."""
    liste = MockConfigEntry(domain="test")
    liste.add_to_hass(hass)
    zone = ar.async_get(hass).async_create("Séjour")
    appareils = dr.async_get(hass)
    d_tete = appareils.async_get_or_create(config_entry_id=liste.entry_id, identifiers={("test", "tete")}, name="Tête séjour")
    d_therm = appareils.async_get_or_create(config_entry_id=liste.entry_id, identifiers={("test", "therm")}, name="Thermomètre")
    entites = er.async_get(hass)
    entites.async_get_or_create("climate", "test", "tete", device_id=d_tete.id, suggested_object_id="test_tete_sejour")
    entites.async_get_or_create("sensor", "test", "therm", device_id=d_therm.id, suggested_object_id="test_therm_sejour")
    appareils.async_update_device(d_tete.id, area_id=zone.id)
    appareils.async_update_device(d_therm.id, area_id=zone.id)
    hass.states.async_set("climate.test_tete_sejour", "heat", {"friendly_name": "Tête séjour", "hvac_action": "idle"})
    hass.states.async_set("sensor.test_therm_sejour", "19", {"device_class": "temperature", "friendly_name": "Thermomètre séjour"})
    hass.states.async_set("switch.test_relais", "off", {})
    hass.states.async_set("calendar.test_cal", "off", {})
    hass.states.async_set("weather.test_meteo", "sunny", {})


async def etape(hass, flux_id, saisie=None):
    return await hass.config_entries.flow.async_configure(flux_id, saisie)


async def test_assistant_complet(hass, services_simules):
    preparer_maison(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"
    fid = r["flow_id"]
    r = await etape(hass, fid, {"observation": True})
    r = await passer_infos(hass, r)
    assert r["step_id"] == "chaudiere"
    r = await etape(hass, fid, {"commande": "relais"})                 # relais : erreur sur le bon champ
    assert r["step_id"] == "chaudiere" and "relais" in r["errors"]
    r = await etape(hass, fid, {"commande": "relais", "relais": "switch.test_relais"})
    assert r["step_id"] == "tetes"
    r = await etape(hass, fid, {"consigne_ouverture": 16, "consigne_fermeture": 20, "avance": {"role": "vanne", "confirmation": "hvac_action"}})
    assert r["step_id"] == "tetes" and "consigne_ouverture" in r["errors"]
    r = await etape(hass, fid, {"consigne_ouverture": 30, "consigne_fermeture": 5, "avance": {"role": "vanne", "confirmation": "hvac_action"}})
    assert r["step_id"] == "meteo"
    # La météo est préremplie sans jamais juger sur le nom : la 1re entité trouvée (ici sans couverture nuageuse).
    suggere = {str(k): (k.description or {}).get("suggested_value") for k in r["data_schema"].schema}
    assert suggere["previsions"] == "weather.test_meteo" and suggere["nebulosite"] is None
    r = await etape(hass, fid, {"previsions": "weather.test_meteo", "avance": {}})
    assert r["step_id"] == "consignes"
    r = await etape(hass, fid, {"confort": 21, "eco": 17, "absent": 14, "hors_gel": 10})
    assert r["step_id"] == "pieces_trouvees"
    r = await etape(hass, fid, {"pieces": ["sejour"]})
    assert r["step_id"] == "constat" and "Séjour" in r["description_placeholders"]["constat"]
    r = await etape(hass, fid, {})
    assert r["step_id"] == "piece"
    # La zone de Home Assistant est préremplie : aucune entité à saisir.
    zone_id = ar.async_get(hass).async_get_area_by_name("Séjour").id
    suggere = {str(k): (k.description or {}).get("suggested_value") for k in r["data_schema"].schema}
    assert suggere["zone_ha"] == zone_id
    with pytest.raises(InvalidData):             # fenêtre sans hauteur : refusée par l'écran lui-même
        await etape(hass, fid, {"nom": "séjour", "zone_ha": zone_id,
                                "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False},
                                "avance_piece": {}, "fenetres_section": {"fenetres": [{"orientation": "SO", "largeur": 100}]}})
    r = await etape(hass, fid, {"nom": "séjour", "zone_ha": zone_id,
                                "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False},
                                "avance_piece": {}, "fenetres_section": {"fenetres": [{"orientation": "SO", "largeur": 150, "hauteur": 200}]}})
    assert r["step_id"] == "zones_choix"
    r = await etape(hass, fid, {"mode": "toutes"})
    assert r["step_id"] == "calendrier_choix"
    assert "Absent" in r["description_placeholders"]["regle"]
    r = await etape(hass, fid, {"mode": "existant"})                      # calendrier existant : seulement lu
    assert r["step_id"] == "calendrier_existant"
    r = await etape(hass, fid, {"calendrier": "calendar.test_cal"})
    assert r["step_id"] == "options"
    r = await etape(hass, fid, {"humidite": False, "volets": False, "essais": True, "piles": False,
                                "gaz_section": {}, "notifications": []})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    assert entree.options["mode"] == "observation" and entree.options["consignes"]["confort"] == 21.0
    assert entree.options["emetteur"] == "radiateurs" and entree.options["type_chauffage"] == "radiateurs"
    types = sorted([s.subentry_type for s in entree.subentries.values()])
    assert types == ["piece", "zone"]
    piece = [s for s in entree.subentries.values() if s.subentry_type == "piece"][0]
    assert piece.data["cle"] == "sejour" and piece.data["fenetres"] == [{"surface": 3.0, "orientation": 225}]
    zone = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    assert zone.data["code"] == "JOUR" and zone.data["pieces"] == ["sejour"]
    assert "titres" not in r["description_placeholders"]
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entree.entry_id)


async def test_assistant_simulation_permise_si_moteur_pyscript(hass):
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["step_id"] == "user" and "simulation est possible" in r["description_placeholders"]["avertissement"]
    assert "pilotage réel" in r["description_placeholders"]["avertissement"]
    r = await etape(hass, r["flow_id"], {"observation": False})
    assert r["type"] is FlowResultType.FORM and not r.get("errors") and r["step_id"] != "user"


async def test_options_menu_et_mode(hass):
    entree = creer_entree()
    entree.add_to_hass(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    assert r["type"] is FlowResultType.MENU and "mode" in r["menu_options"] and "memoire" in r["menu_options"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "tetes"})
    assert r["step_id"] == "tetes"
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"consigne_ouverture": 16, "consigne_fermeture": 20, "avance": {"role": "vanne", "confirmation": "aucune"}})
    assert "consigne_ouverture" in r["errors"]
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"consigne_ouverture": 28, "consigne_fermeture": 5, "avance": {"role": "vanne", "confirmation": "aucune"}})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert entree.options["tetes"]["consigne_ouverture"] == 28 and entree.options["mode"] == "observation"
    assert "calendrier" in entree.options and "pieces" not in entree.options
    # Simulation acceptée même si un moteur pyscript a publié récemment (seul le pilotage réel est bloqué).
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mode"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"actif": True})
    assert r["type"] is FlowResultType.CREATE_ENTRY and entree.options["mode"] == "actif"


async def test_options_calendrier_et_fiche_invalide(hass):
    entree = creer_entree()
    entree.add_to_hass(hass)
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "options"})
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"humidite": False, "volets": False, "essais": True, "piles": False,
                       "gaz_section": {"gazpar": "sensor.test_gaz"}, "notifications": []})
    assert "prix_kwh" in r["errors"]            # le prix du gaz manque : erreur sur son champ


async def test_sous_entree_zone(hass):
    entree = creer_entree()
    entree.add_to_hass(hass)
    manager = hass.config_entries.subentries
    r = await manager.async_init((entree.entry_id, "zone"), context={"source": "user"})
    assert r["step_id"] == "zone"
    r = await manager.async_configure(r["flow_id"], {"nom": "Nuit", "code": "nuit", "pieces": []})
    assert r["errors"] == {"code": "code_invalide", "pieces": "zone_sans_piece"}
    # Libérer une pièce : reconfigurer la zone existante sans « bureau », puis créer la zone « Nuit ».
    z1 = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    r2 = await manager.async_init((entree.entry_id, "zone"), context={"source": "reconfigure", "subentry_id": z1.subentry_id})
    r2 = await manager.async_configure(r2["flow_id"], {"nom": "Jour", "code": "Z1", "pieces": ["sejour", "chambre"]})
    assert r2["type"] is FlowResultType.ABORT and r2["reason"] == "zone_modifiee"
    z1 = entree.subentries[z1.subentry_id]
    assert list(z1.data["pieces"]) == ["sejour", "chambre"]
    r = await manager.async_init((entree.entry_id, "zone"), context={"source": "user"})
    r = await manager.async_configure(r["flow_id"], {"nom": "Pièces de nuit", "pieces": ["bureau"]})   # repère calendrier = initiales du nom
    assert r["type"] is FlowResultType.CREATE_ENTRY
    nouvelle = [s for s in entree.subentries.values() if s.subentry_type == "zone" and s.unique_id == "PDN"]
    assert len(nouvelle) == 1 and list(nouvelle[0].data["pieces"]) == ["bureau"]


async def test_sous_entree_piece_ajout_et_reconfiguration(hass):
    entree = creer_entree()
    entree.add_to_hass(hass)
    manager = hass.config_entries.subentries
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "user"})
    assert r["step_id"] == "piece"              # aucune pièce proposée : saisie directe
    base = {"nom": "Cuisine", "zone": "Z1", "fenetres_section": {},
            "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False,
                              "ouverte_sur": "sejour", "tolerance_ouverte": 1.5}}
    # Entités choisies à la main dans « Avancé » (aucun appareil connu dans ce monde simulé).
    r = await manager.async_configure(r["flow_id"], dict(base, avance_piece={
        "sonde": "sensor.test_cuisine_t", "tetes": ["climate.test_tete_sejour_1"]}))
    assert r["step_id"] == "piece" and "appareils_tetes" in r["errors"]        # tête déjà utilisée par une autre pièce
    r = await manager.async_configure(r["flow_id"], dict(base, avance_piece={
        "sonde": "sensor.test_cuisine_t", "tetes": ["climate.test_tete_cuisine"]},
        fenetres_section={"fenetres": [{"orientation": "N", "largeur": 100, "hauteur": 100}]}))
    assert r["type"] is FlowResultType.CREATE_ENTRY
    cuisine = [s for s in entree.subentries.values() if s.unique_id == "cuisine"][0]
    assert cuisine.data["cle"] == "cuisine" and cuisine.data["ouverte_sur"] == "sejour"
    zone = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    assert "cuisine" in zone.data["pieces"]
    # Reconfiguration : le nom change, la clé reste ; les fenêtres existantes sont reproposées.
    sejour = [s for s in entree.subentries.values() if s.unique_id == "sejour"][0]
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": sejour.subentry_id})
    assert r["step_id"] == "constat"
    r = await manager.async_configure(r["flow_id"], {})
    assert r["step_id"] == "piece"
    # Les fenêtres existantes (connues par leur surface) sont reproposées en dimensions ; les valider ne change rien.
    ancien = copy.deepcopy([dict(w) for w in sejour.data.get("fenetres") or []])
    propose = (champ_plat(r["data_schema"], "fenetres")[0].description or {}).get("suggested_value")
    assert len(propose) == len(ancien) and ancien
    r = await manager.async_configure(r["flow_id"], {"nom": "Grand séjour", "zone": "Z1", "fenetres_section": {"fenetres": propose},
                                                     "avance_piece": {"sonde": "sensor.test_sejour_temperature",
                                                                      "tetes": ["climate.test_tete_sejour_1", "climate.test_tete_sejour_2"]},
                                                     "options_piece": {"douche": False, "occupation_nuit": False, "chaudiere_seule_limitee": False}})
    assert r["step_id"] == "tete"
    r = await manager.async_configure(r["flow_id"], {"nom": "gauche", "avance": {}})
    r = await manager.async_configure(r["flow_id"], {"nom": "droite", "avance": {}})
    assert r["type"] is FlowResultType.ABORT
    sejour = entree.subentries[sejour.subentry_id]
    assert sejour.data["cle"] == "sejour" and sejour.data["nom"] == "Grand séjour" and sejour.title == "Grand séjour"
    assert sejour.data["tetes"][0]["nom"] == "gauche"
    assert [dict(w) for w in sejour.data["fenetres"]] == ancien                    # aucune dérive de surface
