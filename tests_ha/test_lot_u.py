"""Écritures d'état toujours dans la boucle de HA ; « reel » restauré jamais publié sans pilotage réel voulu ;
autre moteur en simulation : le pilotage réel est possible."""
import logging
from unittest.mock import patch

from homeassistant.util import dt as dt_util

from custom_components.chauffage_predictif import file_radio, file_radio_ha, mise_en_service
from custom_components.chauffage_predictif.moteur_ha import MoteurHA

from custom_components.chauffage_predictif.const import CLE_MEMOIRE
from .conftest import creer_entree
from .test_integration import installer
from .test_lot7 import entite
from .test_mise_en_service import _options_actif

ORDRES = "sensor.chauffage_predictif_ordres_radio"
ETAT = "sensor.chauffage_predictif_etat"
PILOTAGE = "switch.chauffage_predictif_pilotage_reel"
ETAPE = "sensor.chauffage_predictif_mise_en_service"


async def test_notification_depuis_un_autre_fil(hass, services_simules, caplog):
    """Le moteur travaille dans un autre fil : une notification venue de là met l'état à jour, sans aucune erreur."""
    entree, moteur = await installer(hass)
    file = moteur.file_radio
    avant = hass.states.get(ORDRES).state
    caplog.set_level(logging.ERROR)

    def depuis_un_fil():
        file.compteur.noter(file.maintenant(), "tete_test", file.jour())
        file._notifier()
        moteur.volets._notifier()
        moteur.signal._notifier()
        moteur.decalages._notifier()
    await hass.async_add_executor_job(depuis_un_fil)
    await hass.async_block_till_done()
    assert int(hass.states.get(ORDRES).state) == int(avant) + 1
    erreurs = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert not erreurs, erreurs
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reel_restaure_jamais_publie_sans_pilotage_reel(hass, hass_storage, services_simules):
    """Mémoire restaurée avec un régulateur « reel » (repris de l'ancien moteur), pilotage réel éteint, mode actif :
    l'état publié est « simulation » dès le chargement et aucun ordre ne part."""
    maj = dt_util.utcnow().isoformat()
    hass_storage[CLE_MEMOIRE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": {
        "version_moteur": 1, "enregistre_le": maj,
        "cles": {"pyscript.chauffage_regulateur": {"v": "reel", "a": {"mode": "REEL", "pilotage_reel_demande": True}, "maj": maj}},
        "reglages": {"input_boolean.chauffage_pilotage_reel": {"v": "off", "a": {}, "maj": maj}}}}
    entree = creer_entree("radiateurs_3_pieces", "actif")
    entree.add_to_hass(hass)
    vus = []
    with patch.object(MoteurHA, "_demarrage", lambda self, _hass: None):         # le moteur n'a encore rien calculé
        assert await hass.config_entries.async_setup(entree.entry_id)
        await hass.async_block_till_done()
        vus.append(hass.states.get(ETAT).state)
        moteur = entree.runtime_data
        assert moteur.valeur("pyscript.chauffage_regulateur") == "simulation"
        assert moteur.attributs("pyscript.chauffage_regulateur").get("mode") == "SIMULATION_AUCUNE_COMMANDE"
    assert vus == ["simulation"], vus
    for service in ("climate.set_temperature", "climate.set_hvac_mode", "switch.turn_on", "switch.turn_off", "number.set_value"):
        assert not services_simules[service], service
    await hass.config_entries.async_unload(entree.entry_id)


async def test_reel_voulu_reste_publie(hass, hass_storage, services_simules):
    """Pilotage réel voulu en mode actif : l'état restauré n'est pas touché."""
    maj = dt_util.utcnow().isoformat()
    hass_storage[CLE_MEMOIRE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": {
        "version_moteur": 1, "enregistre_le": maj,
        "cles": {"pyscript.chauffage_regulateur": {"v": "reel", "a": {"mode": "REEL"}, "maj": maj}},
        "reglages": {"input_boolean.chauffage_pilotage_reel": {"v": "on", "a": {}, "maj": maj}}}}
    entree = creer_entree("radiateurs_3_pieces", "actif")
    entree.add_to_hass(hass)
    with patch.object(MoteurHA, "_demarrage", lambda self, _hass: None):
        assert await hass.config_entries.async_setup(entree.entry_id)
        await hass.async_block_till_done()
        assert entree.runtime_data.valeur("pyscript.chauffage_regulateur") == "reel"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_autre_moteur_en_simulation_pilotage_reel_possible(hass, services_simules):
    """L'autre moteur publie toujours mais en simulation : l'interrupteur est disponible et
    s'allume, les volets aussi, et la mise en service est « pret »."""
    entree, moteur = await installer(hass, mode="actif")
    tetes, opts = _options_actif(entree)
    hass.config_entries.async_update_entry(entree, options=opts)
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("pyscript.chauffage_regulateur", "simulation", {"mode": "SIMULATION_AUCUNE_COMMANDE"})
    hass.states.async_set("pyscript.chauffage_volets", "simulation", {})
    for entity_id in (PILOTAGE, ETAPE):
        entite(hass, entity_id).async_schedule_update_ha_state()
    await hass.async_block_till_done()
    assert hass.states.get(PILOTAGE).state != "unavailable"
    assert mise_en_service.etat(entree.options, tetes=tetes, autre_moteur=False)["etape"] == "pret"
    assert hass.states.get(ETAPE).state == "pret", hass.states.get(ETAPE)
    await entite(hass, PILOTAGE).async_turn_on()
    assert str(entree.runtime_data.valeur("input_boolean.chauffage_pilotage_reel")) == "on"      # l'entrée a été rechargée
    entite(hass, ETAPE).async_schedule_update_ha_state()
    await hass.async_block_till_done()
    assert hass.states.get(ETAPE).state == "reel"
    from custom_components.chauffage_predictif import volets_ha
    assert not volets_ha.autre_pilote(hass)
    await hass.config_entries.async_unload(entree.entry_id)
