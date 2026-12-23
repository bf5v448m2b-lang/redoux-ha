"""Calendrier des exceptions dans HA : création d'un calendrier local VIDE, reprise après réinstallation, calendrier
existant seulement lu. Rien n'est jamais écrit dans ces calendriers par l'intégration."""
import datetime as dt

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigFlow
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.chauffage_predictif import programme
from custom_components.chauffage_predictif.const import DOMAIN
from custom_components.chauffage_predictif.flux_calendrier import FluxCalendrierMixin, entite_calendrier
from custom_components.chauffage_predictif.flux_outils import FormulaireMixin


@pytest.fixture(autouse=True)
def stockage_en_memoire():
    """Le calendrier local écrit son fichier dans `.storage` (absent du dossier d'essai) : on l'écrit en mémoire."""
    contenus = {}
    from homeassistant.components.local_calendar.store import LocalCalendarStore

    def _store(self, contenu):
        contenus[str(self._path)] = contenu

    def _load(self):
        return contenus.get(str(self._path), "")
    with patch.object(LocalCalendarStore, "_store", _store), patch.object(LocalCalendarStore, "_load", _load):
        yield contenus


class FluxEssai(FluxCalendrierMixin, FormulaireMixin, ConfigFlow):
    """Flux minimal : `_apres_calendrier` note son appel."""

    def __init__(self, hass):
        self.hass = hass
        self.handler = DOMAIN
        self.flow_id = "essai"
        self.context = {}
        self.termine = False

    async def _apres_calendrier(self):
        self.termine = True
        return self.async_abort(reason="fini")


async def evenements_semaine(hass, entity_id):
    debut = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return await entite_calendrier(hass, entity_id).async_get_events(hass, debut, debut + dt.timedelta(days=7))


async def test_choix_deux_options_creer_par_defaut(hass):
    flux = FluxEssai(hass)
    r = await flux.async_step_calendrier_choix()
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "calendrier_choix"
    champ = next(k for k in r["data_schema"].schema if str(k) == "mode")
    options = r["data_schema"].schema[champ].config["options"]
    assert [o["value"] for o in options] == ["creer", "existant"]                 # plus de « ne rien écrire »
    assert "recommandé" in options[0]["label"] and "seulement lu" in options[1]["label"]
    r = await flux.async_step_calendrier_choix({"mode": "creer"})
    assert r["step_id"] == "calendrier_creation"
    r = await flux.async_step_calendrier_choix({"mode": "existant"})
    assert r["step_id"] == "calendrier_existant"


async def test_creation_calendrier_vide_puis_suite_directe(hass):
    flux = FluxEssai(hass)
    r = await flux.async_step_calendrier_creation({"nom": "Chauffage"})
    assert flux.termine and r["reason"] == "fini"                                 # aucun écran de modèle ni de confirmation
    assert flux._calendrier_entite == "calendar.chauffage" and flux._cal_etat == {"cree": True}
    assert await evenements_semaine(hass, "calendar.chauffage") == []             # calendrier VIDE


async def test_creation_n_ecrit_aucun_evenement(hass, monkeypatch):
    """Même si le calendrier accepte des événements, la création n'en écrit aucun."""
    appels = []
    original = programme.async_creer_calendrier_local

    async def creer_espion(hass_, nom):
        entity_id = await original(hass_, nom)

        async def espion(**kw):
            appels.append(kw)
        monkeypatch.setattr(entite_calendrier(hass_, entity_id), "async_create_event", espion)
        return entity_id
    monkeypatch.setattr(programme, "async_creer_calendrier_local", creer_espion)
    flux = FluxEssai(hass)
    await flux.async_step_calendrier_creation({"nom": "Chauffage"})
    assert flux.termine and appels == []


async def test_reinstallation_reprend_le_calendrier_sans_erreur(hass):
    """Un calendrier local « Chauffage » existe déjà : il est repris (jamais écrit), sans message d'erreur."""
    premier = FluxEssai(hass)
    await premier.async_step_calendrier_creation({"nom": "Chauffage"})
    n = len(hass.config_entries.async_entries("local_calendar"))
    flux = FluxEssai(hass)
    r = await flux.async_step_calendrier_creation({"nom": "Chauffage"})
    assert flux.termine and r["type"] == FlowResultType.ABORT
    assert flux._calendrier_entite == "calendar.chauffage"
    assert len(hass.config_entries.async_entries("local_calendar")) == n          # pas de 2e calendrier


async def test_nom_vide_nom_reserve_et_creation_impossible(hass):
    flux = FluxEssai(hass)
    r = await flux.async_step_calendrier_creation({"nom": "  "})
    assert r["errors"] == {"base": "nom_vide"}
    r = await flux.async_step_calendrier_creation({"nom": programme.NOM_CALENDRIER_PROGRAMME})
    assert r["errors"] == {"base": "nom_reserve"} and not flux.termine
    with patch.object(programme, "async_creer_calendrier_local", return_value=None):
        r = await flux.async_step_calendrier_creation({"nom": "Autre"})
    assert r["errors"] == {"base": "creation_impossible"} and not flux.termine


async def test_calendrier_existant_seulement_lu(hass, monkeypatch):
    await FluxEssai(hass).async_step_calendrier_creation({"nom": "Chauffage"})
    entite = entite_calendrier(hass, "calendar.chauffage")
    appels = []

    async def espion(**kw):
        appels.append(kw)
    monkeypatch.setattr(entite, "async_create_event", espion)
    flux = FluxEssai(hass)
    r = await flux.async_step_calendrier_existant({"calendrier": "calendar.chauffage"})
    assert flux.termine and flux._calendrier_entite == "calendar.chauffage" and appels == []   # suite directe
    r = await flux.async_step_calendrier_existant({"calendrier": "calendar.inexistant"})
    assert r["errors"] == {"base": "calendrier_introuvable"}


@pytest.mark.parametrize("type_chauffage", ["radiateurs", "electrique"])
async def test_assistant_complet_creation_vide(hass, services_simules, type_chauffage):
    """Assistant complet (eau et électrique) : choix « Créer » -> calendrier vide créé, aucun événement, entrée créée."""
    from .test_coherence_electrique import parcourir_assistant
    ecrans, r = await parcourir_assistant(hass, type_chauffage, calendrier="creer")
    assert r["type"] is FlowResultType.CREATE_ENTRY and "titres" not in r["description_placeholders"]
    entree = hass.config_entries.async_entries(DOMAIN)[0]
    entite = entree.options["calendrier"]["entite"]
    assert entite == "calendar.chauffage"
    assert await evenements_semaine(hass, entite) == []
    assert "calendrier_creation" in ecrans
    assert not [e for e in ecrans if e in ("calendrier_modele", "calendrier_semaine", "calendrier_confirmation",
                                           "calendrier_manuel", "calendrier_a_lire")]
    assert entree.options["calendrier"].get("programme") is None             # le calendrier du programme vient plus tard


async def test_assistant_reinstallation_reprend_le_calendrier(hass, services_simules):
    """Un calendrier « Chauffage » est déjà là (réinstallation) : le choix « Créer » le reprend, sans erreur."""
    from .test_coherence_electrique import parcourir_assistant
    await FluxEssai(hass).async_step_calendrier_creation({"nom": "Chauffage"})
    n = len(hass.config_entries.async_entries("local_calendar"))
    ecrans, r = await parcourir_assistant(hass, "radiateurs", calendrier="creer")
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert hass.config_entries.async_entries(DOMAIN)[0].options["calendrier"]["entite"] == "calendar.chauffage"
    assert len(hass.config_entries.async_entries("local_calendar")) == n
