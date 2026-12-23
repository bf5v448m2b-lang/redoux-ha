"""File des ordres radio dans HA : espacement des ordres, coupure immédiate, doublons, capteur, réparations, onglet."""
import asyncio
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.template import Template
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service  # noqa: F401

from custom_components.chauffage_predictif import file_radio, file_radio_ha, tableau, volets_ha, volets_pur
from custom_components.chauffage_predictif.const import DOMAIN

from .test_fonctions import installer, vues
from .test_volets_pilotage import CHAMBRE, SEJOUR, covers, monter, ete, poser_volets, situation_chaude  # noqa: F401

CAPTEUR = "sensor.chauffage_predictif_ordres_radio"
TETE = "climate.test_tete_sejour_1"
UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def heure_figee(freezer):
    freezer.move_to(dt.datetime(2043, 7, 15, 7, 0, tzinfo=UTC))


def poser_horloge(hass):
    """File de l'instance, avec une horloge fixe et une attente notée (au lieu d'attendre pour de vrai)."""
    file = file_radio_ha.obtenir(hass)
    file.attentes = []

    async def dormir(secondes):
        file.attentes.append(round(secondes, 3))
    file.horloge = lambda: 1000.0
    file.dormir = dormir
    return file


def issues(hass):
    return {i for (d, i) in ir.async_get(hass).issues if d == DOMAIN and i.startswith("ordres_radio")}


async def test_rafale_de_volets_espacee(hass, services_simules):
    clos = async_mock_service(hass, "cover", "close_cover")
    file = poser_horloge(hass)
    await asyncio.gather(*[file.appeler("cover", "close_cover", {"entity_id": "cover.v%d" % i}, blocking=False,
                                        ecart_s=file_radio.ECART_VOLETS_S) for i in range(7)])
    assert len(clos) == 7
    assert file.attentes == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]        # le premier part tout de suite, puis 1 s d'écart


async def test_volets_envoyes_l_un_apres_l_autre(hass, services_simules, covers):
    entree, moteur, volets = await monter(hass, "actif", services_simules, covers, reel_volets=True)
    file = poser_horloge(hass)
    with patch.object(volets_pur, "cycle", lambda *a, **k: ([(SEJOUR, "close_cover"), (CHAMBRE, "close_cover")], {})):
        await volets.async_cycle()
    assert [c.data["entity_id"] for c in covers["close"]] == [SEJOUR, CHAMBRE]
    assert file.attentes == [1.0]                                 # 1 s entre deux volets
    await hass.config_entries.async_unload(entree.entry_id)


async def test_ordres_aux_appareils_espaces_de_demi_seconde(hass, services_simules):
    file = poser_horloge(hass)
    await asyncio.gather(*[file.appeler("climate", "set_temperature", {"entity_id": "climate.t%d" % i, "temperature": 20},
                                        blocking=True) for i in range(4)])
    assert len(services_simules["climate.set_temperature"]) == 4
    assert file.attentes == [0.5, 1.0, 1.5]


async def test_coupure_du_relais_immediate(hass, services_simules):
    file = poser_horloge(hass)
    appel = [file.appeler("climate", "set_temperature", {"entity_id": "climate.t%d" % i, "temperature": 20}) for i in range(5)]
    appel.append(file.appeler("switch", "turn_off", {"entity_id": "switch.test_chaudiere"}))
    appel.append(file.appeler("switch", "turn_off", {"entity_id": "switch.test_chaudiere"}))     # jamais sautée
    await asyncio.gather(*appel)
    assert len(services_simules["switch.turn_off"]) == 2
    assert len(file.attentes) == 4 and file.attentes == [0.5, 1.0, 1.5, 2.0]     # seuls les 4 derniers ordres attendent
    # la coupure ne compte pas dans les attentes et part sans délai, même derrière une longue file
    file2 = poser_horloge(hass)
    await file2.appeler("switch", "turn_off", {"entity_id": "switch.test_chaudiere"})
    assert file2.attentes == []


async def test_appels_hors_appareils_jamais_retardes(hass, services_simules):
    file = poser_horloge(hass)
    for _ in range(5):
        await file.appeler("calendar", "get_events", {"entity_id": "calendar.test_chauffage"}, blocking=True,
                           return_response=True)
        await file.appeler("persistent_notification", "create", {"message": "x"})
    assert file.attentes == [] and file.ordres_derniere_heure() == 0


async def test_ordre_identique_saute_puis_renvoye(hass, services_simules, freezer):
    file = poser_horloge(hass)
    donnees = {"entity_id": TETE, "temperature": 21}
    await file.appeler("climate", "set_temperature", donnees)
    await file.appeler("climate", "set_temperature", dict(donnees))
    assert len(services_simules["climate.set_temperature"]) == 1 and file.sautes == 1
    await file.appeler("climate", "set_temperature", {"entity_id": TETE, "temperature": 5})
    await file.appeler("climate", "set_temperature", donnees)                  # autre ordre entre les deux : renvoyé
    assert len(services_simules["climate.set_temperature"]) == 3
    freezer.tick(31)
    await file.appeler("climate", "set_temperature", donnees)
    await file.appeler("climate", "set_temperature", {"entity_id": TETE, "temperature": 5})
    freezer.tick(31)
    await file.appeler("climate", "set_temperature", {"entity_id": TETE, "temperature": 5})
    assert len(services_simules["climate.set_temperature"]) == 6


async def test_minuterie_et_coupure_jamais_sautees(hass, services_simules):
    reponse = async_mock_service(hass, "zha", "issue_zigbee_cluster_command")
    file = poser_horloge(hass)
    commande = {"ieee": "00:11:22", "endpoint_id": 1, "cluster_id": 6, "command": 66}
    await file.appeler("zha", "issue_zigbee_cluster_command", commande)
    await file.appeler("zha", "issue_zigbee_cluster_command", dict(commande))
    for _ in range(2):
        await file.appeler("switch", "turn_off", {"entity_id": "switch.test_chaudiere"})
    assert len(reponse) == 2 and len(services_simules["switch.turn_off"]) == 2 and file.sautes == 0


async def test_ordre_en_echec_n_est_pas_un_doublon(hass, services_simules):
    file = poser_horloge(hass)
    donnees = {"entity_id": TETE, "temperature": 21}

    async def en_panne(appel):
        raise RuntimeError("tête injoignable")
    hass.services.async_register("climate", "set_temperature", en_panne)
    with pytest.raises(RuntimeError):
        await file.appeler("climate", "set_temperature", donnees)
    recu = async_mock_service(hass, "climate", "set_temperature")
    await file.appeler("climate", "set_temperature", donnees)
    assert len(recu) == 1 and file.sautes == 0


async def test_capteur_et_reparation_du_total(hass, services_simules, freezer):
    entree = await installer(hass, "mixte_relais")
    file = poser_horloge(hass)
    assert hass.states.get(CAPTEUR).state == "0"
    for i in range(120):
        await file.appeler("number", "set_value", {"entity_id": "number.relais_%d" % (i % 4), "value": i})
    assert hass.states.get(CAPTEUR).state == "120" and issues(hass) == set()
    await file.appeler("number", "set_value", {"entity_id": "number.relais_0", "value": 999})
    attributs = hass.states.get(CAPTEUR).attributes
    assert hass.states.get(CAPTEUR).state == "121" and attributs["aujourd_hui"] == 121
    assert issues(hass) == {file_radio_ha.ID_REPARATION_TOTAL}
    assert len(attributs["plus_sollicites"]) == 4 and len(attributs["lignes"]) == 4
    assert all("number." not in l for l in attributs["lignes"])                # jamais d'identifiant affiché
    freezer.tick(3601)
    file._sur_periode(None)
    await hass.async_block_till_done()
    assert hass.states.get(CAPTEUR).state == "0" and issues(hass) == set()
    assert hass.states.get(CAPTEUR).attributes["aujourd_hui"] == 121 or hass.states.get(CAPTEUR).attributes["aujourd_hui"] == 0
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reparation_d_un_appareil_a_pile(hass, services_simules, freezer):
    entree = await installer(hass, "mixte_relais")
    appareil = dr.async_get(hass).async_get_or_create(config_entry_id=entree.entry_id, identifiers={("zha", "tete1")},
                                                      name="Tête du séjour")
    registre = er.async_get(hass)
    registre.async_get_or_create("climate", "zha", "tete1_c", suggested_object_id="test_tete_sejour_1", device_id=appareil.id,
                                 config_entry=entree)
    registre.async_get_or_create("number", "zha", "tete1_n", suggested_object_id="test_tete_sejour_1_decalage",
                                 device_id=appareil.id, config_entry=entree)
    file = poser_horloge(hass)
    file._pile = None
    for i in range(30):
        await file.appeler("climate", "set_temperature", {"entity_id": TETE, "temperature": 10 + i})
    assert issues(hass) == set()
    await file.appeler("number", "set_value", {"entity_id": "number.test_tete_sejour_1_decalage", "value": -5})   # même appareil
    ids = issues(hass)
    assert len(ids) == 1 and list(ids)[0].startswith(file_radio_ha.PREFIXE_REPARATION_APPAREIL)
    probleme = ir.async_get(hass).async_get_issue(DOMAIN, list(ids)[0])
    assert probleme.translation_placeholders == {"appareil": "Tête du séjour", "nombre": "31"}
    assert probleme.translation_key == "ordres_radio_appareil" and probleme.severity == ir.IssueSeverity.WARNING
    assert hass.states.get(CAPTEUR).attributes["plus_sollicites"][0] == {"nom": "Tête du séjour", "derniere_heure": 31,
                                                                          "aujourd_hui": 31}
    freezer.tick(3601)
    file._sur_periode(None)
    assert issues(hass) == set()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_relais_sur_secteur_sans_reparation(hass, services_simules):
    entree = await installer(hass, "mixte_relais")
    file = poser_horloge(hass)
    for i in range(60):
        await file.appeler("number", "set_value", {"entity_id": "number.sur_secteur", "value": i})
    assert issues(hass) == set()                                  # 60 < 120 en tout et l'appareil n'est pas à pile
    await hass.config_entries.async_unload(entree.entry_id)


async def test_onglet_piles_et_signal_ordres_du_jour(hass, services_simules):
    entree = await installer(hass, "mixte_relais", options={"piles": True})
    file = poser_horloge(hass)
    await file.appeler("number", "set_value", {"entity_id": "number.test_tete_sejour_1_decalage", "value": 1})
    await file.appeler("number", "set_value", {"entity_id": "number.test_tete_sejour_1_decalage", "value": 2})
    await hass.async_block_till_done()
    panneau = hass.data["lovelace"].dashboards[tableau.URL_PANNEAU]
    vue = [v for v in (await panneau.async_load(False))["views"] if v["title"] == "Piles et signal"][0]
    carte = [c for c in vue["cards"] if c.get("title") == "Ordres envoyés aujourd'hui"][0]
    rendu = Template(carte["content"], hass).async_render()
    assert "2 au total" in rendu and "2 ordres" in rendu and "number." not in rendu
    await hass.config_entries.async_unload(entree.entry_id)


async def test_rallumer_apres_une_coupure_n_est_pas_un_doublon(hass, services_simules):
    file = poser_horloge(hass)
    for service in ("turn_on", "turn_off", "turn_on"):
        await file.appeler("switch", service, {"entity_id": "switch.test_radiateur"})
    assert len(services_simules["switch.turn_on"]) == 2 and len(services_simules["switch.turn_off"]) == 1
