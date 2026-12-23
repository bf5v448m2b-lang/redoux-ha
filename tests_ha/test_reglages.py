"""Réglages depuis le tableau de bord, dans HA : zone d'une pièce, noms de zone, prix, renommage des événements."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.components.calendar import CalendarEntityFeature

from custom_components.chauffage_predictif import reglages
from custom_components.chauffage_predictif.const import DOMAIN
from custom_components.chauffage_predictif.flux_calendrier import entite_calendrier

from .test_calendrier_modele import FluxEssai, stockage_en_memoire  # noqa: F401  (fixture du calendrier local en mémoire)
from .test_integration import creer_entree, installer


def id_entite(hass, entree, plateforme, unique):
    return er.async_get(hass).async_get_entity_id(plateforme, DOMAIN, "%s_%s" % (entree.entry_id, unique))


async def installer_avec_calendrier(hass, nom_fiche="radiateurs_3_pieces", gaz=False):
    """Calendrier local réel (« calendar.chauffage ») + entrée installée qui le lit."""
    await FluxEssai(hass).async_step_calendrier_creation({"nom": "Chauffage"})
    entree = creer_entree(nom_fiche)
    options = dict(entree.options)
    options["calendrier"] = dict(options.get("calendrier") or {}, entite="calendar.chauffage")
    if gaz:
        sections = dict(options.get("options") or {})
        sections["gaz"] = {"gazpar": "sensor.test_gaz", "prix_kwh": 0.1}
        options["options"] = sections
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=options)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    return entree


async def ecrire_evenements(hass):
    entite = entite_calendrier(hass, "calendar.chauffage")
    jour = dt_util.now().date() + dt.timedelta(days=1)
    fuseau = dt_util.get_default_time_zone()

    def horaire(h, h2):
        return {"dtstart": dt.datetime.combine(jour, dt.time(h), tzinfo=fuseau),
                "dtend": dt.datetime.combine(jour, dt.time(h2), tzinfo=fuseau)}
    await entite.async_create_event(summary="Z1 - Confort", rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR,SA,SU", **horaire(6, 8))
    await entite.async_create_event(summary="z1 – Éco", rrule="FREQ=DAILY", **horaire(8, 17))
    await entite.async_create_event(summary="Z1 - Hors-gel", **horaire(20, 21))
    await entite.async_create_event(summary="Dentiste", **horaire(10, 11))
    await entite.async_create_event(summary="Z1 - Anniversaire", **horaire(12, 13))
    await entite.async_create_event(summary="Z2 - Confort", rrule="FREQ=DAILY", **horaire(18, 19))
    return entite


async def titres(hass, entite):
    debut = dt_util.now()
    evts = await entite.async_get_events(hass, debut, debut + dt.timedelta(days=10))
    return evts


async def test_renommage_serie_et_autres_intacts(hass, stockage_en_memoire):
    entree = await installer_avec_calendrier(hass)
    entite = await ecrire_evenements(hass)
    sous = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    entite_code = id_entite(hass, entree, "text", "zone_code_" + sous.subentry_id.lower())
    assert entite_code and hass.states.get(entite_code).state == "Z1"
    await hass.services.async_call("text", "set_value", {"entity_id": entite_code, "value": "vie"}, blocking=True)
    await hass.async_block_till_done()
    assert entree.runtime_data is not None
    assert [s.data["code"] for s in entree.subentries.values() if s.subentry_type == "zone"] == ["VIE"]
    # renommage en attente : binaire allumé, bouton disponible, message avec le nombre (3 événements : séries et simple)
    binaire = id_entite(hass, entree, "binary_sensor", "renommage_en_attente")
    assert hass.states.get(binaire).state == "on"
    assert "Z1" in hass.states.get(binaire).attributes["message"] and "VIE" in hass.states.get(binaire).attributes["message"]
    assert "3 événements" in hass.states.get(binaire).attributes["message"]
    bouton = id_entite(hass, entree, "button", "renommer_evenements")
    assert hass.states.get(bouton).state != "unavailable"
    avant = sorted(e.summary for e in await titres(hass, entite))
    # Le nom court de départ était Z1 : ce sont les événements « Z1 - … » qui doivent changer (pas « Z2 - … »).
    await hass.services.async_call("button", "press", {"entity_id": bouton}, blocking=True)
    await hass.async_block_till_done()
    evts = await titres(hass, entite)
    resumes = set(e.summary for e in evts)
    assert "VIE - Confort" in resumes and "VIE - Éco" in resumes and "VIE - Hors-gel" in resumes
    assert "Dentiste" in resumes and "Z1 - Anniversaire" in resumes and "Z2 - Confort" in resumes     # le reste est intact
    assert not [e for e in evts if e.summary.upper().startswith("Z1 - ") and "ANNIVERSAIRE" not in e.summary.upper()]
    # La série reste une série entière : toujours une occurrence par jour, début et fin inchangés.
    confort = [e for e in evts if e.summary == "VIE - Confort"]
    assert len(confort) >= 9 and all(e.start.hour == 6 and e.end.hour == 8 for e in confort)
    assert confort[0].rrule and len(avant) == len(evts)
    # plus rien en attente
    assert hass.states.get(id_entite(hass, entree, "binary_sensor", "renommage_en_attente")).state == "off"
    assert hass.states.get(id_entite(hass, entree, "button", "renommer_evenements")).state == "unavailable"


async def test_renommage_calendrier_lecture_seule(hass, stockage_en_memoire):
    entree = await installer_avec_calendrier(hass)
    entite = await ecrire_evenements(hass)
    await reglages.signaler_renommage(hass, entree, "Z1", "VIE")
    entite._attr_supported_features = CalendarEntityFeature.CREATE_EVENT      # sans UPDATE_EVENT
    with pytest.raises(ServiceValidationError, match="ne permet pas de modifier"):
        await reglages.renommer_evenements(hass, entree)
    assert "Z1 - Confort" in set(e.summary for e in await titres(hass, entite))
    assert (await reglages.suivi_de(hass)).liste(entree.entry_id)         # toujours en attente


async def test_nom_court_invalide_refuse(hass):
    entree, _moteur = await installer(hass)
    sous = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    entite_code = id_entite(hass, entree, "text", "zone_code_" + sous.subentry_id.lower())
    for valeur, message in [("Z 1", "ne convient pas"), ("É", "ne convient pas")]:
        with pytest.raises(ServiceValidationError, match=message):
            await hass.services.async_call("text", "set_value", {"entity_id": entite_code, "value": valeur}, blocking=True)
    assert sous.data["code"] == "Z1"
    # Deuxième zone « Z2 » : renommer Z1 en Z2 est refusé.
    from homeassistant.config_entries import ConfigSubentry
    hass.config_entries.async_add_subentry(entree, ConfigSubentry(data={"nom": "Autre", "code": "Z2", "pieces": []},
                                                                  subentry_type="zone", title="Autre", unique_id="Z2"))
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError, match="déjà pris"):
        await reglages.changer_nom_court(hass, entree, sous.subentry_id, "Z2")
    await hass.config_entries.async_unload(entree.entry_id)


async def test_deplacer_piece_un_seul_rechargement_memoire_intacte(hass, hass_storage, services_simules):
    entree = creer_entree()
    from homeassistant.config_entries import ConfigSubentry
    entree.add_to_hass(hass)
    hass.config_entries.async_add_subentry(entree, ConfigSubentry(data={"nom": "Nuit", "code": "Z2", "pieces": []},
                                                                  subentry_type="zone", title="Nuit", unique_id="Z2"))
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    z1 = [s for s in entree.subentries.values() if s.unique_id == "Z1"][0]
    assert "chambre" in z1.data["pieces"]
    selection = id_entite(hass, entree, "select", "chambre_zone")
    assert hass.states.get(selection).state == z1.data["nom"]
    assert set(hass.states.get(selection).attributes["options"]) == {z1.data["nom"], "Nuit"}
    donnees_piece = dict([s for s in entree.subentries.values() if s.unique_id == "chambre"][0].data)
    rechargements = []
    original = hass.config_entries.async_schedule_reload

    def espion(entry_id):
        rechargements.append(entry_id)
        return original(entry_id)
    with patch.object(hass.config_entries, "async_schedule_reload", espion):
        await hass.services.async_call("select", "select_option", {"entity_id": selection, "option": "Nuit"}, blocking=True)
        await hass.async_block_till_done()
    assert len(rechargements) == 1                       # deux zones modifiées, un seul rechargement
    zones = {s.unique_id: list(s.data["pieces"]) for s in entree.subentries.values() if s.subentry_type == "zone"}
    assert zones["Z2"] == ["chambre"] and "chambre" not in zones["Z1"]
    assert dict([s for s in entree.subentries.values() if s.unique_id == "chambre"][0].data) == donnees_piece   # pièce intacte
    assert hass.states.get(id_entite(hass, entree, "select", "chambre_zone")).state == "Nuit"
    await hass.config_entries.async_unload(entree.entry_id)


async def test_prix_modifie(hass, services_simules):
    entree = creer_entree()
    options = dict(entree.options)
    sections = dict(options.get("options") or {})
    sections["gaz"] = {"gazpar": "sensor.test_gaz", "prix_kwh": 0.1}
    options["options"] = sections
    entree.add_to_hass(hass)
    hass.config_entries.async_update_entry(entree, options=options)
    assert await hass.config_entries.async_setup(entree.entry_id)
    await hass.async_block_till_done()
    prix = id_entite(hass, entree, "number", "prix_kwh")
    assert float(hass.states.get(prix).state) == 0.1
    await hass.services.async_call("number", "set_value", {"entity_id": prix, "value": 0.123}, blocking=True)
    await hass.async_block_till_done()
    assert entree.options["options"]["gaz"]["prix_kwh"] == 0.123 and entree.options["options"]["gaz"]["gazpar"] == "sensor.test_gaz"
    assert float(hass.states.get(prix).state) == 0.123
    await hass.config_entries.async_unload(entree.entry_id)


async def test_prix_absent_sans_gaz_et_option_piles(hass, services_simules):
    entree, _moteur = await installer(hass)
    assert id_entite(hass, entree, "number", "prix_kwh") is None
    interrupteur = id_entite(hass, entree, "switch", "suivi_piles")
    assert hass.states.get(interrupteur).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": interrupteur}, blocking=True)
    await hass.async_block_till_done()
    assert entree.options["options"]["piles"] is True
    await hass.config_entries.async_unload(entree.entry_id)


async def test_changement_repere_ne_ferme_pas_le_tableau(hass, stockage_en_memoire):
    """Changer le repère calendrier recharge l'entrée, mais le tableau de bord n'est jamais retiré."""
    from custom_components.chauffage_predictif import tableau
    entree = await installer_avec_calendrier(hass)
    panneau = hass.data["lovelace"].dashboards[tableau.URL_PANNEAU]
    sous = [s for s in entree.subentries.values() if s.subentry_type == "zone"][0]
    entite_code = id_entite(hass, entree, "text", "zone_code_" + sous.subentry_id.lower())
    with patch.object(tableau, "async_retirer", wraps=tableau.async_retirer) as espion:
        await hass.services.async_call("text", "set_value", {"entity_id": entite_code, "value": "vie"}, blocking=True)
        await hass.async_block_till_done()
        assert hass.data["lovelace"].dashboards[tableau.URL_PANNEAU] is panneau
        espion.assert_not_called()
    config = await panneau.async_load(False)
    assert "Mode de chaque zone" in str(config)


async def test_deux_zones_un_titre_mode_seul_reste_ignore(hass, stockage_en_memoire):
    """Plusieurs zones : « Absent » seul n'est pas réécrit (le moteur l'ignore, comme avant)."""
    from custom_components.chauffage_predictif import programme
    entree = await installer_avec_calendrier(hass)
    from homeassistant.config_entries import ConfigSubentry
    hass.config_entries.async_add_subentry(entree, ConfigSubentry(data={"nom": "Nuit", "code": "Z2", "pieces": []},
                                                                  subentry_type="zone", title="Nuit", unique_id="Z2"))
    await hass.async_block_till_done()
    assert len(programme._zones(entree)) == 2
    entite = entite_calendrier(hass, "calendar.chauffage")
    jour = dt_util.now().date() + dt.timedelta(days=1)
    fuseau = dt_util.get_default_time_zone()
    await entite.async_create_event(summary="Absent", dtstart=dt.datetime.combine(jour, dt.time(9), tzinfo=fuseau),
                                    dtend=dt.datetime.combine(jour, dt.time(10), tzinfo=fuseau))
    donnees = {"entity_id": "calendar.chauffage", "start_date_time": dt_util.now().isoformat(),
               "end_date_time": (dt_util.now() + dt.timedelta(days=3)).isoformat()}
    r = await hass.async_add_executor_job(entree.runtime_data.appeler_service, "calendar", "get_events", donnees, True)
    assert [e["summary"] for e in r["calendar.chauffage"]["events"]] == ["Absent"]
