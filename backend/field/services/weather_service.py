"""
Weather, Forecast, and Geocoding Service for KrishiSaarthi.
Uses Open-Meteo (free, no API key required) as primary/fallback provider
and OpenStreetMap Nominatim for reverse geocoding.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests
from django.core.cache import cache

logger = logging.getLogger(__name__)

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"

# WMO Weather interpretation codes -> (main, description, owm_icon_base)
WMO_CODE_MAP: Dict[int, Tuple[str, str, str]] = {
    0: ("Clear", "Clear sky", "01"),
    1: ("Clear", "Mainly clear", "01"),
    2: ("Clouds", "Partly cloudy", "02"),
    3: ("Clouds", "Overcast", "04"),
    45: ("Fog", "Fog", "50"),
    48: ("Fog", "Depositing rime fog", "50"),
    51: ("Drizzle", "Light drizzle", "09"),
    53: ("Drizzle", "Moderate drizzle", "09"),
    55: ("Drizzle", "Dense drizzle", "09"),
    56: ("Drizzle", "Light freezing drizzle", "09"),
    57: ("Drizzle", "Dense freezing drizzle", "09"),
    61: ("Rain", "Slight rain", "10"),
    63: ("Rain", "Moderate rain", "10"),
    65: ("Rain", "Heavy rain", "10"),
    66: ("Rain", "Light freezing rain", "13"),
    67: ("Rain", "Heavy freezing rain", "13"),
    71: ("Snow", "Slight snow fall", "13"),
    73: ("Snow", "Moderate snow fall", "13"),
    75: ("Snow", "Heavy snow fall", "13"),
    77: ("Snow", "Snow grains", "13"),
    80: ("Rain", "Slight rain showers", "09"),
    81: ("Rain", "Moderate rain showers", "09"),
    82: ("Rain", "Violent rain showers", "09"),
    85: ("Snow", "Slight snow showers", "13"),
    86: ("Snow", "Heavy snow showers", "13"),
    95: ("Thunderstorm", "Thunderstorm", "11"),
    96: ("Thunderstorm", "Thunderstorm with slight hail", "11"),
    99: ("Thunderstorm", "Thunderstorm with heavy hail", "11"),
}


def wmo_code_to_weather(code: Optional[int], is_day: bool = True) -> Tuple[str, str, str]:
    """Convert WMO weather code into (condition, description, icon_code)."""
    try:
        code_int = int(code) if code is not None else 0
    except (TypeError, ValueError):
        code_int = 0
    main, desc, icon_base = WMO_CODE_MAP.get(code_int, ("Clear", "Clear sky", "01"))
    suffix = "d" if is_day else "n"
    return main, desc, f"{icon_base}{suffix}"


def get_polygon_centroid(polygon: Any) -> Optional[Tuple[float, float]]:
    """
    Compute centroid (lon, lat) from a GeoJSON polygon dict.
    Returns (lon, lat) or None if invalid.
    """
    if not isinstance(polygon, dict):
        return None
    coords = polygon.get("coordinates")
    if not coords or not isinstance(coords, list) or not coords[0]:
        return None
    ring = coords[0]
    points = [
        p for p in ring
        if isinstance(p, (list, tuple)) and len(p) >= 2
        and isinstance(p[0], (int, float)) and isinstance(p[1], (int, float))
    ]
    if not points:
        return None
    # Ignore duplicate closing vertex when computing centroid
    if len(points) > 1 and points[0][0] == points[-1][0] and points[0][1] == points[-1][1]:
        points = points[:-1]
    lon = sum(p[0] for p in points) / len(points)
    lat = sum(p[1] for p in points) / len(points)
    return round(lon, 6), round(lat, 6)


def reverse_geocode(lat: float, lon: float) -> Dict[str, Any]:
    """
    Resolve human-readable location details from (lat, lon) via Nominatim.
    Results are cached for 24 hours.
    """
    cache_key = f"revgeo:{round(lat, 2)}:{round(lon, 2)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    fallback = {
        "location_name": f"{lat:.3f}°N, {lon:.3f}°E",
        "city": None,
        "district": None,
        "state": None,
        "country": None,
    }
    try:
        resp = requests.get(
            NOMINATIM_REVERSE_URL,
            params={"format": "jsonv2", "lat": lat, "lon": lon, "zoom": 12},
            headers={"User-Agent": "KrishiSaarthi/1.0 (agricultural-platform)"},
            timeout=4,
        )
        if not resp.ok:
            return fallback
        data = resp.json()
        addr = data.get("address", {})
        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("suburb")
            or addr.get("county")
        )
        district = addr.get("state_district") or addr.get("county")
        state = addr.get("state")
        country = addr.get("country")
        parts = [p for p in [city, state] if p]
        location_name = ", ".join(parts) if parts else (data.get("display_name") or fallback["location_name"])
        result = {
            "location_name": location_name,
            "city": city,
            "district": district,
            "state": state,
            "country": country,
        }
        cache.set(cache_key, result, 86400)
        return result
    except Exception as exc:
        logger.debug("Reverse geocode failed for (%s, %s): %s", lat, lon, exc)
        return fallback


def fetch_open_meteo_weather(lat: float, lon: float) -> Dict[str, Any]:
    """
    Fetch current weather, 48-hour forecast, 7-day daily forecast, soil moisture,
    and FAO reference evapotranspiration from Open-Meteo (keyless).
    """
    cache_key = f"open_meteo:{round(lat, 3)}:{round(lon, 3)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    params = {
        "latitude": lat,
        "longitude": lon,
        "current": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "apparent_temperature",
            "is_day",
            "precipitation",
            "rain",
            "weather_code",
            "cloud_cover",
            "pressure_msl",
            "wind_speed_10m",
            "wind_direction_10m",
        ]),
        "hourly": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation_probability",
            "precipitation",
            "weather_code",
            "wind_speed_10m",
            "soil_temperature_0cm",
            "soil_moisture_0_to_1cm",
            "et0_fao_evapotranspiration",
        ]),
        "daily": ",".join([
            "weather_code",
            "temperature_2m_max",
            "temperature_2m_min",
            "sunrise",
            "sunset",
            "uv_index_max",
            "precipitation_sum",
            "precipitation_probability_max",
            "wind_speed_10m_max",
            "et0_fao_evapotranspiration_sum",
        ]),
        "timezone": "auto",
        "forecast_days": 7,
    }

    resp = requests.get(OPEN_METEO_FORECAST_URL, params=params, timeout=10)
    if not resp.ok:
        # Retry with minimal core parameters if an extended variable is temporarily unavailable
        minimal_params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,rain,weather_code,wind_speed_10m",
            "hourly": "temperature_2m,relative_humidity_2m,precipitation_probability,precipitation,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max",
            "timezone": "auto",
            "forecast_days": 7,
        }
        resp = requests.get(OPEN_METEO_FORECAST_URL, params=minimal_params, timeout=10)
    resp.raise_for_status()
    raw = resp.json()

    cur = raw.get("current", {})
    hourly = raw.get("hourly", {})
    daily = raw.get("daily", {})
    is_day = bool(cur.get("is_day", 1))
    cur_main, cur_desc, cur_icon = wmo_code_to_weather(cur.get("weather_code"), is_day=is_day)

    wind_kmh = float(cur.get("wind_speed_10m") or 0.0)
    wind_ms = round(wind_kmh / 3.6, 2)
    cur_temp = float(cur.get("temperature_2m") or 0.0)
    cur_feels = float(cur.get("apparent_temperature") or cur_temp)
    cur_hum = int(round(float(cur.get("relative_humidity_2m") or 0)))

    location = reverse_geocode(lat, lon)
    location["lat"] = lat
    location["lon"] = lon
    location["timezone"] = raw.get("timezone")
    location["elevation_m"] = raw.get("elevation")

    # OpenWeather-compatible current payload
    current_owm = {
        "coord": {"lon": lon, "lat": lat},
        "name": location.get("city") or location.get("location_name"),
        "main": {
            "temp": cur_temp,
            "feels_like": cur_feels,
            "humidity": cur_hum,
            "pressure": cur.get("pressure_msl"),
        },
        "weather": [
            {"main": cur_main, "description": cur_desc, "icon": cur_icon}
        ],
        "wind": {
            "speed": wind_ms,
            "speed_kmh": round(wind_kmh, 1),
            "deg": cur.get("wind_direction_10m"),
        },
        "clouds": {"all": cur.get("cloud_cover", 0)},
        "rain": {"1h": cur.get("rain", 0)},
        "precipitation": cur.get("precipitation", 0),
        "dt": int(datetime.now().timestamp()),
    }

    # Build hourly forecast (next 24h) and 3-hourly OpenWeather-compatible forecast list
    hourly_times: List[str] = hourly.get("time", []) or []
    now_iso = cur.get("time") or datetime.now().strftime("%Y-%m-%dT%H:00")
    start_idx = 0
    for idx, ts in enumerate(hourly_times):
        if ts >= now_iso[:13]:
            start_idx = idx
            break

    hourly_forecast: List[Dict[str, Any]] = []
    owm_forecast_list: List[Dict[str, Any]] = []

    for idx in range(start_idx, min(start_idx + 48, len(hourly_times))):
        ts = hourly_times[idx]
        try:
            dt_obj = datetime.fromisoformat(ts)
            dt_epoch = int(dt_obj.timestamp())
        except ValueError:
            dt_epoch = int(datetime.now().timestamp())

        h_code = (hourly.get("weather_code") or [0])[idx] if idx < len(hourly.get("weather_code") or []) else 0
        h_hour = int(ts[11:13]) if len(ts) >= 13 else 12
        h_main, h_desc, h_icon = wmo_code_to_weather(h_code, is_day=(6 <= h_hour <= 18))
        h_temp = hourly.get("temperature_2m", [0])[idx]
        h_hum = hourly.get("relative_humidity_2m", [0])[idx]
        h_pop = hourly.get("precipitation_probability", [0])[idx] or 0
        h_rain = hourly.get("precipitation", [0])[idx] or 0
        h_wind_kmh = float(hourly.get("wind_speed_10m", [0])[idx] or 0)
        h_soil_m = (hourly.get("soil_moisture_0_to_1cm") or [None])[idx] if idx < len(hourly.get("soil_moisture_0_to_1cm") or []) else None
        h_soil_t = (hourly.get("soil_temperature_0cm") or [None])[idx] if idx < len(hourly.get("soil_temperature_0cm") or []) else None
        h_et0 = (hourly.get("et0_fao_evapotranspiration") or [None])[idx] if idx < len(hourly.get("et0_fao_evapotranspiration") or []) else None

        if len(hourly_forecast) < 24:
            hourly_forecast.append({
                "time": ts,
                "dt": dt_epoch,
                "temp": h_temp,
                "humidity": h_hum,
                "rain_chance": h_pop,
                "rain_mm": h_rain,
                "wind_speed_kmh": round(h_wind_kmh, 1),
                "soil_moisture": h_soil_m,
                "soil_temp": h_soil_t,
                "et0_mm": h_et0,
                "condition": h_main,
                "description": h_desc,
                "icon": h_icon,
            })

        # 3-hour steps for OpenWeather-compatible forecast array
        if (idx - start_idx) % 3 == 0:
            owm_forecast_list.append({
                "dt": dt_epoch,
                "dt_txt": ts.replace("T", " "),
                "main": {"temp": h_temp, "humidity": h_hum},
                "weather": [{"main": h_main, "description": h_desc, "icon": h_icon}],
                "wind": {"speed": round(h_wind_kmh / 3.6, 2)},
                "pop": round(float(h_pop) / 100.0, 2),
                "rain": {"3h": round(float(h_rain) * 3, 2)},
            })

    # Compute daily mean humidity from hourly series
    humidity_by_date: Dict[str, List[float]] = {}
    hourly_hums = hourly.get("relative_humidity_2m") or []
    for idx, ts in enumerate(hourly_times):
        if idx < len(hourly_hums) and hourly_hums[idx] is not None:
            d_key = ts[:10]
            humidity_by_date.setdefault(d_key, []).append(float(hourly_hums[idx]))

    # Build 7-day daily forecast
    daily_times: List[str] = daily.get("time", []) or []
    daily_forecast: List[Dict[str, Any]] = []
    for i, d_str in enumerate(daily_times):
        d_code = (daily.get("weather_code") or [0])[i] if i < len(daily.get("weather_code") or []) else 0
        d_main, d_desc, d_icon = wmo_code_to_weather(d_code, is_day=True)
        try:
            day_name = datetime.fromisoformat(d_str).strftime("%A")
        except ValueError:
            day_name = d_str
        day_hums = humidity_by_date.get(d_str, [])
        mean_hum = int(round(sum(day_hums) / len(day_hums))) if day_hums else cur_hum
        daily_forecast.append({
            "date": d_str,
            "day_of_week": day_name,
            "temp_max": (daily.get("temperature_2m_max") or [None])[i],
            "temp_min": (daily.get("temperature_2m_min") or [None])[i],
            "humidity": mean_hum,
            "rain_chance": (daily.get("precipitation_probability_max") or [0])[i] or 0,
            "rain_mm": (daily.get("precipitation_sum") or [0])[i] or 0,
            "wind_speed_kmh": (daily.get("wind_speed_10m_max") or [0])[i] or 0,
            "uv_index_max": (daily.get("uv_index_max") or [None])[i] if "uv_index_max" in daily else None,
            "et0_mm": (daily.get("et0_fao_evapotranspiration_sum") or [None])[i] if "et0_fao_evapotranspiration_sum" in daily else None,
            "sunrise": (daily.get("sunrise") or [None])[i] if "sunrise" in daily else None,
            "sunset": (daily.get("sunset") or [None])[i] if "sunset" in daily else None,
            "condition": d_main,
            "description": d_desc,
            "icon": d_icon,
            "weather_code": d_code,
        })

    soil_summary = {
        "moisture_0_1cm": hourly_forecast[0]["soil_moisture"] if hourly_forecast else None,
        "temp_0cm": hourly_forecast[0]["soil_temp"] if hourly_forecast else None,
        "et0_today_mm": daily_forecast[0]["et0_mm"] if daily_forecast else None,
        "uv_index_max": daily_forecast[0]["uv_index_max"] if daily_forecast else None,
    }

    result = {
        "current": current_owm,
        "forecast": owm_forecast_list,
        "daily_forecast": daily_forecast,
        "hourly_forecast": hourly_forecast,
        "location": location,
        "soil": soil_summary,
        "source": "open-meteo",
    }
    cache.set(cache_key, result, 600)
    return result


def fetch_weather_for_coords(lat: float, lon: float) -> Dict[str, Any]:
    """
    Fetch weather for coordinates. Uses Open-Meteo directly when OPENWEATHER_API_KEY
    is absent, or enriches OpenWeather response with Open-Meteo 7-day/soil data.
    """
    api_key = os.environ.get("OPENWEATHER_API_KEY", "").strip()
    if api_key:
        try:
            weather_url = (
                f"https://api.openweathermap.org/data/2.5/weather"
                f"?lat={lat}&lon={lon}&appid={api_key}&units=metric"
            )
            weather_res = requests.get(weather_url, timeout=5)
            if weather_res.ok:
                weather_data = weather_res.json()
                forecast_url = (
                    f"https://api.openweathermap.org/data/2.5/forecast"
                    f"?lat={lat}&lon={lon}&appid={api_key}&units=metric"
                )
                forecast_res = requests.get(forecast_url, timeout=5)
                forecast_data = forecast_res.json().get("list", []) if forecast_res.ok else []
                # Still enrich with Open-Meteo daily/soil if reachable
                try:
                    om = fetch_open_meteo_weather(lat, lon)
                    return {
                        "current": weather_data,
                        "forecast": forecast_data or om["forecast"],
                        "daily_forecast": om["daily_forecast"],
                        "hourly_forecast": om["hourly_forecast"],
                        "location": om["location"],
                        "soil": om["soil"],
                        "source": "openweather+open-meteo",
                    }
                except Exception:
                    return {
                        "current": weather_data,
                        "forecast": forecast_data,
                        "location": reverse_geocode(lat, lon),
                        "source": "openweather",
                    }
        except Exception as exc:
            logger.warning("OpenWeather request failed, falling back to Open-Meteo: %s", exc)

    return fetch_open_meteo_weather(lat, lon)
