"""Pilotage des volets dans HA : aucune commande sans pilotage réel ni en observation, refus si un autre pilote est
présent, fermeture d'été simulée, action manuelle respectée."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.chauffage_predictif import volets_ha
from custom_components.chauffage_predictif.const import DOMAIN

from .conftest import creer_entree

SEJOUR = "cover.test_sejour_1"            # fenêtre à l'est (90°)
CHAMBRE = "cover.test_chambre_2_1"        # fenêtre au sud-ouest (210°)
SWITCH = "switch.chauffage_predictif_pilotage_reel_volets"
CAPTEUR = "sensor.chauffage_predictif_volets"
EN_COURS = "binary_sensor.chauffage_predictif_commande_volets"
PILOTAGE_CHAUFFAGE = "input_boolean.chauffage_pilotage_reel"
UTC = dt.timezone.utc


def ete(heure_utc, minute=0):
    return dt.datetime(2043, 7, 15, heure_utc, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
def heure_figee(freezer):
    """L'heure réelle ne compte pas : tout le test, rechargements compris, se passe à l'heure simulée de `ete(7)`."""
    freezer.move_to(ete(7))


@pytest.fixture
def covers(hass):
    return {"close": async_mock_service(hass, "cover", "close_cover"), "open": async_mock_service(hass, "cover", "open_cover")}


def poser_volets(hass, etat="open"):
    for e in (SEJOUR, CHAMBRE):
        hass.states.async_set(e, etat, {"current_position": 100 if etat == "open" else 0, "friendly_name": "Volet " + e[-8:]})


async def monter(hass, mode, services_simules, covers, pilotage_chauffage="on", reel_volets=False, reglages=None):
    await hass.config.async_set_time_zone("Europe/Paris")
    hass.config.latitude, hass.config.longitude = 47.0, -1.5
    entree = creer_entree("dix_pieces", mode)
    options = dict(entree.options)
    options["volets_pilotage"] = {"actif": True, "volets": [SEJOUR, CHAMBRE], "chambres": [], "heure_vie": "07:30",
                                  "heure_chambres": "09:00", "soir_avant_min": 30, "plafond_chaud": 24.0,
                                  "periode": "chaude", "ouverts_absence": [], "presence": None}
    options["volets_pilotage"].update(reglages or {})
    options["options"] = dict(options.get("options") or {}, volets=True)        # lecture des volets active
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=options)
    poser_volets(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    moteur = entree.runtime_data
    await moteur.async_attendre_repos()
    moteur.ecrire_reglage(PILOTAGE_CHAUFFAGE, pilotage_chauffage)
    volets = moteur.volets
    volets.memoire = {}
    moteur.horloge = lambda: ete(7)                  # 09:00 à Paris : le soleil frappe la fenêtre est
    covers["close"].clear()
    covers["open"].clear()
    if reel_volets:
        volets.memoire["pilotage_reel"] = True
    return entree, moteur, volets


def situation_chaude():
    """Pièces à 22 °C avec 34 °C prévus : le soleil du matin ferait dépasser le plafond d'été."""
    original = volets_ha.PilotageVolets._lire_entrees

    def lire(self, maintenant):
        ent = original(self, maintenant)
        ent["pieces"] = {d["piece"]: {"temperature": 22.0, "cible": 20.0, "k": 0.025, "g_solaire": 0.28,
                                      "apports_internes": 0.1} for d in self.declares.values()}
        ent["exterieur"] = 30.0
        ent["confort"] = 20.0
        ent["nuages"] = 10.0
        ent["previsions"] = [(1.0, 31.0), (3.0, 34.0), (6.0, 34.0), (12.0, 22.0), (24.0, 34.0), (72.0, 22.0)]
        return ent
    return patch.object(volets_ha.PilotageVolets, "_lire_entrees", lire)


async def test_aucune_commande_sans_pilotage_reel(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    with situation_chaude():
        await volets.async_cycle()
    assert covers["close"] == [] and covers["open"] == []
    assert any(t.split(" ", 1)[1].startswith("Aurait fermé") for t in volets.journal)
    assert volets.mode == "simulation"
    assert hass.states.get(SWITCH).state == "off"            # éteint par défaut
    assert hass.states.get(CAPTEUR).state == "simulation"
    assert hass.states.get(CAPTEUR).attributes["journal"] == volets.journal
    await hass.config_entries.async_unload(entree.entry_id)


async def test_aucune_commande_en_observation(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "observation", services_simules, covers, reel_volets=True)
    with situation_chaude():
        await volets.async_cycle()
    assert covers["close"] == [] and covers["open"] == []
    assert any("observation" in r for r in volets.sans_commande)
    assert any("Aurait fermé" in t for t in volets.journal)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_ordres_possibles_en_simulation_du_chauffage(hass, services_simules, covers):
    """Le pilotage des volets ne dépend pas de celui du chauffage : ordres permis chauffage en simulation, aucun en observation."""
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, pilotage_chauffage="off", reel_volets=True)
    with situation_chaude():
        await volets.async_cycle()
    assert volets.sans_commande == []
    assert covers["close"] != []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_autre_moteur_en_simulation_ne_bloque_pas(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    hass.states.async_set("pyscript.chauffage_regulateur", "reel", {"mode": "REEL"})
    hass.states.async_set("pyscript.chauffage_volets", "simulation")
    assert not volets_ha.autre_pilote(hass)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    assert hass.states.get(SWITCH).state == "on" and volets.pilotage_reel_voulu
    assert ir.async_get(hass).async_get_issue(DOMAIN, volets_ha.ID_AUTRE_PILOTE) is None
    await hass.config_entries.async_unload(entree.entry_id)


async def test_refus_si_un_autre_pilote_est_present(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    hass.states.async_set("pyscript.chauffage_volets", "reel")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    assert hass.states.get(SWITCH).state == "off" and not volets.pilotage_reel_voulu
    assert ir.async_get(hass).async_get_issue(DOMAIN, volets_ha.ID_AUTRE_PILOTE) is not None
    with situation_chaude():
        await volets.async_cycle()
    assert covers["close"] == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_fermeture_d_ete_simulee_puis_commandee(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    with situation_chaude():
        await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
        await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"
    fermes = [c.data["entity_id"] for c in covers["close"]]
    assert SEJOUR in fermes and CHAMBRE not in fermes                 # est exposé le matin, sud-ouest pas encore
    assert covers["open"] == []
    assert hass.states.get(EN_COURS).state == "on"
    assert any(t.split(" ", 1)[1].startswith("Fermeture de") and "°C prévus" in t for t in volets.journal)
    assert hass.states.get(CAPTEUR).state == "reel"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_action_manuelle_respectee(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True)
    with situation_chaude():
        await volets.async_cycle()
        assert [c.data["entity_id"] for c in covers["close"]] == [SEJOUR]
        hass.states.async_set(SEJOUR, "closed", {"current_position": 0})        # le volet a obéi
        moteur.horloge = lambda: ete(7, 10)
        await volets.async_cycle()
        hass.states.async_set(SEJOUR, "open", {"current_position": 100})       # la personne le rouvre à la main
        moteur.horloge = lambda: ete(7, 40)
        covers["close"].clear()
        await volets.async_cycle()
    assert covers["close"] == [] and covers["open"] == []
    assert any("ouvert à la main" in t for t in volets.journal)
    assert "action manuelle" in volets.publication["volets"][SEJOUR]["motif"]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_ecran_options_volets(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers)
    flux = await hass.config_entries.options.async_init(entree.entry_id)
    suite = await hass.config_entries.options.async_configure(flux["flow_id"], {"next_step_id": "volets"})
    assert suite["type"] == "form" and suite["step_id"] == "volets"
    erreur = await hass.config_entries.options.async_configure(
        flux["flow_id"], {"actif": True, "volets": [], "heure_vie": "07:30:00", "heure_chambres": "09:00:00",
                          "soir_avant_min": 30, "plafond_chaud": 24, "periode": "auto"})
    assert erreur["type"] == "form" and erreur["errors"] == {"volets": "volets_aucun_choisi"}
    fin = await hass.config_entries.options.async_configure(
        flux["flow_id"], {"actif": True, "volets": [SEJOUR], "chambres": ["chambre_2"], "heure_vie": "08:00:00",
                          "heure_chambres": "09:30:00", "soir_avant_min": 20, "plafond_chaud": 25, "periode": "chaude"})
    assert fin["type"] == "create_entry"
    enregistre = fin["data"]["volets_pilotage"]
    assert enregistre["volets"] == [SEJOUR] and enregistre["periode"] == "chaude" and enregistre["plafond_chaud"] == 25.0 and enregistre["chambres"] == ["chambre_2"]
    assert fin["data"]["mode"] == "actif"                           # le reste des options est conservé
    await hass.async_block_till_done()
