"""Lectures dans Home Assistant : prévisions horaires, températures et nébulosité (toujours rendues en °C et en %)."""
import asyncio
import datetime as dt

from homeassistant.components.weather import DOMAIN as METEO, WeatherEntityFeature
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfSpeed, UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import SpeedConverter, TemperatureConverter

from . import protection_coeur as coeur

DELAI_LECTURE_S = 30
LOIN_H = (36, 7 * 24)                    # prévisions gardées pour voir venir la chaleur au-delà de l'horizon
FRAICHE_H, CHAUDE_H = 6, 16              # heures supposées du minimum et du maximum d'une journée
AMPLITUDE_C = 10.0                       # entre les deux, quand la météo ne donne que le maximum
UNITES = (UnitOfTemperature.CELSIUS, UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN)


def en_celsius(valeur, unite):
    v = coeur.nombre(valeur)
    if v is None or unite not in UNITES or unite == UnitOfTemperature.CELSIUS:
        return v
    return TemperatureConverter.convert(v, unite, UnitOfTemperature.CELSIUS)


def temperature(hass, entite):
    """(°C, instant du dernier signe de vie) d'un thermomètre, ou None."""
    etat = hass.states.get(entite) if entite else None
    if etat is None:
        return None
    v = en_celsius(etat.state, etat.attributes.get(ATTR_UNIT_OF_MEASUREMENT))
    return None if v is None else (v, etat.last_reported.timestamp())


def nebulosite(hass, entite):
    etat = hass.states.get(entite) if entite else None
    v = coeur.nombre(etat.state) if etat is not None else None
    return None if v is None else max(0.0, min(100.0, v))


def meteo_actuelle(hass, entite):
    """(°C, temps) annoncés par la météo pour le moment présent."""
    etat = hass.states.get(entite) if entite else None
    if etat is None:
        return None, None
    return en_celsius(etat.attributes.get("temperature"), etat.attributes.get("temperature_unit")), etat.state


async def relire_meteo(hass, entite):
    """Demande à la météo de se mettre à jour, sans attendre plus de DELAI_LECTURE_S."""
    async with asyncio.timeout(DELAI_LECTURE_S):
        await hass.services.async_call("homeassistant", "update_entity", {"entity_id": [entite]}, blocking=True)


def en_km_h(valeur, unite):
    v = coeur.nombre(valeur)
    if v is None or unite not in list(UnitOfSpeed) or unite == UnitOfSpeed.KILOMETERS_PER_HOUR:
        return v
    return SpeedConverter.convert(v, unite, UnitOfSpeed.KILOMETERS_PER_HOUR)


def previsions_horaires_possibles(hass, entite):
    etat = hass.states.get(entite)
    return etat is not None and bool(int(etat.attributes.get("supported_features") or 0) & WeatherEntityFeature.FORECAST_HOURLY)


async def lire_previsions(hass, entite):
    """[[instant, °C, nuages % ou None, temps annoncé, vent km/h, rafales km/h]] des prévisions horaires, triées. Lève une
    exception si la lecture échoue."""
    async with asyncio.timeout(DELAI_LECTURE_S):
        reponse = await hass.services.async_call(METEO, "get_forecasts", {"entity_id": entite, "type": "hourly"},
                                                 blocking=True, return_response=True)
    etat = hass.states.get(entite)
    unite = etat.attributes.get("temperature_unit") if etat is not None else None
    unite_vent = etat.attributes.get("wind_speed_unit") if etat is not None else None
    points = []
    for p in ((reponse or {}).get(entite) or {}).get("forecast") or []:
        moment = dt_util.parse_datetime(str(p.get("datetime")))
        t = en_celsius(p.get("temperature"), unite)
        if moment is None or t is None:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=dt_util.get_default_time_zone())
        points.append([moment.timestamp(), t, coeur.nuages_point(p), p.get("condition"),
                       en_km_h(p.get("wind_speed"), unite_vent), en_km_h(p.get("wind_gust_speed"), unite_vent)])
    points.sort(key=lambda p: p[0])
    return points


def points_du_jour(p, unite, tz):
    """[[instant, °C, nuages]] du matin et de l'après-midi d'une prévision journalière, ou []."""
    moment, haut, bas = dt_util.parse_datetime(str(p.get("datetime"))), en_celsius(p.get("temperature"), unite), en_celsius(p.get("templow"), unite)
    if moment is None or haut is None:
        return []
    # Minuit universel désigne un jour ; tout autre instant se lit à l'heure de la maison.
    minuit = moment.tzinfo is None or (moment.utcoffset() == dt.timedelta(0) and moment.hour == moment.minute == 0)
    jour = moment.date() if minuit else moment.astimezone(tz).date()
    return [[dt.datetime(jour.year, jour.month, jour.day, heure, tzinfo=tz).timestamp(), t, coeur.nuages_point(p)]
            for heure, t in ((FRAICHE_H, haut - AMPLITUDE_C if bas is None else bas), (CHAUDE_H, haut))]


async def lire_loin(hass, entite, points, maintenant):
    """[[instant, °C, nuages]] des jours suivants, jusqu'à une semaine : prévisions horaires tant qu'il y en a, puis journalières.
    Sans prévisions journalières, les horaires seules ; ne lève jamais d'exception."""
    suite, etat = [p[:3] for p in points], hass.states.get(entite)
    fin, tz = suite[-1][0] if suite else maintenant, dt_util.get_default_time_zone()
    if etat is not None and int(etat.attributes.get("supported_features") or 0) & WeatherEntityFeature.FORECAST_DAILY:
        try:
            async with asyncio.timeout(DELAI_LECTURE_S):
                reponse = await hass.services.async_call(METEO, "get_forecasts", {"entity_id": entite, "type": "daily"},
                                                         blocking=True, return_response=True)
            for p in ((reponse or {}).get(entite) or {}).get("forecast") or []:
                suite += [x for x in points_du_jour(p, etat.attributes.get("temperature_unit"), tz) if x[0] > fin + 3600]
        except Exception:  # noqa: BLE001  (les prévisions horaires suffisent à tout le reste)
            pass
    suite.sort(key=lambda p: p[0])
    return [p for p in suite if LOIN_H[0] * 3600 < p[0] - maintenant <= (LOIN_H[1] + 12) * 3600]


def suffisantes(points, maintenant):
    """Assez de prévisions pour le cœur : six points au moins, jusqu'à PREVISIONS_MIN_H d'ici au moins."""
    futurs = [p for p in points if p[0] > maintenant - 3600]
    return len(futurs) >= 6 and futurs[-1][0] - maintenant >= coeur.PREVISIONS_MIN_H * 3600
