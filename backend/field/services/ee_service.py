import time
import logging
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
    """Fetch a single MODIS MOD13Q1 band time series from ORNL DAAC (with retry)."""
    for attempt in range(2):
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
                if attempt == 0 and resp.status_code in (429, 500, 502, 503, 504):
                    time.sleep(0.5)
                    continue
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
            if out or attempt == 1:
                return out
        except Exception as exc:
            logger.debug("MODIS band %s fetch attempt %d failed: %s", band, attempt + 1, exc)
            if attempt == 0:
                time.sleep(0.5)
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
        start_modis = None
        end_modis = None
        try:
            dates_resp = requests.get(
                f"{MODIS_REST_BASE}/MOD13Q1/dates",
                params={"latitude": lat, "longitude": lon},
                headers={"Accept": "application/json"},
                timeout=15,
            )
            if dates_resp.ok:
                all_dates = dates_resp.json().get("dates", [])
                if all_dates:
                    recent_dates = all_dates[-8:]
                    start_modis = recent_dates[0]["modis_date"]
                    end_modis = recent_dates[-1]["modis_date"]
        except Exception as exc:
            logger.debug("MODIS dates lookup failed (%s); computing window", exc)

        if not start_modis or not end_modis:
            end_dt = datetime.now() - timedelta(days=16)
            start_dt = end_dt - timedelta(days=130)
            start_modis = f"A{start_dt.year}{start_dt.timetuple().tm_yday:03d}"
            end_modis = f"A{end_dt.year}{end_dt.timetuple().tm_yday:03d}"

        bands = [
            "250m_16_days_NDVI",
            "250m_16_days_EVI",
            "250m_16_days_NIR_reflectance",
            "250m_16_days_red_reflectance",
            "250m_16_days_MIR_reflectance",
        ]
        with ThreadPoolExecutor(max_workers=2) as pool:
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

        # Derive NDVI from NIR & Red reflectance if direct NDVI band dropped out
        if not ndvi_map and nir_map and red_map:
            for d in sorted(set(nir_map.keys()) & set(red_map.keys())):
                denom = nir_map[d] + red_map[d]
                if denom != 0:
                    ndvi_map[d] = max(-1.0, min(1.0, (nir_map[d] - red_map[d]) / denom))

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
        ttl = 3600 if ndvi_ts else 180
        cache.set(cache_key, result, ttl)
        return result

    return {
        "error": "Satellite and climate data temporarily unavailable",
        "details": "Could not reach ORNL MODIS or Open-Meteo",
        "fallback": True,
    }


def fetchEEData_safe(user=None, field_id=None, field_instance=None, start_date=None, end_date=None):
    """
    Fetch real-time satellite vegetation indices (MODIS MOD13Q1 via ORNL DAAC)
    and weather/soil moisture (Open-Meteo Archive) for a field.
    """
    if end_date is None:
        end_date = datetime.now().strftime('%Y-%m-%d')
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')

    field_data, err = _resolve_field(user, field_id, field_instance)
    if err:
        return err

    return _fetch_open_satellite_and_climate(field_data, start_date, end_date)
