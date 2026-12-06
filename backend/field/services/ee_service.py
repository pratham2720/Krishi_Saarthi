import ee
import time
import logging
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Dict
from django.core.cache import cache
from django.shortcuts import get_object_or_404
import requests
from ..models import FieldData
from .weather_service import get_polygon_centroid, OPEN_METEO_ARCHIVE_URL

logger = logging.getLogger(__name__)

MODIS_REST_BASE = "https://modis.ornl.gov/rst/api/v1"

class CircuitBreaker:
    def __init__(self, failure_threshold=3, recovery_timeout=60):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "CLOSED"  # CLOSED, OPEN, HALF-OPEN

    def allow_request(self):
        if self.state == "OPEN":
            if time.time() - self.last_failure_time > self.recovery_timeout:
                self.state = "HALF-OPEN"
                logger.info("Circuit breaker probing (HALF-OPEN)")
                return True
            return False
        return True

    def record_failure(self):
        self.failure_count += 1
        self.last_failure_time = time.time()
        if self.failure_count >= self.failure_threshold:
            self.state = "OPEN"
            logger.error("Circuit breaker OPENED after %d failures", self.failure_count)

    def record_success(self):
        if self.state == "HALF-OPEN":
            self.state = "CLOSED"
            self.failure_count = 0
            logger.info("Circuit breaker CLOSED (Recovered)")
        elif self.state == "CLOSED":
            self.failure_count = 0

# Global circuit breaker instance
ee_breaker = CircuitBreaker()

def _resolve_field(user, field_id, field_instance):
    """Resolve FieldData instance or return (None, error_dict)."""
    if field_instance:
        return field_instance, None
    if field_id and user:
        return get_object_or_404(FieldData, id=field_id, user=user), None
    if user:
        field_data = FieldData.objects.filter(user=user).first()
        if not field_data:
            return None, {"error": "No fields found"}
        return field_data, None
    return None, {"error": "User or field required"}


def _fetch_modis_band(lat: float, lon: float,
                      start_modis: str, end_modis: str, band: str) -> Dict[str, float]:
    """Fetch a single MODIS MOD13Q1 band time series from ORNL DAAC."""
    try:
        resp = requests.get(
            f"{MODIS_REST_BASE}/MOD13Q1/subset",
            params={
                "latitude": lat,
                "longitude": lon,
                "startDate": start_modis,
                "endDate": end_modis,
                "kmAboveBelow": 0,
                "kmLeftRight": 0,
                "band": band,
            },
            headers={"Accept": "application/json"},
            timeout=15,
        )
        if not resp.ok:
            return {}
        out: Dict[str, float] = {}
        for item in resp.json().get("subset", []):
            cal_date = item.get("calendar_date")
            raw_vals = item.get("data") or []
            if cal_date and raw_vals:
                val = raw_vals[0]
                # MODIS MOD13Q1 scale factor is 0.0001; fill values are <= -3000 or > 10000
                if isinstance(val, (int, float)) and -3000 < val <= 10000:
                    out[cal_date] = val * 0.0001
        return out
    except Exception as exc:
        logger.debug("MODIS band %s fetch failed: %s", band, exc)
        return {}


def _fetch_open_satellite_and_climate(field_data: FieldData, start_date: str, end_date: str) -> Dict:
    """
    Fetch real satellite vegetation indices (MODIS MOD13Q1 via ORNL DAAC) and
    historical weather/soil moisture (Open-Meteo Archive) when Google Earth Engine
    is unauthenticated or unavailable.
    """
    cache_key = f"open_sat_climate:{field_data.id}:{start_date}:{end_date}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    centroid = get_polygon_centroid(field_data.polygon)
    if not centroid:
        return {"error": "Invalid field polygon coordinates"}
    lon, lat = centroid

    ndvi_ts: list = []
    ndwi_ts: list = []
    latest_ndvi = None
    latest_evi = None
    latest_savi = None

    # 1. MODIS Terra 250m 16-day vegetation indices (ORNL DAAC REST API)
    try:
        dates_resp = requests.get(
            f"{MODIS_REST_BASE}/MOD13Q1/dates",
            params={"latitude": lat, "longitude": lon},
            headers={"Accept": "application/json"},
            timeout=12,
        )
        if dates_resp.ok:
            all_dates = dates_resp.json().get("dates", [])
            if all_dates:
                recent_dates = all_dates[-8:]
                start_modis = recent_dates[0]["modis_date"]
                end_modis = recent_dates[-1]["modis_date"]

                bands = [
                    "250m_16_days_NDVI",
                    "250m_16_days_EVI",
                    "250m_16_days_NIR_reflectance",
                    "250m_16_days_red_reflectance",
                    "250m_16_days_MIR_reflectance",
                ]
                with ThreadPoolExecutor(max_workers=5) as pool:
                    futures = {
                        b: pool.submit(_fetch_modis_band, lat, lon, start_modis, end_modis, b)
                        for b in bands
                    }
                    band_maps = {b: fut.result() for b, fut in futures.items()}

                ndvi_map = band_maps["250m_16_days_NDVI"]
                evi_map = band_maps["250m_16_days_EVI"]
                nir_map = band_maps["250m_16_days_NIR_reflectance"]
                red_map = band_maps["250m_16_days_red_reflectance"]
                mir_map = band_maps["250m_16_days_MIR_reflectance"]

                for d in sorted(ndvi_map.keys()):
                    ndvi_val = round(ndvi_map[d], 4)
                    ndvi_ts.append({"date": d, "NDVI": ndvi_val})

                    nir = nir_map.get(d)
                    mir = mir_map.get(d)
                    if nir is not None and mir is not None and (nir + mir) != 0:
                        ndwi_val = max(-1.0, min(1.0, (nir - mir) / (nir + mir)))
                        ndwi_ts.append({"date": d, "NDWI": round(ndwi_val, 4)})

                if ndvi_ts:
                    latest_ndvi = ndvi_ts[-1]["NDVI"]
                if evi_map:
                    latest_evi = round(evi_map[sorted(evi_map.keys())[-1]], 4)
                # Compute SAVI from latest NIR & RED reflectance
                common_dates = sorted(set(nir_map.keys()) & set(red_map.keys()))
                if common_dates:
                    ld = common_dates[-1]
                    nir_v, red_v = nir_map[ld], red_map[ld]
                    if (nir_v + red_v + 0.5) != 0:
                        latest_savi = round(((nir_v - red_v) / (nir_v + red_v + 0.5)) * 1.5, 4)
    except Exception as exc:
        logger.warning("MODIS REST API failed for field %s: %s", field_data.id, exc)

    # 2. Open-Meteo Archive historical rainfall, temperature, and soil moisture
    rainfall_val = None
    temp_k_val = None
    soil_val = None
    try:
        # Archive has a ~3-day lag behind real time
        archive_end = min(
            datetime.strptime(end_date, "%Y-%m-%d").date(),
            (datetime.now() - timedelta(days=3)).date(),
        )
        archive_start = min(
            datetime.strptime(start_date, "%Y-%m-%d").date(),
            archive_end - timedelta(days=7),
        )
        om_resp = requests.get(
            OPEN_METEO_ARCHIVE_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "start_date": archive_start.isoformat(),
                "end_date": archive_end.isoformat(),
                "daily": "temperature_2m_mean,precipitation_sum",
                "hourly": "soil_moisture_0_to_7cm",
                "timezone": "auto",
            },
            timeout=10,
        )
        if om_resp.ok:
            om_data = om_resp.json()
            daily = om_data.get("daily", {})
            temps = [t for t in (daily.get("temperature_2m_mean") or []) if t is not None]
            rains = [r for r in (daily.get("precipitation_sum") or []) if r is not None]
            soils = [s for s in (om_data.get("hourly", {}).get("soil_moisture_0_to_7cm") or []) if s is not None]

            if temps:
                temp_k_val = round((sum(temps) / len(temps)) + 273.15, 2)
            if rains:
                rainfall_val = round(sum(rains) / len(rains), 3)
            if soils:
                soil_val = round(sum(soils) / len(soils), 4)
    except Exception as exc:
        logger.warning("Open-Meteo archive failed for field %s: %s", field_data.id, exc)

    result = {
        "NDVI": latest_ndvi,
        "EVI": latest_evi,
        "SAVI": latest_savi,
        "crop_type_class": None,
        "rainfall_mm": rainfall_val,
        "temperature_K": temp_k_val,
        "soil_moisture": soil_val,
        "ndvi_time_series": ndvi_ts,
        "ndwi_time_series": ndwi_ts,
    }
    if any(v is not None for k, v in result.items() if k not in ("ndvi_time_series", "ndwi_time_series")) or ndvi_ts:
        cache.set(cache_key, result, 3600)
        return result

    return {
        "error": "Satellite and climate data temporarily unavailable",
        "details": "Could not reach Earth Engine, MODIS, or Open-Meteo",
        "fallback": True,
    }


def fetchEEData_safe(user=None, field_id=None, field_instance=None, start_date=None, end_date=None):
    """
    Wrapper for fetchEEData that tries Google Earth Engine (with circuit breaker)
    and automatically falls back to MODIS ORNL DAAC + Open-Meteo Archive when
    Earth Engine is unauthenticated or unavailable.
    """
    if end_date is None:
        end_date = datetime.now().strftime('%Y-%m-%d')
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')

    field_data, err = _resolve_field(user, field_id, field_instance)
    if err:
        return err

    if not ee_breaker.allow_request():
        logger.info("Earth Engine circuit breaker open; using MODIS + Open-Meteo fallback")
        return _fetch_open_satellite_and_climate(field_data, start_date, end_date)

    try:
        data = _fetch_ee_data_impl(user, field_id, field_data, start_date, end_date)
        ee_breaker.record_success()
        return data
    except Exception as e:
        ee_breaker.record_failure()
        logger.warning("EE Service unavailable (%s); falling back to MODIS + Open-Meteo", e)
        return _fetch_open_satellite_and_climate(field_data, start_date, end_date)

def _fetch_ee_data_impl(user, field_id, field_instance, start_date, end_date):
    """
    Implementation of Earth Engine data path.
    """
    field_data, err = _resolve_field(user, field_id, field_instance)
    if err:
        return err

    coords = field_data.polygon
    # Ensure coords is a valid geometry or list of lists
    if isinstance(coords, dict) and 'coordinates' in coords:
        geom = coords['coordinates']
    else:
        geom = coords
        
    aoi = ee.Geometry.Polygon(geom)

    # --- Vegetation Indices ---
    sentinel = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .median()
    )

    ndvi = sentinel.normalizedDifference(["B8", "B4"]).rename("NDVI")
    evi = sentinel.expression(
        "2.5 * ((NIR - RED) / (NIR + 6*RED - 7.5*BLUE + 1))",
        {
            "NIR": sentinel.select("B8"),
            "RED": sentinel.select("B4"),
            "BLUE": sentinel.select("B2"),
        },
    ).rename("EVI")
    savi = sentinel.expression(
        "((NIR - RED) / (NIR + RED + 0.5)) * (1.5)",
        {"NIR": sentinel.select("B8"), "RED": sentinel.select("B4")},
    ).rename("SAVI")

    veg_stats = (
        ee.Image.cat([ndvi, evi, savi])
        .reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=aoi,
            scale=10,
            bestEffort=True,
        )
        .getInfo()
        or {}
    )

    # --- Crop Type ---
    worldcover = ee.Image("ESA/WorldCover/v100/2020")
    crop_class = (
        worldcover.reduceRegion(
            reducer=ee.Reducer.mode(),
            geometry=aoi,
            scale=10,
            bestEffort=True,
        ).getInfo()
        or {}
    )
    crop_type = crop_class.get("Map")

    # --- Rainfall ---
    rainfall = (
        ee.ImageCollection("UCSB-CHG/CHIRPS/DAILY")
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .mean()
        .reduceRegion(ee.Reducer.mean(), aoi, 5000)
        .getInfo()
        or {}
    )
    rainfall_val = rainfall.get("precipitation")

    # --- Temperature ---
    lst = (
        ee.ImageCollection("MODIS/061/MOD11A2")
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .mean()
        .select("LST_Day_1km")
        .multiply(0.02)
        .reduceRegion(ee.Reducer.mean(), aoi, 1000)
        .getInfo()
        or {}
    )
    temp_val = lst.get("LST_Day_1km")

    # --- Soil Moisture ---
    soil = (
        ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_RAW")
        .filterDate(start_date, end_date)
        .mean()
        .select("volumetric_soil_water_layer_1")
        .reduceRegion(ee.Reducer.mean(), aoi, 10000)
        .getInfo()
        or {}
    )
    soil_val = soil.get("volumetric_soil_water_layer_1")

    # --- NDVI Time Series ---
    ndvi_ts = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .map(
            lambda img: img.normalizedDifference(["B8", "B4"])
            .rename("NDVI")
            .set("date", img.date().format("YYYY-MM-dd"))
        )
        .select("NDVI")
    )

    ndvi_series = ndvi_ts.map(
        lambda img: ee.Feature(
            None,
            {
                "date": img.get("date"),
                "NDVI": img.reduceRegion(
                    ee.Reducer.mean(), aoi, 10
                ).get("NDVI"),
            },
        )
    )

    ndvi_list = ndvi_series.aggregate_array("NDVI").getInfo()
    date_list = ndvi_series.aggregate_array("date").getInfo()
    time_series = []
    if ndvi_list and date_list:
        for d, v in zip(date_list, ndvi_list):
            if v is not None:
                time_series.append({"date": d, "NDVI": v})

    # --- NDWI Time Series ---
    ndwi_ts = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(aoi)
        .filterDate(start_date, end_date)
        .map(
            lambda img: img.normalizedDifference(["B3", "B8"])
            .rename("NDWI")
            .set("date", img.date().format("YYYY-MM-dd"))
        )
        .select("NDWI")
    )

    ndwi_series = ndwi_ts.map(
        lambda img: ee.Feature(
            None,
            {
                "date": img.get("date"),
                "NDWI": img.reduceRegion(
                    ee.Reducer.mean(), aoi, 10
                ).get("NDWI"),
            },
        )
    )

    ndwi_list = ndwi_series.aggregate_array("NDWI").getInfo()
    ndwi_date_list = ndwi_series.aggregate_array("date").getInfo()
    ndwi_time_series = []
    if ndwi_list and ndwi_date_list:
        for d, v in zip(ndwi_date_list, ndwi_list):
            if v is not None:
                ndwi_time_series.append({"date": d, "NDWI": v})

    return {
        "NDVI": veg_stats.get("NDVI"),
        "EVI": veg_stats.get("EVI"),
        "SAVI": veg_stats.get("SAVI"),
        "crop_type_class": crop_type,
        "rainfall_mm": rainfall_val,
        "temperature_K": temp_val,
        "soil_moisture": soil_val,
        "ndvi_time_series": time_series,
        "ndwi_time_series": ndwi_time_series,
    }
