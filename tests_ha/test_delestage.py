"""Délestage des radiateurs électriques dans Home Assistant : relais réellement ouverts et refermés, compteur muet, alertes du moteur,
écran et fonction. Aucun essai sur une vraie installation."""
import datetime as dt

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.chauffage_predictif import delestage_ha, fonctions_ha
from custom_components.chauffage_predictif.const import DOMAIN

from . import test_radiateurs_electriques as tr
from .test_radiateurs_electriques import R_CHAMBRE, R_SEJOUR_1, TETE_CHAMBRE, TETE_SEJOUR_1

COMPTEUR = "sensor.puissance_maison"
CAPTEUR = "sensor.%s_delestage" % DOMAIN


def compteur(hass, watts, unite="W"):
    hass.states.async_set(COMPTEUR, str(watts), {"device_class": "power", "unit_of_measurement": unite}, force_update=True)


async def installer(hass, services_simules, section):
    entree = tr.entree_electrique("actif")
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=dict(entree.options, delestage=section))
    tr.monter_relais(hass)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    await entree.runtime_data.async_attendre_repos()
    tr.piloter(entree)
    return entree, tr.services_relais(hass)


async def chauffer(hass, tete, consigne=30):
    await hass.services.async_call("climate", "set_temperature", {"entity_id": tete, "temperature": consigne}, blocking=True)


async def test_coupe_puis_rend(hass, services_simules, freezer):
    compteur(hass, 1.0, "kW")
    entree, appels = await installer(hass, services_simules, {"active": True, "compteur": COMPTEUR, "limite_w": 5000, "puissance_w": 1500})
    hass.states.async_set("sensor.test_chambre_temperature", "20.5", {"device_class": "temperature"})
    await chauffer(hass, TETE_SEJOUR_1)
    await chauffer(hass, TETE_CHAMBRE)
    assert appels == [("on", R_SEJOUR_1), ("on", R_CHAMBRE)]                          # il y a la place
    freezer.tick(dt.timedelta(seconds=30))
    compteur(hass, 6000)                                                             # le four s'allume
    await hass.async_block_till_done()
    assert len([a for a in appels if a[0] == "off"]) == 1 and hass.states.get(CAPTEUR).state == "1"
    assert "6000 W pour 5000 W permis" in hass.states.get(CAPTEUR).attributes["raison"]
    eteint = appels[-1][1]
    tete = TETE_CHAMBRE if eteint == R_CHAMBRE else TETE_SEJOUR_1
    assert hass.states.get(tete).attributes["hvac_action"] == "idle" and hass.states.get(tete).attributes["temperature"] == 30     # l'ordre du moteur est gardé
    # Ses alertes « ne suit pas » n'ont pas d'objet ; les autres partent.
    moteur = entree.runtime_data
    nom = hass.states.get(tete).attributes["friendly_name"]
    alerte = {"title": "Chauffage - tête thermostatique", "message": "Tête %s : ne suit pas." % nom}
    assert moteur.delestage.adapter_appel("notify", alerte) is None
    assert moteur.delestage.adapter_appel("notify", dict(alerte, message="Tête Radiateur du bureau : ne suit pas.")) is not None
    for _ in range(12):
        freezer.tick(dt.timedelta(seconds=30))
        compteur(hass, 2500)
        await hass.async_block_till_done()
    assert appels[-1] == ("on", eteint) and hass.states.get(CAPTEUR).state == "0"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_pas_la_place_puis_compteur_muet(hass, services_simules, freezer):
    compteur(hass, 4500)
    entree, appels = await installer(hass, services_simules, {"active": True, "compteur": COMPTEUR, "limite_w": 5000, "puissance_w": 1500})
    await chauffer(hass, TETE_SEJOUR_1)
    assert appels == [] and hass.states.get(tr.R_SEJOUR_1).state == "off"
    for _ in range(45):                                                              # le compteur ne dit plus rien
        freezer.tick(dt.timedelta(seconds=30))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
    assert appels == [("on", R_SEJOUR_1)] and entree.runtime_data.delestage.resultat["aveugle"]
    from homeassistant.helpers import issue_registry as ir
    assert ir.async_get(hass).async_get_issue(DOMAIN, delestage_ha.ID_COMPTEUR) is not None
    compteur(hass, 1000)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, delestage_ha.ID_COMPTEUR) is None
    await hass.config_entries.async_unload(entree.entry_id)


async def test_relais_ouvert_a_la_main_laisse_ouvert(hass, services_simules, freezer):
    compteur(hass, 1000)
    entree, appels = await installer(hass, services_simules, {"active": True, "compteur": COMPTEUR, "limite_w": 8000, "puissance_w": 1500})
    await chauffer(hass, TETE_SEJOUR_1)
    hass.states.async_set(R_SEJOUR_1, "off")                                         # à la main, ou après une coupure de courant
    n = len(appels)
    for _ in range(6):
        freezer.tick(dt.timedelta(seconds=30))
        compteur(hass, 1000)
        await hass.async_block_till_done()
    assert len(appels) == n and hass.states.get(R_SEJOUR_1).state == "off"
    hass.states.async_set("sensor.mw", "1500000", {"unit_of_measurement": "mW"})
    assert delestage_ha.watts(hass.states.get("sensor.mw")) == 1500
    await hass.config_entries.async_unload(entree.entry_id)


async def test_ecran_et_fonction(hass, services_simules):
    compteur(hass, 1000)
    entree, _appels = await installer(hass, services_simules, {})
    assert entree.runtime_data.delestage is None and hass.states.get(CAPTEUR) is None
    lue = {f["cle"]: f for f in (await fonctions_ha.async_lire(hass))["fonctions"]}["delestage"]
    assert lue["etat_prerequis"][0].startswith("✗") and not lue["active"]
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "delestage"})
    hass.states.async_set("sensor.muet", "unknown", {"device_class": "power", "unit_of_measurement": "W"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"active": True, "compteur": "sensor.muet", "limite_w": 8000, "puissance_w": 1500})
    assert r["errors"] == {"compteur": "delestage_compteur"}
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"active": True, "compteur": COMPTEUR, "limite_w": 8000, "puissance_w": 1500})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entree.runtime_data.delestage is not None and hass.states.get(CAPTEUR).state == "0"
    await hass.config_entries.async_unload(entree.entry_id)
