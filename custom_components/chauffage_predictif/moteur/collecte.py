# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, log, pyscript, time_trigger
import chauffage_fiche
from datetime import datetime, timezone, timedelta


# V3 -- collecte et apprentissage uniquement. Aucune commande de chauffage.

# Fiche de la maison (maison.yaml) : pièces, têtes, météo, calendrier, relais.
FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))
EMPREINTE_FICHE = chauffage_fiche.empreinte(FICHE)

# Une entrée par tête (clé « <pièce>_<n> ») : {sonde de la pièce, tête}.
ZONES = chauffage_fiche.zones_collecte(FICHE)

WEATHER = FICHE["meteo"]["previsions"]
UV_SENSOR = FICHE["meteo"]["uv"]                  # None : indice UV non collecté
CLOUD_SENSOR = FICHE["meteo"]["nuages"]           # None : couverture nuageuse du moment non collectée
# Météo-France ne fournit pas la nébulosité heure par heure :
# la prévision solaire reprendrait sinon la couverture du moment pour toute la journée.
# On la prend chez met.no (valeur chiffrée). Sans met.no, l'heure reste sans
# nébulosité : rien n'est déduit ni supposé.
WEATHER_NEBULOSITE = FICHE["meteo"]["nebulosite"]      # None : pas de nébulosité horaire complémentaire
CALENDAR = FICHE["calendrier"]["entite"]
BOILER = FICHE["chaudiere"]["relais"]
SUN = "sun.sun"
LEARNING_ENABLE = "input_boolean.chauffage_learning_enable"
PERTURBATION = "input_boolean.chauffage_apprentissage_perturbe"
LEARNING_GUARD = "pyscript.chauffage_learning_guard"
# Sonde d'air extérieure (Météo-France en secours) ; None si la fiche n'en déclare pas.
OUTDOOR_SENSOR = FICHE["exterieur"]["sonde"]
OUTDOOR_SENSOR_RELIABLE = True
OUTDOOR_SENSOR_MAX_AGE_MINUTES = 120
REGULATEUR = "pyscript.chauffage_regulateur"

# Zone de collecte (une par tête) -> zone thermique du régulateur (la pièce).
THERMAL_ZONE = chauffage_fiche.zone_thermique(FICHE)

SNAPSHOT = "pyscript.chauffage_learning_snapshot"
WEATHER_FORECAST = "pyscript.chauffage_weather_forecast"
# Les coefficients thermiques sont appris par apprentissage.py (régression).
# Ce module ne fait plus que collecter le contexte toutes les 5 min.

FORECAST_HORIZONS = [1, 2, 3, 6, 12, 24]
MIN_INTERVAL_SECONDS = 120
MAX_INTERVAL_SECONDS = 1200
MAX_ABS_RATE_C_PER_H = 3.0
STABLE_RATE_C_PER_H = 0.04
ON_STATES = ["on", "true", "yes", "1"]

state.persist(SNAPSHOT, default_value="unknown", default_attributes={})
state.persist(WEATHER_FORECAST, default_value="unknown", default_attributes={})


def safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_state(entity_id):
    if entity_id is None:
        return None
    try:
        return state.get(entity_id)
    except Exception:
        return None


def safe_attributes(entity_id):
    if entity_id is None:
        return {}
    try:
        value = state.getattr(entity_id)
        if isinstance(value, dict):
            return value
        return {}
    except Exception:
        return {}


def outdoor_sensor_value(now_time):
    # Comme le régulateur : la sonde n'est retenue que si elle a transmis récemment.
    if not OUTDOOR_SENSOR_RELIABLE or OUTDOOR_SENSOR is None:
        return None
    try:
        value = state.get(OUTDOOR_SENSOR)
        updated = getattr(value, "last_updated", None)
    except Exception:
        return None
    temperature = safe_float(value)
    if temperature is None or updated is None:
        return None
    try:
        if (now_time - updated).total_seconds() / 60.0 > OUTDOOR_SENSOR_MAX_AGE_MINUTES:
            return None
    except Exception:
        return None
    return temperature


def normalise(value):
    if value is None:
        return ""
    return str(value).strip().lower()


def parse_time(value):
    if value is None:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)
        return result
    except Exception:
        return None


def elapsed_seconds(value, now_time):
    then = parse_time(value)
    if then is None:
        return None
    try:
        return (now_time - then).total_seconds()
    except Exception:
        return None


def learning_perturbation_status(now_time):
    if safe_state(PERTURBATION) == "on":
        return {"active": True, "reason": "perturbation_manuelle"}
    guard = safe_attributes(LEARNING_GUARD)
    cooldown_until = parse_time(guard.get("cooldown_until"))
    if cooldown_until is not None and now_time < cooldown_until:
        return {"active": True, "reason": "stabilisation_1h"}
    return {"active": False, "reason": "aucune"}


def boiler_is_on(value):
    return normalise(value) in ON_STATES


def regulator_zone(zone_name):
    zones = safe_attributes(REGULATEUR).get("zones")
    if not isinstance(zones, dict):
        return {}
    zone = zones.get(THERMAL_ZONE.get(zone_name))
    if not isinstance(zone, dict):
        return {}
    return zone


def zone_requests_heat(zone_name):
    # Les têtes sont montées sur la nourrice : leur action et leur demande PI
    # reflètent la température du collecteur, pas celle de la pièce.
    # La demande réelle est la vanne commandée par le régulateur, en pilotage réel uniquement.
    if safe_attributes(REGULATEUR).get("mode") != "REEL":
        return False
    return bool(regulator_zone(zone_name).get("vanne_ouverte", False))


def zone_window_open(zone_name):
    return regulator_zone(zone_name).get("fenetre") in ["suspecte", "ouverte"]


def read_zone(config):
    thermostat_attributes = safe_attributes(config["thermostat"])
    thermostat_state = safe_state(config["thermostat"])
    return {
        "temperature_piece": safe_float(safe_state(config["sonde"])),
        "thermostat_etat": thermostat_state,
        "temperature_tete": safe_float(thermostat_attributes.get("current_temperature")),
        "consigne": safe_float(thermostat_attributes.get("temperature")),
        "hvac_action": thermostat_attributes.get("hvac_action"),
        "system_mode": str(thermostat_attributes.get("system_mode")),
        "thermostat_disponible": thermostat_state not in [None, "unknown", "unavailable"],
    }


def hour_key(value):
    moment = parse_time(value)
    if moment is None:
        return None
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")


def metno_cloud_coverage():
    """Nébulosité horaire de met.no : {heure UTC: %}. Vide si met.no est injoignable ou absent de la fiche."""
    if WEATHER_NEBULOSITE is None:
        return {}
    try:
        response = service.call("weather", "get_forecasts", entity_id=WEATHER_NEBULOSITE, type="hourly", blocking=True, return_response=True)
    except Exception as error:
        log.warning("METEO | nébulosité met.no indisponible : %s", error)
        return {}
    if not isinstance(response, dict):
        return {}
    data = response.get(WEATHER_NEBULOSITE)
    if not isinstance(data, dict) or not isinstance(data.get("forecast"), list):
        return {}
    result = {}
    for item in data["forecast"]:
        if not isinstance(item, dict):
            continue
        key = hour_key(item.get("datetime"))
        value = safe_float(item.get("cloud_coverage"))
        if key is not None and value is not None:
            result[key] = value
    return result


def merge_cloud_coverage(forecast, clouds):
    """Complète cloud_coverage de chaque heure : Météo-France s'il la donne, sinon met.no."""
    counts = {"meteo_france": 0, "met_no": 0, "aucune": 0}
    for item in forecast:
        if not isinstance(item, dict):
            continue
        if safe_float(item.get("cloud_coverage")) is not None:
            item["cloud_source"] = "meteo_france"
        elif hour_key(item.get("datetime")) in clouds:
            item["cloud_coverage"] = clouds[hour_key(item.get("datetime"))]
            item["cloud_source"] = "met_no"
        else:
            item["cloud_source"] = "aucune"
        counts[item["cloud_source"]] = counts[item["cloud_source"]] + 1
    return counts


def update_weather_forecast():
    if WEATHER is None:
        return False
    try:
        response = service.call("weather", "get_forecasts", entity_id=WEATHER, type="hourly", blocking=True, return_response=True)
    except Exception as error:
        log.error("METEO | get_forecasts impossible : %s", error)
        return False
    if not isinstance(response, dict):
        return False
    weather_data = response.get(WEATHER)
    if not isinstance(weather_data, dict):
        return False
    forecast = weather_data.get("forecast")
    if not isinstance(forecast, list):
        return False
    counts = merge_cloud_coverage(forecast, metno_cloud_coverage())
    now_time = datetime.now(timezone.utc)
    state.set(WEATHER_FORECAST, now_time.isoformat(), new_attributes={"updated_at": now_time.isoformat(), "forecast_count": len(forecast),
                                                                      "nebulosite_sources": counts, "forecast": forecast})
    log.info("METEO | %s prévisions horaires enregistrées | nébulosité %s", len(forecast), counts)
    return True


def forecast_for_horizon(forecast, horizon):
    if not isinstance(forecast, list):
        return None
    target = datetime.now(timezone.utc) + timedelta(hours=horizon)
    best = None
    best_difference = None
    for item in forecast:
        if not isinstance(item, dict):
            continue
        item_time = parse_time(item.get("datetime"))
        if item_time is None:
            continue
        difference = abs((item_time - target).total_seconds())
        if best_difference is None or difference < best_difference:
            best = item
            best_difference = difference
    return best


def add_forecast(snapshot, forecast, horizon):
    item = forecast_for_horizon(forecast, horizon)
    prefix = "meteo_prevision_" + str(horizon) + "h"
    snapshot[prefix + "_disponible"] = item is not None
    if item is None:
        return
    snapshot[prefix + "_datetime"] = item.get("datetime")
    snapshot[prefix + "_temperature"] = safe_float(item.get("temperature"))
    snapshot[prefix + "_temperature_apparente"] = safe_float(item.get("apparent_temperature"))
    snapshot[prefix + "_humidite"] = safe_float(item.get("humidity"))
    snapshot[prefix + "_point_rosee"] = safe_float(item.get("dew_point"))
    snapshot[prefix + "_nuages"] = safe_float(item.get("cloud_coverage"))
    snapshot[prefix + "_precipitation"] = safe_float(item.get("precipitation"))
    snapshot[prefix + "_probabilite_pluie"] = safe_float(item.get("precipitation_probability"))
    snapshot[prefix + "_pression"] = safe_float(item.get("pressure"))
    snapshot[prefix + "_uv"] = safe_float(item.get("uv_index"))
    snapshot[prefix + "_vent_vitesse"] = safe_float(item.get("wind_speed"))
    snapshot[prefix + "_vent_rafales"] = safe_float(item.get("wind_gust_speed"))
    snapshot[prefix + "_vent_direction"] = safe_float(item.get("wind_bearing"))
    snapshot[prefix + "_condition"] = item.get("condition")


def interval_quality(previous, now_time):
    seconds = elapsed_seconds(previous.get("timestamp"), now_time)
    if seconds is None:
        return {"seconds": None, "minutes": None, "valid": False, "quality": "premiere_mesure"}
    valid = seconds >= MIN_INTERVAL_SECONDS and seconds <= MAX_INTERVAL_SECONDS
    quality = "ok"
    if seconds < MIN_INTERVAL_SECONDS:
        quality = "intervalle_trop_court"
    if seconds > MAX_INTERVAL_SECONDS:
        quality = "intervalle_trop_long"
    return {"seconds": round(seconds, 1), "minutes": round(seconds / 60.0, 2), "valid": valid, "quality": quality}


def classify_regime(snapshot, demand, rate):
    if rate is None:
        return "donnee_insuffisante"
    if snapshot.get("chaudiere_active") and demand:
        return "chauffage_actif"
    if abs(rate) <= STABLE_RATE_C_PER_H:
        return "stable"
    if rate < 0:
        return "refroidissement_naturel"
    if snapshot.get("soleil_elevation") is not None and snapshot.get("soleil_elevation") > 5 and snapshot.get("uv") is not None and snapshot.get("uv") > 0:
        return "gain_solaire_probable"
    return "rechauffement_passif"


def update_boiler_counters(snapshot, previous, now_time):
    cycles = previous.get("chaudiere_cycles", 0)
    total = safe_float(previous.get("chaudiere_total_minutes"))
    if not isinstance(cycles, int):
        cycles = 0
    if total is None:
        total = 0.0
    if previous.get("chaudiere_etat") == "on" and snapshot["chaudiere_etat"] != "on":
        duration = elapsed_seconds(previous.get("chaudiere_depuis"), now_time)
        if duration is not None and duration > 0:
            total = round(total + duration / 60.0, 1)
            cycles = cycles + 1
    snapshot["chaudiere_cycles"] = cycles
    snapshot["chaudiere_total_minutes"] = total


def collect_learning_data():
    previous = safe_attributes(SNAPSHOT)
    now_time = datetime.now().astimezone()
    snapshot = {}
    zone_data = {}

    for zone_name, config in ZONES.items():
        current = read_zone(config)
        zone_data[zone_name] = current
        for key, value in current.items():
            snapshot[zone_name + "_" + key] = value

    weather_attributes = safe_attributes(WEATHER)
    snapshot["chaudiere_etat"] = safe_state(BOILER)
    snapshot["chaudiere_active"] = boiler_is_on(snapshot["chaudiere_etat"])
    snapshot["meteo_etat"] = safe_state(WEATHER)
    snapshot["temperature_exterieure_meteo"] = safe_float(weather_attributes.get("temperature"))
    snapshot["temperature_exterieure_sonde"] = outdoor_sensor_value(now_time)
    if snapshot["temperature_exterieure_sonde"] is not None:
        snapshot["temperature_exterieure"] = snapshot["temperature_exterieure_sonde"]
        snapshot["source_temperature_exterieure"] = "sonde_exterieure"
    else:
        snapshot["temperature_exterieure"] = snapshot["temperature_exterieure_meteo"]
        snapshot["source_temperature_exterieure"] = "meteo_france"
    snapshot["humidite_exterieure"] = safe_float(weather_attributes.get("humidity"))
    snapshot["pression"] = safe_float(weather_attributes.get("pressure"))
    snapshot["vent_vitesse"] = safe_float(weather_attributes.get("wind_speed"))
    snapshot["vent_direction"] = safe_float(weather_attributes.get("wind_bearing"))
    snapshot["precipitation"] = weather_attributes.get("precipitation")
    snapshot["couverture_nuageuse"] = safe_float(safe_state(CLOUD_SENSOR))
    snapshot["uv"] = safe_float(safe_state(UV_SENSOR))

    sun_attributes = safe_attributes(SUN)
    snapshot["soleil_elevation"] = safe_float(sun_attributes.get("elevation"))
    snapshot["soleil_azimut"] = safe_float(sun_attributes.get("azimuth"))
    snapshot["soleil_au_dessus_horizon"] = safe_state(SUN) == "above_horizon"

    calendar_attributes = safe_attributes(CALENDAR)
    snapshot["empreinte_fiche"] = EMPREINTE_FICHE
    snapshot["calendrier_actif"] = safe_state(CALENDAR) == "on"
    snapshot["calendrier_message"] = calendar_attributes.get("message")
    snapshot["calendrier_debut"] = calendar_attributes.get("start_time")
    snapshot["calendrier_fin"] = calendar_attributes.get("end_time")

    forecast = safe_attributes(WEATHER_FORECAST).get("forecast")
    if not isinstance(forecast, list):
        forecast = []
    for horizon in FORECAST_HORIZONS:
        add_forecast(snapshot, forecast, horizon)

    snapshot["timestamp"] = now_time.isoformat()
    snapshot["heure"] = now_time.hour
    snapshot["minute"] = now_time.minute
    snapshot["jour_semaine"] = now_time.weekday()
    snapshot["apprentissage_active"] = safe_state(LEARNING_ENABLE) == "on"
    perturbation = learning_perturbation_status(now_time)
    snapshot["apprentissage_perturbe"] = perturbation["active"]
    snapshot["raison_perturbation"] = perturbation["reason"]

    quality = interval_quality(previous, now_time)
    snapshot["intervalle_mesure_secondes"] = quality["seconds"]
    snapshot["intervalle_mesure_minutes"] = quality["minutes"]
    snapshot["qualite_intervalle_mesure"] = quality["quality"]
    snapshot["mesure_valide_pour_vitesse"] = quality["valid"]

    previous_boiler = previous.get("chaudiere_etat")
    changed = previous_boiler is not None and snapshot["chaudiere_etat"] != previous_boiler
    snapshot["chaudiere_transition"] = changed
    snapshot["chaudiere_etat_precedent"] = previous_boiler
    if changed or previous.get("chaudiere_depuis") is None:
        snapshot["chaudiere_depuis"] = now_time.isoformat()
    else:
        snapshot["chaudiere_depuis"] = previous.get("chaudiere_depuis")
    boiler_duration = elapsed_seconds(snapshot["chaudiere_depuis"], now_time)
    snapshot["chaudiere_duree_etat_minutes"] = round(boiler_duration / 60.0, 1) if boiler_duration is not None else None

    previous_outside = safe_float(previous.get("temperature_exterieure"))
    outside_rate = None
    if quality["valid"] and previous_outside is not None and snapshot["temperature_exterieure"] is not None:
        outside_rate = (snapshot["temperature_exterieure"] - previous_outside) / (quality["seconds"] / 3600.0)
        outside_rate = round(outside_rate, 3)
    snapshot["temperature_exterieure_c_par_h"] = outside_rate

    available = 0
    for zone_name, current in zone_data.items():
        temperature = current.get("temperature_piece")
        previous_temperature = safe_float(previous.get(zone_name + "_temperature_piece"))
        delta = None
        rate = None
        valid = quality["valid"] and temperature is not None and previous_temperature is not None
        if valid:
            delta = temperature - previous_temperature
            rate = delta / (quality["seconds"] / 3600.0)
            delta = round(delta, 3)
            rate = round(rate, 3)
        demand = zone_requests_heat(zone_name)
        window_open = zone_window_open(zone_name)
        indoor_outdoor = None
        if temperature is not None and snapshot["temperature_exterieure"] is not None:
            indoor_outdoor = round(temperature - snapshot["temperature_exterieure"], 3)
        regime = classify_regime(snapshot, demand, rate)
        rejected = rate is not None and abs(rate) > MAX_ABS_RATE_C_PER_H
        observation_valid = valid and not rejected and not window_open and snapshot["apprentissage_active"] and not snapshot["apprentissage_perturbe"]
        if rejected:
            regime = "donnee_rejetee"
        snapshot[zone_name + "_demande_chauffage"] = demand
        snapshot[zone_name + "_temperature_delta"] = delta
        snapshot[zone_name + "_temperature_c_par_h"] = rate
        snapshot[zone_name + "_ecart_interieur_exterieur"] = indoor_outdoor
        snapshot[zone_name + "_contexte_thermique"] = regime
        snapshot[zone_name + "_fenetre_probablement_ouverte"] = window_open
        if window_open:
            snapshot[zone_name + "_qualite_mesure"] = "fenetre_ouverte"
        elif snapshot["apprentissage_perturbe"]:
            snapshot[zone_name + "_qualite_mesure"] = "perturbee"
        elif rejected:
            snapshot[zone_name + "_qualite_mesure"] = "rejetee"
        elif not valid:
            snapshot[zone_name + "_qualite_mesure"] = quality["quality"]
        else:
            snapshot[zone_name + "_qualite_mesure"] = "ok"
        snapshot[zone_name + "_observation_apprentissage_valide"] = observation_valid
        if temperature is not None:
            available += 1

    snapshot["nombre_zones_temperature_disponible"] = available
    snapshot["qualite_collecte"] = "ok" if available > 0 else "aucune_temperature_disponible"
    update_boiler_counters(snapshot, previous, now_time)
    state.set(SNAPSHOT, now_time.isoformat(), new_attributes=snapshot)
    log.info("APPRENTISSAGE V3 | zones=%s | qualité=%s | chaudière=%s | actif=%s", available, quality["quality"], snapshot["chaudiere_etat"], snapshot["apprentissage_active"])


@time_trigger("startup")
def heating_startup():
    if ERREURS_FICHE:
        return
    update_weather_forecast()
    collect_learning_data()


@time_trigger("period(now, 30min)")
def heating_weather_refresh():
    if ERREURS_FICHE:
        return
    update_weather_forecast()


@time_trigger("period(now, 5min)")
def heating_learning_refresh():
    if ERREURS_FICHE:
        return
    collect_learning_data()


@service
def chauffage_apprentissage_test():
    if ERREURS_FICHE:
        return
    collect_learning_data()


@service
def chauffage_meteo_previsions_test():
    if ERREURS_FICHE:
        return
    update_weather_forecast()
