"""Banc d'essai du collecteur météo (collecte.py) : nébulosité horaire.

Météo-France ne fournit pas la nébulosité heure par heure ; le collecteur la complète
avec met.no, sans rien déduire quand met.no ne la donne pas.
"""
import datetime as real_dt
import copy
import os
import sys

import yaml

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moteur_importable
SRC = os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur", "collecte.py")
with open(os.path.join(RACINE, "tests", "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    FICHE_BRUTE = yaml.safe_load(f)
with open(os.path.join(RACINE, "tests", "fiches", "radiateurs_3_pieces.yaml"), encoding="utf-8") as f:
    FICHE_RADIATEURS = yaml.safe_load(f)


class State:
    def __init__(self):
        self.values, self.attrs = {}, {}

    def persist(self, e, default_value=None, default_attributes=None):
        self.values.setdefault(e, default_value)
        self.attrs.setdefault(e, dict(default_attributes or {}))

    def get(self, e):
        return self.values.get(e)

    def getattr(self, e):
        return self.attrs.get(e, {})

    def set(self, e, v, new_attributes=None):
        self.values[e] = v
        if new_attributes is not None:
            self.attrs[e] = new_attributes


METEO_FRANCE = [
    {"datetime": "2055-01-10T08:00:00+00:00", "condition": "sunny", "temperature": 3.0},
    {"datetime": "2055-01-10T09:00:00+00:00", "condition": "cloudy", "temperature": 4.0},
    {"datetime": "2055-01-10T10:00:00+00:00", "condition": "partlycloudy", "temperature": 5.0},
    {"datetime": "2055-01-10T11:00:00+00:00", "condition": "inconnu", "temperature": 5.0},
]
METNO = [
    {"datetime": "2055-01-10T09:00:00+01:00", "cloud_coverage": 12.5},   # = 08:00 UTC
    {"datetime": "2055-01-10T10:00:00+00:00", "cloud_coverage": 70.0},
]


class Service:
    metno_ok = True

    def call(self, domain, name, entity_id=None, **kw):
        if entity_id == g["WEATHER"]:
            return {entity_id: {"forecast": [dict(x) for x in METEO_FRANCE]}}
        if entity_id == g["WEATHER_NEBULOSITE"]:
            if not self.metno_ok:
                raise Exception("met.no injoignable (DNS)")
            return {entity_id: {"forecast": [dict(x) for x in METNO]}}
        return None

    def __call__(self, f):
        return f


class Log:
    def info(self, *a):
        pass

    warning = error = info


def deco(*a, **k):
    if len(a) == 1 and callable(a[0]) and not k:
        return a[0]
    return lambda f: f


class PyscriptSimule:
    """Variable globale « pyscript » des modules : seule la configuration est utilisée."""

    def __init__(self, brut):
        self.config = {"chauffage": brut}


def charger_module(fiche_brute, service_local=None):
    """Exécute collecte.py avec la fiche donnée ; renvoie (état simulé, service simulé, espace de noms du module)."""
    etat = State()
    serv = service_local or Service()
    espace = {"state": etat, "service": serv, "log": Log(), "time_trigger": deco, "state_trigger": deco,
              "pyscript": PyscriptSimule(fiche_brute)}
    espace = moteur_importable.charger_module("collecte", espace)
    return etat, serv, espace


st, service, g = charger_module(FICHE_BRUTE)

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


check(g["WEATHER"] == "weather.test_previsions" and g["WEATHER_NEBULOSITE"] == "weather.test_nebulosite",
      "entités météo lues dans la fiche")
check(g["update_weather_forecast"]() is True, "prévisions enregistrées")
prevision = st.attrs[g["WEATHER_FORECAST"]]["forecast"]
sources = [x.get("cloud_source") for x in prevision]
nuages = [x.get("cloud_coverage") for x in prevision]
print("   sources :", sources, "| nébulosité :", nuages)
check(nuages[0] == 12.5 and sources[0] == "met_no", "met.no utilisé, fuseaux horaires concordants (09:00+01 = 08:00 UTC)")
check(nuages[1] is None and sources[1] == "aucune", "heure absente chez met.no : rien n'est déduit du temps prévu")
check(nuages[2] == 70.0 and sources[2] == "met_no", "valeur chiffrée de met.no reprise telle quelle")
check(st.attrs[g["WEATHER_FORECAST"]]["nebulosite_sources"] == {"meteo_france": 0, "met_no": 2, "aucune": 2}, "décompte des sources publié")

service.metno_ok = False
check(g["update_weather_forecast"]() is True, "met.no injoignable : les prévisions Météo-France restent enregistrées")
nuages = [x.get("cloud_coverage") for x in st.attrs[g["WEATHER_FORECAST"]]["forecast"]]
check(nuages == [None, None, None, None], "met.no injoignable : aucune nébulosité inventée")

# ============================================================
# BRANCHEMENT SUR LA FICHE : une entrée par tête, options absentes, fiche invalide
# ============================================================
print("\nFICHE : COLLECTE")
check(sorted(g["ZONES"].keys()) == ["chambre_1_1", "chambre_2_1", "cuisine_1", "piece_de_vie_1", "piece_de_vie_2", "salle_de_bain_1"],
      "une entrée de collecte par tête (clé « <pièce>_<n> »)")
check(all(sorted(z.keys()) == ["sonde", "thermostat"] for z in g["ZONES"].values()), "aucun capteur « pi » ni « action » (propres à un modèle de tête)")
check(g["ZONES"]["piece_de_vie_2"] == {"sonde": "sensor.test_piece_de_vie_temperature", "thermostat": "climate.test_tete_piece_de_vie_2"}
      and g["THERMAL_ZONE"]["piece_de_vie_2"] == "piece_de_vie", "deux têtes d'une pièce : même sonde, même zone thermique")
check(g["CALENDAR"] == "calendar.test_chauffage" and g["BOILER"] == "switch.test_chaudiere"
      and g["OUTDOOR_SENSOR"] == "sensor.test_exterieur_temperature" and g["CLOUD_SENSOR"] == "sensor.test_nuages"
      and g["UV_SENSOR"] == "sensor.test_uv", "calendrier, relais, sonde extérieure, nuages et UV lus dans la fiche")


class Releve(str):
    """Valeur d'état avec son heure de mise à jour (la sonde extérieure doit avoir transmis récemment)."""
    last_updated = None


def peupler(etat):
    sonde_ext = Releve("4.0")
    sonde_ext.last_updated = real_dt.datetime.now().astimezone()
    etat.values.update({"sensor.test_piece_de_vie_temperature": "19.5", "climate.test_tete_piece_de_vie_1": "heat",
                        "climate.test_tete_piece_de_vie_2": "heat", "switch.test_chaudiere": "off",
                        "sensor.test_exterieur_temperature": sonde_ext, "sensor.test_nuages": "30", "sensor.test_uv": "1.5",
                        "calendar.test_chauffage": "on"})
    etat.attrs["weather.test_previsions"] = {"temperature": 5.0, "humidity": 80}
    etat.attrs["climate.test_tete_piece_de_vie_1"] = {"current_temperature": 20.0, "temperature": 30.0, "hvac_action": "heating"}


peupler(st)
g["collect_learning_data"]()
instantane = st.attrs[g["SNAPSHOT"]]
check(instantane.get("piece_de_vie_1_temperature_piece") == 19.5 and instantane.get("piece_de_vie_1_hvac_action") == "heating"
      and instantane.get("piece_de_vie_2_temperature_piece") == 19.5, "relevé : une série par tête")
check(not [z for z in g["ZONES"] if (z + "_pi") in instantane or (z + "_action") in instantane], "relevé : aucune clé « pi » ni « action »")
check(instantane.get("temperature_exterieure") == 4.0 and instantane.get("source_temperature_exterieure") == "sonde_exterieure"
      and instantane.get("couverture_nuageuse") == 30.0 and instantane.get("uv") == 1.5, "relevé : sonde extérieure, nuages et UV de la fiche")
check(instantane.get("empreinte_fiche") == g["EMPREINTE_FICHE"] and g["EMPREINTE_FICHE"] > 0, "le relevé publie l'empreinte de la fiche")

# Fiche radiateurs : sans sonde extérieure, sans nuages, sans UV, sans met.no, sans calendrier de nébulosité
st_r, service_r, g_r = charger_module(FICHE_RADIATEURS)
st_r.attrs[g_r["WEATHER"]] = {"temperature": 6.0}
st_r.values["sensor.test_sejour_temperature"] = "20.0"
check(g_r["OUTDOOR_SENSOR"] is None and g_r["CLOUD_SENSOR"] is None and g_r["UV_SENSOR"] is None and g_r["WEATHER_NEBULOSITE"] is None,
      "fiche radiateurs : sonde extérieure, nuages, UV et met.no absents")
g_r["collect_learning_data"]()
instantane_r = st_r.attrs[g_r["SNAPSHOT"]]
check(instantane_r.get("temperature_exterieure") == 6.0 and instantane_r.get("source_temperature_exterieure") == "meteo_france"
      and instantane_r.get("couverture_nuageuse") is None and instantane_r.get("uv") is None, "sans sonde extérieure : Météo-France ; capteurs absents : None")
check(g_r["metno_cloud_coverage"]() == {}, "sans met.no : nébulosité vide, aucun appel au service météo")
check(sorted(g_r["ZONES"].keys()) == ["bureau_1", "chambre_1", "sejour_1", "sejour_2"], "fiche radiateurs : une entrée par tête")

# Fiche invalide : rien n'est collecté
st_i, service_i, g_i = charger_module(None)
g_i["heating_startup"]()
g_i["heating_learning_refresh"]()
g_i["heating_weather_refresh"]()
g_i["chauffage_apprentissage_test"]()
check(bool(g_i["ERREURS_FICHE"]) and g_i["ZONES"] == {} and st_i.attrs[g_i["SNAPSHOT"]] == {}
      and st_i.attrs[g_i["WEATHER_FORECAST"]] == {}, "fiche invalide : aucune collecte, rien d'écrit")

print("\nRESULTAT :", "TOUS OK" if ok else "ÉCHECS")
