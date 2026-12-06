import { useState, useEffect, useCallback } from "react";
import { useAuth } from "@/context/AuthContext";
import { useField } from "@/context/FieldContext";
import { apiFetch } from "@/lib/api";
import { logger } from "@/lib/logger";

export interface WeatherData {
    temp: number | string;
    feelsLike?: number;
    condition: string;
    description?: string;
    humidity: number;
    wind: number;
    precipitation?: number;
    icon?: string;
    locationName?: string;
    state?: string | null;
    lat?: number;
    lon?: number;
    soilMoisture?: number | null;
    soilTemp?: number | null;
    et0?: number | null;
    uvIndex?: number | null;
    source?: string;
}

export interface ForecastEntry {
    dt: number;
    dt_txt?: string;
    main: { temp: number; humidity: number };
    weather: { main: string; description?: string; icon: string }[];
    wind: { speed: number };
    pop?: number;
}

export interface DailyForecastEntry {
    date: string;
    day_of_week: string;
    temp_max: number;
    temp_min: number;
    humidity: number;
    rain_chance: number;
    rain_mm: number;
    wind_speed_kmh: number;
    uv_index_max?: number | null;
    et0_mm?: number | null;
    condition: string;
    description: string;
    icon: string;
}

export interface HourlyForecastEntry {
    time: string;
    dt: number;
    temp: number;
    humidity: number;
    rain_chance: number;
    rain_mm: number;
    wind_speed_kmh: number;
    soil_moisture?: number | null;
    soil_temp?: number | null;
    et0_mm?: number | null;
    condition: string;
    description: string;
    icon: string;
}

interface UseWeatherReturn {
    weather: WeatherData | null;
    forecast: ForecastEntry[];
    dailyForecast: DailyForecastEntry[];
    hourlyForecast: HourlyForecastEntry[];
    isLoading: boolean;
    error: string | null;
    refetch: () => void;
}

export function useWeather(): UseWeatherReturn {
    const { token } = useAuth();
    const { selectedField } = useField();

    const [weather, setWeather] = useState<WeatherData | null>(null);
    const [forecast, setForecast] = useState<ForecastEntry[]>([]);
    const [dailyForecast, setDailyForecast] = useState<DailyForecastEntry[]>([]);
    const [hourlyForecast, setHourlyForecast] = useState<HourlyForecastEntry[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const fetchWeather = useCallback(async () => {
        if (!token) {
            setIsLoading(false);
            return;
        }

        setIsLoading(true);
        setError(null);

        try {
            let lat: number | undefined;
            let lon: number | undefined;
            let coordLocationName: string | undefined;
            let coordState: string | null | undefined;

            // Derive centroid directly from selectedField polygon when available
            const ring = selectedField?.polygon?.coordinates?.[0];
            if (Array.isArray(ring) && ring.length > 0) {
                const pts = ring.length > 1 && ring[0][0] === ring[ring.length - 1][0] && ring[0][1] === ring[ring.length - 1][1]
                    ? ring.slice(0, -1)
                    : ring;
                if (pts.length > 0) {
                    lon = pts.reduce((acc, p) => acc + p[0], 0) / pts.length;
                    lat = pts.reduce((acc, p) => acc + p[1], 0) / pts.length;
                }
            }

            if (lat === undefined || lon === undefined) {
                let coordEndpoint = '/field/coord';
                if (selectedField) coordEndpoint += `?field_id=${selectedField.id}`;
                const coordData = await apiFetch<any>(coordEndpoint);
                const coord = coordData?.coord || coordData?.location || null;
                coordLocationName = coordData?.location_name;
                coordState = coordData?.state;

                if (Array.isArray(coord)) {
                    [lon, lat] = coord;
                } else if (coord && typeof coord === "object") {
                    lon = coord.lon ?? coord.x;
                    lat = coord.lat ?? coord.y;
                } else if (coordData?.lat !== undefined && coordData?.lon !== undefined) {
                    lat = coordData.lat;
                    lon = coordData.lon;
                }
            }

            if (lat === undefined || lon === undefined || lat === null || lon === null) {
                setWeather(null);
                setForecast([]);
                setDailyForecast([]);
                setHourlyForecast([]);
                setIsLoading(false);
                return;
            }

            const weatherData = await apiFetch<any>(
                `/field/weather?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`
            );

            const loc = weatherData.location || {};
            const soil = weatherData.soil || {};

            setWeather({
                temp: Math.round(weatherData.current.main.temp),
                feelsLike: weatherData.current.main.feels_like !== undefined
                    ? Math.round(weatherData.current.main.feels_like)
                    : undefined,
                condition: weatherData.current.weather[0].main,
                description: weatherData.current.weather[0].description,
                humidity: weatherData.current.main.humidity,
                wind: Math.round((weatherData.current.wind.speed || 0) * 3.6),
                precipitation: weatherData.current.precipitation ?? weatherData.current.rain?.['1h'] ?? 0,
                icon: weatherData.current.weather[0].icon,
                locationName: loc.location_name || coordLocationName || weatherData.current.name,
                state: loc.state ?? coordState ?? null,
                lat: loc.lat ?? lat,
                lon: loc.lon ?? lon,
                soilMoisture: soil.moisture_0_1cm ?? null,
                soilTemp: soil.temp_0cm ?? null,
                et0: soil.et0_today_mm ?? null,
                uvIndex: soil.uv_index_max ?? null,
                source: weatherData.source,
            });

            setForecast(weatherData.forecast?.slice(0, 8) || []);
            setDailyForecast(weatherData.daily_forecast || []);
            setHourlyForecast(weatherData.hourly_forecast || []);
        } catch (err) {
            logger.error("Weather fetch error:", err);
            setError("Unable to load weather data");
            setWeather(null);
            setForecast([]);
            setDailyForecast([]);
            setHourlyForecast([]);
        } finally {
            setIsLoading(false);
        }
    }, [selectedField, token]);

    useEffect(() => {
        fetchWeather();
    }, [fetchWeather]);

    return { weather, forecast, dailyForecast, hourlyForecast, isLoading, error, refetch: fetchWeather };
}
