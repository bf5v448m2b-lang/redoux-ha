"""Radiateurs électriques, troisième relecture HACS : en quittant le pilotage réel, Redoux éteint les relais, puis ne les commande
plus. Un autre chauffage peut les rallumer, même au-dessus de la température Éco, même après un redémarrage."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.components import persistent_notification
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.chauffage_predictif import moteur_ha
from custom_components.chauffage_predictif.climate import RadiateurElectrique
from custom_components.chauffage_predictif.const import CLE_RADIATEURS_EN_SORTIE
from custom_components.chauffage_predictif.moteur_ha import NOM_GENERAL, NOM_PILOTAGE_REEL, NOTIFICATION_RADIATEURS

from . import test_radiateurs_electriques as tr
from .test_radiateurs_electriques import R_BUREAU, R_CHAMBRE, R_SEJOUR_1, R_SEJOUR_2, TETE_SEJOUR_1
from .test_simulation_arret import GESTES, arreter, changer, poser_temoin

SONDE = "sensor.test_sejour_temperature"
TOUS = (R_SEJOUR_1, R_SEJOUR_2, R_CHAMBRE, R_BUREAU)


def notification(hass):
    return persistent_notification._async_get_or_create_notifications(hass).get(NOTIFICATION_RADIATEURS)


async def regler(hass, entree, nom, valeur):
    entree.runtime_data.ecrire_reglage(nom, valeur)
    await hass.async_block_till_done()
    assert await entree.runtime_data.async_attendre_repos()
    await hass.async_block_till_done()


async def installer_pilote(hass, services_simules):
    """Pilotage réel allumé pour de vrai (le moteur calcule), puis deux radiateurs allumés."""
    entree, appels = await tr.installer(hass, services_simules)
    await regler(hass, entree, "input_number.chauffage_eco", "17.0")
    await regler(hass, entree, NOM_GENERAL, "on")
    await regler(hass, entree, NOM_PILOTAGE_REEL, "on")
    assert entree.runtime_data.commande_radiateurs
    for relais in (R_SEJOUR_1, R_BUREAU):
        hass.states.async_set(relais, "on")
    await hass.async_block_till_done()
    assert await entree.runtime_data.async_attendre_repos()
    for relais in (R_SEJOUR_1, R_BUREAU):
        hass.states.async_set(relais, "on")                        # le moteur a pu les éteindre entre-temps
    await hass.async_block_till_done()
    appels.clear()
    return entree, appels


async def passer_le_temps(hass, freezer, minutes, temperature="19.0"):
    """Le temps avance, le thermomètre bouge, le moteur calcule."""
    for i in range(minutes):
        freezer.tick(dt.timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        hass.states.async_set(SONDE, "%.1f" % (float(temperature) + (i % 2) / 10), {"device_class": "temperature"})
        await hass.async_block_till_done()


@pytest.mark.parametrize("nom", [NOM_PILOTAGE_REEL, NOM_GENERAL])
async def test_un_autre_chauffage_rallume_apres_la_sortie(hass, services_simules, freezer, nom):
    """Le scénario du relecteur : Éco à 17 °C, pièce à 19 °C, l'ancienne automatisation allume le radiateur."""
    entree, appels = await installer_pilote(hass, services_simules)
    await regler(hass, entree, nom, "off")
    assert sorted(appels) == [("off", R_BUREAU), ("off", R_SEJOUR_1)]                       # une fois chacun, et rien d'autre
    assert bool(notification(hass)) is (nom == NOM_PILOTAGE_REEL)
    appels.clear()
    for relais in TOUS:
        hass.states.async_set(relais, "on")
    await hass.async_block_till_done()
    await passer_le_temps(hass, freezer, 45)
    await entree.runtime_data.appuyer("recalculer")
    await hass.async_block_till_done()
    assert appels == [] and all(hass.states.get(r).state == "on" for r in TOUS)
    # Pièce froide, relais éteints par l'autre chauffage : Redoux ne les rallume pas non plus.
    for relais in TOUS:
        hass.states.async_set(relais, "off")
    await passer_le_temps(hass, freezer, 15, "14.0")
    assert appels == []
    await regler(hass, entree, nom, "on")                                                   # Redoux reprend la main
    assert notification(hass) is None and entree.runtime_data.commande_radiateurs
    await hass.config_entries.async_unload(entree.entry_id)


@pytest.mark.parametrize("geste", GESTES)
async def test_arreter_l_integration_apres_la_sortie_ne_coupe_rien(hass, services_simules, geste):
    entree, appels = await installer_pilote(hass, services_simules)
    await regler(hass, entree, NOM_PILOTAGE_REEL, "off")
    appels.clear()
    hass.states.async_set(R_SEJOUR_1, "on")
    await hass.async_block_till_done()
    await arreter(hass, entree, geste)
    assert appels == [] and hass.states.get(R_SEJOUR_1).state == "on"


async def test_arret_perdu_renvoye_puis_abandonne(hass, services_simules, freezer):
    """Un relais qui ne répond pas « éteint » reçoit l'arrêt chaque minute, 15 minutes au plus."""
    entree, appels = await installer_pilote(hass, services_simules)

    async def perdu(call):
        appels.append(("off", call.data["entity_id"]))
        if call.data["entity_id"] == R_BUREAU:
            raise HomeAssistantError("relais injoignable")
    hass.services.async_register("switch", "turn_off", perdu)
    await regler(hass, entree, NOM_PILOTAGE_REEL, "off")
    await passer_le_temps(hass, freezer, 3)
    for relais in (R_SEJOUR_1, R_BUREAU):
        assert appels.count(("off", relais)) == 4, appels
    hass.states.async_set(R_SEJOUR_1, "off")                                                # il a répondu
    await hass.async_block_till_done()
    hass.states.async_set(R_SEJOUR_1, "on")                                                 # rallumé par un autre chauffage
    await passer_le_temps(hass, freezer, 20)
    assert appels.count(("off", R_SEJOUR_1)) == 4 and appels.count(("off", R_BUREAU)) in (15, 16)
    assert not hass.data[CLE_RADIATEURS_EN_SORTIE]
    n = len(appels)
    await passer_le_temps(hass, freezer, 20)
    assert len(appels) == n
    await hass.config_entries.async_unload(entree.entry_id)


@pytest.mark.parametrize("suite", ["recharger", "desactiver", "supprimer", "observation"])
async def test_arret_sans_reponse_puis_integration_arretee(hass, services_simules, suite):
    """Le relais n'a pas encore répondu quand l'intégration est rechargée ou arrêtée : l'arrêt part encore une fois, vers lui seul."""
    entree, appels = await installer_pilote(hass, services_simules)

    async def sourd(call):
        appels.append(("off", call.data["entity_id"]))
        if call.data["entity_id"] != R_BUREAU:
            hass.states.async_set(call.data["entity_id"], "off")
    hass.services.async_register("switch", "turn_off", sourd)
    await regler(hass, entree, NOM_PILOTAGE_REEL, "off")
    hass.states.async_set(R_SEJOUR_1, "on")                                                 # rallumé par un autre chauffage
    await hass.async_block_till_done()
    appels.clear()
    if suite == "recharger":
        assert await hass.config_entries.async_reload(entree.entry_id)
        await hass.async_block_till_done()
    elif suite == "observation":
        await changer(hass, entree, mode="observation")
    else:
        await arreter(hass, entree, suite)
    assert appels == [("off", R_BUREAU)]
    if suite in ("recharger", "observation"):
        await hass.config_entries.async_unload(entree.entry_id)


@pytest.mark.parametrize("mode", ["actif", "observation"])
async def test_mise_a_jour_avec_un_radiateur_tenu_en_eco(hass, services_simules, freezer, mode):
    """Jusqu'à la 0.5.3, la tête tenait Éco après la sortie du pilotage réel. Après la mise à jour : éteinte une fois, puis libre."""
    async def dernier_etat(tete):
        return State(TETE_SEJOUR_1, "heat", {"temperature": 17}) if tete.entity_id == TETE_SEJOUR_1 else None
    entree = tr.entree_electrique(mode)
    entree.add_to_hass(hass)
    tr.monter_relais(hass, "on")
    appels = tr.services_relais(hass)
    with patch.object(RadiateurElectrique, "async_get_last_state", dernier_etat):
        assert await hass.config_entries.async_setup(entree.entry_id)
        appels_apres = tr.services_relais(hass)
        await hass.async_block_till_done()
    await passer_le_temps(hass, freezer, 2)
    vus = [a for a in appels + appels_apres if a[1] in TOUS]
    if mode == "observation":
        assert vus == [] and notification(hass) is None
    else:
        assert set(vus) == {("off", R_SEJOUR_1)} and notification(hass)
        n = len(appels + appels_apres)
        hass.states.async_set(R_SEJOUR_1, "on")
        await passer_le_temps(hass, freezer, 10)
        assert len(appels + appels_apres) == n
    await hass.config_entries.async_unload(entree.entry_id)


async def test_memoire_perdue_les_radiateurs_sont_eteints(hass, hass_storage, services_simules, freezer):
    poser_temoin(hass_storage, True)
    entree = tr.entree_electrique("actif")
    entree.add_to_hass(hass)
    tr.monter_relais(hass, "on")
    avant = tr.services_relais(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    apres = tr.services_relais(hass)
    await hass.async_block_till_done()
    await passer_le_temps(hass, freezer, 2)
    assert {a[1] for a in avant + apres if a[0] == "off"} == set(TOUS) and notification(hass)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_ordre_de_chauffe_en_attente_quand_on_quitte(hass, services_simules):
    """Un « allumer » attendait son tour dans la file radio quand « Pilotage réel » s'éteint : le relais ne reste pas allumé."""
    entree, appels = await tr.installer(hass, services_simules)
    tr.piloter(entree)

    async def allumer(call):
        entree.runtime_data.bus._reglages.ecrire(NOM_PILOTAGE_REEL, "off", None)            # éteint pendant l'attente
        appels.append(("on", call.data["entity_id"]))
        hass.states.async_set(call.data["entity_id"], "on")
    hass.services.async_register("switch", "turn_on", allumer)
    await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 30}, blocking=True)
    assert appels == [("on", R_SEJOUR_1), ("off", R_SEJOUR_1)]
    await hass.config_entries.async_unload(entree.entry_id)


async def test_essai_en_simulation_rend_le_relais_allume_par_un_autre_chauffage(hass, services_simules):
    """L'essai demandé par la personne est permis en simulation, puis la tête refuse de nouveau les ordres."""
    from custom_components.chauffage_predictif import essai_tetes, flux_essai_tetes

    class Instantane(flux_essai_tetes.AccesHA):
        async def dormir(self, _secondes):
            await hass.async_block_till_done()
    entree, appels = await tr.installer(hass, services_simules)
    hass.states.async_set(R_SEJOUR_1, "on")
    await hass.async_block_till_done()
    tete = {"entite": TETE_SEJOUR_1, "nom": "Radiateur", "role": "vanne", "ouverture": 30.0, "fermeture": 5.0}
    essai = essai_tetes.Essai(Instantane(hass), [tete], True, electrique=True)
    await flux_essai_tetes._lancer_radiateurs(hass, essai)
    assert essai.resultats[TETE_SEJOUR_1]["etat"] == "reussi", essai.resultats
    assert appels == [("off", R_SEJOUR_1), ("on", R_SEJOUR_1), ("off", R_SEJOUR_1), ("on", R_SEJOUR_1)]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("climate", "set_temperature", {"entity_id": TETE_SEJOUR_1, "temperature": 5}, blocking=True)
    assert hass.states.get(R_SEJOUR_1).state == "on"
    assert moteur_ha.relais_commandes(entree)
    await hass.config_entries.async_unload(entree.entry_id)
