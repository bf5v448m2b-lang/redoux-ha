"""Tests de l'intégration dans Home Assistant : installation, observation, mémoire, services, rechargement."""
import datetime as dt

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.chauffage_predictif.const import CLE_MEMOIRE, CLE_MEMOIRE_VEILLE, DOMAIN

from .conftest import creer_entree

NOM_REGULATEUR = "pyscript.chauffage_regulateur"
NOM_CONFORT = "input_number.chauffage_confort"


async def installer(hass, mode="observation", nom_fiche="radiateurs_3_pieces"):
    entree = creer_entree(nom_fiche, mode)
    entree.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    moteur = entree.runtime_data
    assert await moteur.async_attendre_repos()
    return entree, moteur


async def avancer(hass, freezer, moteur, secondes):
    freezer.tick(dt.timedelta(seconds=secondes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert await moteur.async_attendre_repos()


async def test_installation_et_demarrage(hass, services_simules):
    entree, moteur = await installer(hass)
    assert entree.state is ConfigEntryState.LOADED
    assert moteur.mode == "observation" and moteur.demarre
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()
    assert moteur.valeur(NOM_REGULATEUR) is not None            # le moteur a calculé au démarrage
    assert moteur.dernier_calcul is not None
    assert len(moteur.modules) == 11
    assert len(moteur.contexte.pyscript.config["chauffage"]["pieces"]) == 3         # fiche reconstruite depuis les sous-entrées
    assert not moteur.modules["regulateur"].ERREURS_FICHE, moteur.modules["regulateur"].ERREURS_FICHE
    assert await hass.config_entries.async_unload(entree.entry_id)
    assert entree.state is ConfigEntryState.NOT_LOADED


async def test_observation_aucun_appel_hors_lectures(hass, freezer, services_simules):
    """1 h simulée en observation : aucune commande vers climate, switch, number, notifications ; commandes retenues."""
    entree, moteur = await installer(hass)
    for _ in range(12):
        await avancer(hass, freezer, moteur, 300)
    for cle in ["climate.set_temperature", "climate.set_hvac_mode", "switch.turn_on", "switch.turn_off", "number.set_value",
                "persistent_notification.create", "persistent_notification.dismiss", "notify.mobile_app_test"]:
        assert services_simules[cle] == [], cle
    assert len(services_simules["calendar.get_events"]) >= 12          # les lectures passent
    assert moteur.commandes_retenues.total > 0
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_barriere_observation_et_actif(hass, services_simules):
    entree, moteur = await installer(hass)
    donnees = {"entity_id": "climate.test_exemple", "temperature": 21}
    await hass.async_add_executor_job(moteur.appeler_service, "climate", "set_temperature", donnees, False)
    assert services_simules["climate.set_temperature"] == []
    assert moteur.commandes_retenues.liste()[-1]["service"] == "set_temperature"
    reponse = await hass.async_add_executor_job(moteur.appeler_service, "calendar", "get_events", {"entity_id": "calendar.exemple"}, True)
    assert reponse == {}
    assert len(services_simules["calendar.get_events"]) >= 1
    await hass.config_entries.async_unload(entree.entry_id)

    entree2 = creer_entree(mode="actif")
    entree2.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entree2.entry_id)
    moteur2 = entree2.runtime_data
    await moteur2.async_attendre_repos()
    avant = len(services_simules["climate.set_temperature"])
    await hass.async_add_executor_job(moteur2.appeler_service, "climate", "set_temperature", donnees, False)
    assert len(services_simules["climate.set_temperature"]) == avant + 1
    await hass.async_add_executor_job(moteur2.appeler_service, "persistent_notification", "create",
                                      {"notification_id": "essai", "title": "t", "message": "m"}, False)
    assert services_simules["persistent_notification.create"][-1].data["notification_id"] == "chauffage_predictif_essai"
    await hass.config_entries.async_unload(entree2.entry_id)


async def test_declencheur_etat_et_maintien(hass, freezer, services_simules):
    """Un changement d'état de HA déclenche le moteur ; le maintien `state_hold` part 125 s après l'arrêt du relais."""
    entree, moteur = await installer(hass)
    relais = moteur.modules["regulateur"].RELAIS
    spy = []
    for d in moteur.contexte.declencheurs.etats:
        if d.fonction.__name__ == "regulateur_apres_arret_relais":
            ancien = d.fonction

            def espion(ancien=ancien):
                spy.append(1)
                return ancien()
            espion.__name__ = "regulateur_apres_arret_relais"
            d.fonction = espion
    hass.states.async_set(relais, "on")
    await hass.async_block_till_done()
    await moteur.async_attendre_repos()
    hass.states.async_set(relais, "off")
    await hass.async_block_till_done()
    await avancer(hass, freezer, moteur, 100)
    assert spy == []
    await avancer(hass, freezer, moteur, 30)
    assert spy == [1]
    # Une remise en marche avant l'échéance annule le maintien.
    hass.states.async_set(relais, "on")
    await hass.async_block_till_done()
    hass.states.async_set(relais, "off")
    await hass.async_block_till_done()
    await avancer(hass, freezer, moteur, 60)
    hass.states.async_set(relais, "on")
    await hass.async_block_till_done()
    await avancer(hass, freezer, moteur, 120)
    assert spy == [1]
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_memoire_sauvegardee_et_restauree(hass, hass_storage, services_simules):
    entree, moteur = await installer(hass)
    moteur.ecrire_reglage(NOM_CONFORT, "21.5")
    await hass.config_entries.async_unload(entree.entry_id)
    contenu = hass_storage[CLE_MEMOIRE]["data"]
    assert contenu["reglages"][NOM_CONFORT]["v"] == "21.5"
    assert NOM_REGULATEUR + "_memoire" in contenu["cles"]
    assert "enregistre_le" in contenu
    assert await hass.config_entries.async_setup(entree.entry_id)
    nouveau = entree.runtime_data
    assert nouveau is not moteur
    assert nouveau.valeur(NOM_CONFORT) == "21.5"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_copie_de_la_veille(hass, hass_storage, services_simules):
    hass_storage[CLE_MEMOIRE] = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": {
        "version_moteur": 1, "cles": {}, "reglages": {NOM_CONFORT: {"v": "19.0", "a": {}, "maj": "2000-01-01T00:00:00+00:00"}},
        "enregistre_le": "2000-01-01T10:00:00+00:00"}}
    entree, moteur = await installer(hass)
    assert moteur.valeur(NOM_CONFORT) == "19.0"
    await hass.config_entries.async_unload(entree.entry_id)
    veille = hass_storage[CLE_MEMOIRE_VEILLE]["data"]
    assert veille["jour"] == "2000-01-01" and veille["donnees"]["reglages"][NOM_CONFORT]["v"] == "19.0"


async def test_memoire_illisible_jamais_ecrasee(hass, hass_storage, services_simules):
    illisible = {"version": 1, "minor_version": 1, "key": CLE_MEMOIRE, "data": {"n_importe": "quoi"}}
    hass_storage[CLE_MEMOIRE] = illisible
    entree, moteur = await installer(hass)
    assert entree.state is ConfigEntryState.LOADED and moteur.memoire.protegee
    moteur.ecrire_reglage(NOM_CONFORT, "22.0")
    await hass.config_entries.async_unload(entree.entry_id)
    assert hass_storage[CLE_MEMOIRE]["data"] == {"n_importe": "quoi"}


async def test_suppression_archive_la_memoire(hass, hass_storage, services_simules):
    entree, moteur = await installer(hass)
    moteur.ecrire_reglage(NOM_CONFORT, "20.5")
    await hass.config_entries.async_unload(entree.entry_id)
    await hass.config_entries.async_remove(entree.entry_id)
    archives = [cle for cle in hass_storage if cle.startswith(DOMAIN + ".memoire_archive_")]
    assert len(archives) == 1
    assert hass_storage[archives[0]]["data"]["reglages"][NOM_CONFORT]["v"] == "20.5"
    assert CLE_MEMOIRE in hass_storage            # jamais effacée


async def test_services(hass, services_simules):
    entree, moteur = await installer(hass)
    reponse = await hass.services.async_call(DOMAIN, "lire_etat", {}, blocking=True, return_response=True)
    assert reponse["mode"] == "observation" and NOM_REGULATEUR in reponse["cles"]
    assert reponse["cles"][NOM_REGULATEUR]["attributs"]
    await hass.services.async_call(DOMAIN, "signaler_suivi", {"etat": "en_cours"}, blocking=True)
    assert moteur.valeur("pyscript.chauffage_suivi_claude") == "en_cours"
    with pytest.raises(Exception):
        await hass.services.async_call(DOMAIN, "signaler_suivi", {"etat": "inconnu"}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "apprentissage_reinitialiser", {"confirmer": False}, blocking=True)
    await hass.services.async_call(DOMAIN, "recalculer", {}, blocking=True)
    debut = dt_util.now() + dt.timedelta(days=3)
    await hass.services.async_call(DOMAIN, "essai_programmer", {
        "zone": "Z1", "mode": "confort", "debut": debut, "fin": debut + dt.timedelta(hours=2), "motif": "essai"}, blocking=True)
    essais = moteur.attributs("pyscript.chauffage_essais")
    assert essais["dernier_resultat"]["demande"]["zone"] == "Z1"
    assert moteur.erreurs.total == 0, moteur.erreurs.liste()
    await hass.config_entries.async_unload(entree.entry_id)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "lire_etat", {}, blocking=True, return_response=True)


async def test_rechargement_sur_changement_d_options(hass, services_simules):
    entree, moteur = await installer(hass)
    hass.config_entries.async_update_entry(entree, options={**entree.options, "mode": "actif"})
    await hass.async_block_till_done()
    assert entree.state is ConfigEntryState.LOADED
    assert entree.runtime_data is not moteur and entree.runtime_data.mode == "actif"
    await entree.runtime_data.async_attendre_repos()
    await hass.config_entries.async_unload(entree.entry_id)
