"""Aération et saison affichée dans Home Assistant : conseils en protection seulement, icône et pages qui suivent, messages."""
import datetime as dt

import pytest
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.core import SupportsResponse
from homeassistant.util import dt as dt_util

from custom_components.chauffage_predictif import aeration_ha, saison, tableau
from custom_components.chauffage_predictif.const import DOMAIN

from .conftest import creer_entree

METEO = "weather.exemple_ete"
SAISON = "select.%s_saison" % DOMAIN
CAPTEUR = "sensor.%s_aeration" % DOMAIN


def ete(m):
    """Chaud le jour ; frais de 22 h à 9 h."""
    return 32.0 if 9 <= dt_util.as_local(m).hour < 22 else 18.0


@pytest.fixture
async def maison(hass, services_simules, freezer):
    await hass.config.async_set_time_zone("Europe/Paris")
    freezer.move_to(dt.datetime(2043, 7, 15, 10, 0, tzinfo=dt.timezone.utc))
    m = type("M", (), {"courbe": staticmethod(ete), "recus": []})()

    async def previsions(appel):
        debut = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        return {e: {"forecast": [{"datetime": (debut + dt.timedelta(hours=i)).isoformat(), "condition": "sunny",
                                  "temperature": m.courbe(debut + dt.timedelta(hours=i))} for i in range(48)]}
                for e in ([appel.data["entity_id"]] if isinstance(appel.data["entity_id"], str) else appel.data["entity_id"])}
    hass.services.async_register("weather", "get_forecasts", previsions, supports_response=SupportsResponse.ONLY)
    hass.states.async_set(METEO, "sunny", {"supported_features": 2, "temperature": 32.0, "temperature_unit": "°C"})

    async def noter(appel):
        m.recus.append(dict(appel.data))
    entree = creer_entree()
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=dict(
        entree.options, mode="actif", notifications={"services": ["notify.mobile_app_test"]},
        meteo=dict(entree.options.get("meteo") or {}, previsions=METEO), exterieur={}))
    m.sondes = [s.data["sonde"] for s in entree.subentries.values() if s.subentry_type == "piece"]
    for s in m.sondes:
        hass.states.async_set(s, "26.0", {"unit_of_measurement": "°C", "device_class": "temperature"})
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    hass.services.async_register("notify", "mobile_app_test", noter)
    m.entree, m.pilote = entree, entree.runtime_data.aeration

    async def passer(moment=None):
        if moment is not None:
            freezer.move_to(moment)
        for s in m.sondes:
            hass.states.async_set(s, "26.0", {"unit_of_measurement": "°C", "device_class": "temperature"}, force_update=True)
        await m.pilote.async_passage()
        await hass.async_block_till_done()
    m.passer = passer
    return m


def aerer(m):
    """Messages d'aération reçus sur le téléphone."""
    return [r for r in m.recus if (r.get("data") or {}).get("tag") == aeration_ha.ETIQUETTE]


async def choisir(hass, valeur):
    await hass.services.async_call("select", "select_option", {"entity_id": SAISON, "option": valeur}, blocking=True)
    await hass.async_block_till_done()


async def pages(hass):
    conf = await hass.data["lovelace"].dashboards[tableau.URL_PANNEAU].async_load(False)
    return [v["title"] for v in conf["views"] if not v.get("subview")]


async def test_nom_icone_et_pages_suivent_la_saison(hass, maison):
    evenements = []
    hass.bus.async_listen("lovelace_updated", lambda e: evenements.append(e.data))
    moteur = maison.entree.runtime_data
    await choisir(hass, "chauffage")
    panneau = hass.data[DATA_PANELS][tableau.URL_PANNEAU]
    assert (panneau.sidebar_title, panneau.sidebar_icon) == ("Redoux", saison.ICONES["chauffage"])
    assert {"Pièces", "Programme"} <= set(await pages(hass))
    await choisir(hass, "protection")
    assert hass.data[DATA_PANELS][tableau.URL_PANNEAU].sidebar_icon == saison.ICONES["protection"]
    assert not {"Pièces", "Programme"} & set(await pages(hass)) and evenements[-1] == {"url_path": tableau.URL_PANNEAU}
    assert maison.entree.runtime_data is moteur and maison.entree.options["affichage"] == {"saison": "protection"}      # aucun rechargement
    # Le choix et l'icône tiennent après un rechargement.
    assert await hass.config_entries.async_reload(maison.entree.entry_id)
    await hass.async_block_till_done()
    assert hass.data[DATA_PANELS][tableau.URL_PANNEAU].sidebar_icon == saison.ICONES["protection"] and "Programme" not in await pages(hass)


async def test_protection_automatique_en_ete(hass, maison):
    await maison.passer()
    etat = hass.states.get(CAPTEUR)
    assert maison.pilote.saison == "protection" and hass.states.get(SAISON).state == "auto" and hass.states.get(SAISON).attributes["en_cours"] == "protection"
    assert etat.state == "prevue" and etat.attributes["debut"].startswith("2") and etat.attributes["pieces"][0]["aerer"].startswith("de ")
    conf = await hass.data["lovelace"].dashboards[tableau.URL_PANNEAU].async_load(False)
    from homeassistant.helpers.template import Template
    textes = "\n".join(Template(c["content"], hass).async_render(parse_result=False) for c in conf["views"][0]["cards"] if c["type"] == "markdown")
    assert "## De 2" in textes and "| Dehors (météo) | 32,0 |" in textes and "None" not in textes and "unknown" not in textes


async def test_canicule_dans_quelques_jours(hass, maison, freezer):
    """Prévisions sur 7 jours : la chaleur lointaine est vue ; interrupteur éteint, seules les 48 heures comptent."""
    async def previsions(appel):
        debut = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        if appel.data["type"] == "daily":
            liste = [{"datetime": (debut + dt.timedelta(days=j)).isoformat(), "condition": "sunny", "temperature": 21.0 if j < 4 else 36.0,
                      "templow": 12.0 if j < 4 else 24.0} for j in range(9)]
        else:
            liste = [{"datetime": (dt_util.utcnow() + dt.timedelta(hours=i)).isoformat(), "condition": "cloudy", "temperature": 16.0} for i in range(48)]
        return {METEO: {"forecast": liste}}
    hass.services.async_register("weather", "get_forecasts", previsions, supports_response=SupportsResponse.ONLY)
    hass.states.async_set(METEO, "cloudy", {"supported_features": 3, "temperature": 16.0, "temperature_unit": "°C"})
    maison.pilote.memoire["previsions"] = maison.pilote._essai = None
    interrupteur = "switch.%s_aeration_anticiper" % DOMAIN
    assert hass.states.get(interrupteur).state == "on"
    vues = []
    calculer = aeration_ha.aeration_pur.calculer

    def espion(*a):
        vues.append(calculer(*a))
        return vues[-1]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(aeration_ha.aeration_pur, "calculer", espion)
        maison.sondes[:], sondes = [], list(maison.sondes)
        for s in sondes:
            hass.states.async_set(s, "20.0", {"unit_of_measurement": "°C", "device_class": "temperature"}, force_update=True)
        await maison.passer()
        loin = vues[-1]["maison"]["anticipe"] or vues[-1]["maison"]["attente"]
        assert loin and loin["h"] > 48
        await hass.services.async_call("switch", "turn_off", {"entity_id": interrupteur}, blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert maison.entree.options["aeration"] == {"anticiper": False} and maison.pilote.active
        assert vues[-1]["maison"]["anticipe"] is None and vues[-1]["maison"]["attente"] is None


async def test_prevision_puis_effacement(hass, maison, freezer):
    await maison.passer()
    maison.recus.clear()
    moment = dt.datetime(2043, 7, 15, 15, 0, tzinfo=dt.timezone.utc)          # 17 h à Paris
    while moment < dt.datetime(2043, 7, 16, 9, 0, tzinfo=dt.timezone.utc):
        await maison.passer(moment)
        moment += dt.timedelta(minutes=5)
    messages = [r["message"] for r in aerer(maison)]
    assert "ouvrez les fenêtres à" in messages[0] and messages[-1] == "clear_notification" and any("refermez" in m for m in messages[1:-1])
    assert len([m for m in messages if m.startswith("Cette nuit")]) == 1


async def test_aucun_conseil_en_chauffage_ni_eteint(hass, maison):
    await choisir(hass, "chauffage")
    await maison.passer(dt.datetime(2043, 7, 15, 19, 5, tzinfo=dt.timezone.utc))
    assert aerer(maison) == []
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.%s_aeration" % DOMAIN}, blocking=True)
    await choisir(hass, "protection")
    await maison.passer(dt.datetime(2043, 7, 15, 19, 10, tzinfo=dt.timezone.utc))
    assert aerer(maison) == []
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.%s_aeration" % DOMAIN}, blocking=True)
    await hass.async_block_till_done()
    await maison.passer(dt.datetime(2043, 7, 15, 19, 15, tzinfo=dt.timezone.utc))
    assert len(aerer(maison)) == 1


async def test_meteo_en_panne(hass, maison):
    async def panne(_appel):
        raise RuntimeError("panne simulée")
    hass.services.async_register("weather", "get_forecasts", panne, supports_response=SupportsResponse.ONLY)
    maison.pilote.memoire["previsions"] = maison.pilote.memoire["aerer"]["creneau"] = None
    maison.pilote._essai = None
    await maison.passer()
    assert hass.states.get(CAPTEUR).state == "rien" and "Aucune prévision" in hass.states.get(CAPTEUR).attributes["explication"]
