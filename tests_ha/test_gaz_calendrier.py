"""Capteurs de gaz (semaine, mois, année) et calendrier « Consommation de gaz » (option gaz seulement)."""
import datetime as dt

from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.chauffage_predictif import descriptions

from .conftest import creer_entree

RELEVES = {"2043-01-01": {"kwh": 12.34, "t_ext": 3.0, "type": "mesure"}, "2043-01-02": {"kwh": 20.0, "t_ext": 2.0, "type": "mesure"},
           "2043-01-05": {"kwh": 8.0, "t_ext": 4.0, "type": "mesure"}}
CALENDRIER = "calendar.chauffage_predictif_gaz_consommation"


async def installer_gaz(hass, avec_gaz=True, prix=0.1):
    entree = creer_entree()
    options = dict(entree.options)
    sections = dict(options.get("options") or {})
    if avec_gaz:
        sections["gaz"] = {"gazpar": "sensor.test_gaz", "prix_kwh": prix}
    else:
        sections.pop("gaz", None)
    options["options"] = sections
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=options)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    return entree


async def publier_releves(hass, freezer, entree, releves):
    moteur = entree.runtime_data
    moteur.bus.ecrire(descriptions.interne("gaz_memoire"), "ok", attributs={"grdf": releves})
    freezer.tick(dt.timedelta(seconds=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_capteurs_et_calendrier_gaz(hass, services_simules, freezer, monkeypatch):
    monkeypatch.setattr(descriptions, "_aujourdhui", lambda: dt.date(2043, 1, 7))
    entree = await installer_gaz(hass)
    await publier_releves(hass, freezer, entree, RELEVES)
    etat = hass.states.get("sensor.chauffage_predictif_gaz_mois_kwh")
    assert etat is not None and float(etat.state) == 40.3 and etat.attributes["unit_of_measurement"] == "kWh"
    assert etat.attributes["jours_connus"] == 3 and etat.attributes["dernier_jour_connu"] == "2043-01-05"
    assert len(etat.attributes["mois_par_mois"]) == 12
    assert float(hass.states.get("sensor.chauffage_predictif_gaz_mois_euros").state) == 4.03
    assert hass.states.get("sensor.chauffage_predictif_gaz_mois_euros").attributes["unit_of_measurement"] == "€"
    assert float(hass.states.get("sensor.chauffage_predictif_gaz_semaine_kwh").state) == 8.0      # lundi 2043-01-05 à dimanche
    assert float(hass.states.get("sensor.chauffage_predictif_gaz_annee_kwh").state) == 40.3
    assert float(hass.states.get("sensor.chauffage_predictif_gaz_annee_euros").state) == 4.03
    # Calendrier : un événement « journée entière » par jour relevé, en lecture seule.
    entite = hass.data["calendar"].get_entity(CALENDRIER)
    assert entite is not None and not entite.supported_features
    debut = dt.datetime(2043, 1, 1, tzinfo=dt.timezone.utc)
    evenements = await entite.async_get_events(hass, debut, debut + dt.timedelta(days=31))
    assert [e.summary for e in evenements] == ["12,3 kWh · 1,23 €", "20,0 kWh · 2,00 €", "8,0 kWh · 0,80 €"]
    assert evenements[0].start == dt.date(2043, 1, 1) and evenements[0].end == dt.date(2043, 1, 2)
    assert evenements[0].description.startswith("Gaz consommé du ") and evenements[0].description.endswith(" à 6 h au lendemain à 6 h. Prix hors abonnement.")
    un_jour = await entite.async_get_events(hass, dt.datetime(2043, 1, 2, tzinfo=dt.timezone.utc), dt.datetime(2043, 1, 3, tzinfo=dt.timezone.utc))
    assert [e.summary for e in un_jour] == ["20,0 kWh · 2,00 €"]
    assert await hass.config_entries.async_unload(entree.entry_id)


async def test_sans_prix_pas_d_euros(hass, services_simules, freezer, monkeypatch):
    monkeypatch.setattr(descriptions, "_aujourdhui", lambda: dt.date(2043, 1, 7))
    entree = await installer_gaz(hass, prix=0)
    await publier_releves(hass, freezer, entree, RELEVES)
    assert float(hass.states.get("sensor.chauffage_predictif_gaz_mois_kwh").state) == 40.3
    assert hass.states.get("sensor.chauffage_predictif_gaz_mois_euros").state == "unknown"
    entite = hass.data["calendar"].get_entity(CALENDRIER)
    evenements = await entite.async_get_events(hass, dt.datetime(2043, 1, 1, tzinfo=dt.timezone.utc), dt.datetime(2043, 2, 1, tzinfo=dt.timezone.utc))
    assert evenements[0].summary == "12,3 kWh"
    assert await hass.config_entries.async_unload(entree.entry_id)


async def test_sans_option_gaz_ni_capteurs_ni_calendrier(hass, services_simules):
    entree = await installer_gaz(hass, avec_gaz=False)
    registre = er.async_get(hass)
    assert registre.async_get(CALENDRIER) is None and hass.states.get("sensor.chauffage_predictif_gaz_mois_kwh") is None
    assert not [e for e in er.async_entries_for_config_entry(registre, entree.entry_id) if e.domain == "calendar"]
    assert await hass.config_entries.async_unload(entree.entry_id)


async def test_option_gaz_retiree_supprime_le_calendrier(hass, services_simules):
    entree = await installer_gaz(hass)
    registre = er.async_get(hass)
    assert registre.async_get(CALENDRIER) is not None
    options = dict(entree.options)
    sections = dict(options["options"])
    sections.pop("gaz")
    options["options"] = sections
    hass.config_entries.async_update_entry(entree, options=options)
    await hass.async_block_till_done()
    assert registre.async_get(CALENDRIER) is None
    assert registre.async_get("sensor.chauffage_predictif_gaz_mois_kwh") is None
    assert await hass.config_entries.async_unload(entree.entry_id)
