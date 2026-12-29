"""Configuration de pytest pour les tests dans Home Assistant (pytest-homeassistant-custom-component)."""
import copy
import os
import re
import sys
import types

from unittest.mock import patch

import pytest
import yaml

RACINE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, "tests"))

from homeassistant.core import SupportsResponse  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service  # noqa: E402

from custom_components.chauffage_predictif import config_modele, langues  # noqa: E402
from custom_components.chauffage_predictif.const import DOMAIN  # noqa: E402


@pytest.fixture(autouse=True)
def activer_integrations_personnalisees(enable_custom_integrations):
    """Autorise le chargement de custom_components/ pour tous les tests."""
    remplacement = _flux_provisoire()
    if remplacement is None:
        yield
    else:
        with remplacement:
            yield


@pytest.fixture(autouse=True)
def en_francais(request):
    """Home Assistant en français, comme les textes du code ; `test_langues_ha.py` change de langue."""
    if "hass" in request.fixturenames:
        request.getfixturevalue("hass").config.language = "fr"


MOTS_FRANCAIS = re.compile(r"[àâçèêëîïôùûœ]|\b(le|la|les|des|une?|du|est|sont|pas|vous|votre|pour|dans|avec|volets?|pièces?|jour|soir|heures?|"
                           r"chauffe|tête|aucune?|depuis|zone)\b", re.I)


@pytest.fixture(autouse=True)
def tout_se_traduit(monkeypatch, request):
    """Chaque texte affiché pendant un test français passe aussi par l'allemand : aucun morceau ne doit rester en français."""
    temoin = langues.charger("de")
    for nom in ("__call__", "tout", "page"):
        def doubler(original=getattr(langues.Traducteur, nom)):
            def appel(self, donnees, *autres):
                if self is not temoin and not self.actif:
                    original(temoin, copy.deepcopy(donnees), *autres)
                return original(self, donnees, *autres)
            return appel
        monkeypatch.setattr(langues.Traducteur, nom, doubler())
    yield
    # Les noms donnés par la personne (pièces, zones, appareils) restent tels quels ; les codes du moteur aussi.
    restes = [m for m in temoin.manques if MOTS_FRANCAIS.search(m)]
    if restes and os.environ.get("RELEVE_LANGUES"):
        with open(os.environ["RELEVE_LANGUES"], "a", encoding="utf-8") as f:
            f.write("".join(["%s\t%s\n" % (request.node.name, m) for m in restes]))


def fiche(nom="radiateurs_3_pieces"):
    with open(os.path.join(RACINE, "tests", "fiches", nom + ".yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def creer_entree(nom_fiche="radiateurs_3_pieces", mode="observation"):
    """Entrée de configuration fictive construite par la conversion réelle fiche -> entrée + sous-entrées."""
    data, options, sous_entrees = config_modele.fiche_vers_entree(fiche(nom_fiche))
    options = dict(options)
    options["mode"] = mode
    return MockConfigEntry(domain=DOMAIN, title="Redoux", data=data, options=options,
                           subentries_data=sous_entrees, unique_id=DOMAIN)


def _flux_provisoire():
    """Tant que l'assistant (lot 5) n'existe pas, HA exige tout de même un module `config_flow` : on en fournit un vide."""
    if os.path.exists(os.path.join(RACINE, "custom_components", "chauffage_predictif", "config_flow.py")):
        return None
    from homeassistant import config_entries
    from homeassistant.loader import Integration

    class FluxProvisoire(config_entries.ConfigFlow, domain=DOMAIN):
        VERSION = 1

    module = types.ModuleType("custom_components.chauffage_predictif.config_flow")
    module.FluxProvisoire = FluxProvisoire
    original = Integration.async_get_platform

    async def async_get_platform(self, nom):
        if self.domain == DOMAIN and nom == "config_flow":
            return module
        return await original(self, nom)
    return patch.object(Integration, "async_get_platform", async_get_platform)


@pytest.fixture(autouse=True)
def sans_interface_web():
    """Le paquet de l'interface (hass_frontend) n'est pas installé dans l'environnement d'essai : on neutralise son
    installation (le manifeste de l'intégration le déclare en dépendance ; le tableau de bord est testé au lot 7 suivant)."""
    with patch("homeassistant.components.frontend.async_setup", return_value=True):
        yield


@pytest.fixture(autouse=True)
def sans_attente_radio():
    """La file des ordres radio espace les ordres de 0,5 s : les tests n'attendent pas pour de vrai (les tests de la file
    posent leur propre horloge et leur propre attente sur l'objet)."""
    async def pas_d_attente(self, secondes):
        return None
    with patch("custom_components.chauffage_predictif.file_radio_ha.FileRadio.dormir", pas_d_attente):
        yield


@pytest.fixture(autouse=True)
def minuteries_a_l_heure(request):
    """Horloge figée : une minuterie échue à l'instant exact doit se déclencher. Sans cela, la boucle tourne à vide jusqu'à la minute
    suivante et ralentit dix fois le moteur : en 2043, un flottant ne distingue plus une nanoseconde."""
    if {"hass", "freezer"} <= set(request.fixturenames):
        request.getfixturevalue("hass").loop._clock_resolution = 0.001
    yield


@pytest.fixture
def services_simules(hass):
    """Services de commande et de lecture simulés ; renvoie le dictionnaire des appels enregistrés par service."""
    appels = {}
    for domaine, service in [("climate", "set_temperature"), ("climate", "set_hvac_mode"), ("switch", "turn_on"),
                             ("switch", "turn_off"), ("number", "set_value"), ("persistent_notification", "create"),
                             ("persistent_notification", "dismiss"), ("notify", "mobile_app_test")]:
        appels[domaine + "." + service] = async_mock_service(hass, domaine, service)
    appels["calendar.get_events"] = async_mock_service(hass, "calendar", "get_events", response={}, supports_response=SupportsResponse.ONLY)
    appels["weather.get_forecasts"] = async_mock_service(hass, "weather", "get_forecasts", response={}, supports_response=SupportsResponse.ONLY)
    return appels


async def passer_infos(hass, r, type_chauffage="radiateurs", volets_pilotes=False):
    """Passe les pages de l'assistant jusqu'à la suite du réglage (présentation, besoins avec le type de chauffage donné,
    ce qu'il faut, sécurité avec sa case cochée). S'il y a une mémoire à reprendre, s'arrête sur son écran ; sinon passe
    aussi la page des données demandées. Renvoie l'écran suivant."""
    saisies = {"besoins": {"type_chauffage": type_chauffage, "volets_pilotes": volets_pilotes},
               "securite": {"securite_lue": True}}
    for ecran in ("presentation", "besoins", "prerequis", "securite"):
        assert r["step_id"] == ecran, r
        r = await hass.config_entries.flow.async_configure(r["flow_id"], saisies.get(ecran, {}))
    if r["step_id"] == "donnees":
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    return r


async def passer_donnees(hass, r):
    """Passe la page des données demandées (après l'écran de la mémoire trouvée) ; renvoie l'écran suivant."""
    assert r["step_id"] == "donnees", r
    return await hass.config_entries.flow.async_configure(r["flow_id"], {})


def champ_plat(schema, nom):
    """(clé, validateur) du champ `nom` d'un écran, même s'il est dans une section."""
    from homeassistant.data_entry_flow import section
    for cle, valid in schema.schema.items():
        if str(cle) == nom:
            return cle, valid
        if isinstance(valid, section):
            try:
                return champ_plat(valid.schema, nom)
            except KeyError:
                pass
    raise KeyError(nom)
