import { useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Loader2, CloudOff, MapPin } from "lucide-react";
import { DailyForecastEntry, HourlyForecastEntry, WeatherData } from "@/hooks/useWeather";

interface WeatherWidgetProps {
    weather: WeatherData | null;
    dailyForecast?: DailyForecastEntry[];
    hourlyForecast?: HourlyForecastEntry[];
    isLoading?: boolean;
    error?: string | null;
}

export function getWeatherMaterialIcon(condition?: string, icon?: string): string {
    const cond = (condition || "").toLowerCase();
    if (cond.includes("thunder")) return "thunderstorm";
    if (cond.includes("rain") || cond.includes("drizzle")) return "rainy";
    if (cond.includes("snow")) return "ac_unit";
    if (cond.includes("fog") || cond.includes("mist") || cond.includes("haze")) return "foggy";
    if (icon === "02d" || cond.includes("partly")) return "partly_cloudy_day";
    if (cond.includes("cloud")) return "cloud";
    if (icon?.endsWith("n")) return "nights_stay";
    return "wb_sunny";
}

export function WeatherWidget({
    weather,
    dailyForecast = [],
    hourlyForecast = [],
    isLoading,
    error,
}: WeatherWidgetProps) {
    const [forecastView, setForecastView] = useState<"daily" | "hourly">("daily");

    return (
        <Card className="bg-gradient-to-br from-blue-500 to-blue-600 dark:from-blue-900 dark:to-slate-900 border-none text-white shadow-lg relative overflow-hidden h-full">
            <CardContent className="p-6 h-full flex flex-col justify-between">
                <div className="absolute top-0 right-0 p-4 opacity-10 pointer-events-none">
                    <span className="material-symbols-outlined text-9xl">
                        {getWeatherMaterialIcon(weather?.condition, weather?.icon)}
                    </span>
                </div>

                {isLoading ? (
                    <div className="relative z-10 flex flex-col items-center justify-center h-full gap-2 py-8">
                        <Loader2 className="h-8 w-8 animate-spin text-blue-100" />
                        <p className="text-sm text-blue-100">Loading weather...</p>
                    </div>
                ) : error || !weather ? (
                    <div className="relative z-10 flex flex-col items-center justify-center h-full gap-2 py-8">
                        <CloudOff className="h-8 w-8 text-blue-100" />
                        <p className="text-sm text-blue-100">{error || "Weather data unavailable"}</p>
                        <p className="text-xs text-blue-200">Save a field location to see weather</p>
                    </div>
                ) : (
                    <div className="relative z-10 flex flex-col h-full justify-between gap-4">
                        {/* Header & Current Weather */}
                        <div>
                            <div className="flex justify-between items-start gap-2">
                                <div className="min-w-0">
                                    <div className="flex items-center gap-1.5 text-blue-100 text-xs font-medium">
                                        <MapPin className="h-3.5 w-3.5 shrink-0" />
                                        <span className="truncate">
                                            {weather.locationName || "Field Location"}
                                        </span>
                                    </div>
                                    <div className="flex items-center mt-2">
                                        <span className="text-5xl font-bold tracking-tighter">{weather.temp}°</span>
                                        <div className="ml-3">
                                            <p className="text-lg font-medium capitalize">
                                                {weather.description || weather.condition}
                                            </p>
                                            <p className="text-xs text-blue-100">
                                                {weather.feelsLike !== undefined ? `Feels like ${weather.feelsLike}°C` : `Humidity ${weather.humidity}%`}
                                            </p>
                                        </div>
                                    </div>
                                </div>
                                <span className="material-symbols-outlined text-4xl text-yellow-300 shrink-0">
                                    {getWeatherMaterialIcon(weather.condition, weather.icon)}
                                </span>
                            </div>

                            {/* Key Metrics */}
                            <div className="mt-4 pt-3 border-t border-white/20 grid grid-cols-3 gap-2 text-center">
                                <div className="flex flex-col items-center">
                                    <span className="text-[11px] text-blue-100">Wind</span>
                                    <span className="font-bold text-sm">{weather.wind} km/h</span>
                                </div>
                                <div className="flex flex-col items-center">
                                    <span className="text-[11px] text-blue-100">Humidity</span>
                                    <span className="font-bold text-sm">{weather.humidity}%</span>
                                </div>
                                <div className="flex flex-col items-center">
                                    <span className="text-[11px] text-blue-100">
                                        {weather.et0 !== null && weather.et0 !== undefined ? "ET₀" : "Rain"}
                                    </span>
                                    <span className="font-bold text-sm">
                                        {weather.et0 !== null && weather.et0 !== undefined
                                            ? `${weather.et0.toFixed(1)} mm`
                                            : `${weather.precipitation ?? 0} mm`}
                                    </span>
                                </div>
                            </div>
                        </div>

                        {/* Forecast Strip */}
                        {(dailyForecast.length > 0 || hourlyForecast.length > 0) && (
                            <div className="pt-3 border-t border-white/20">
                                <div className="flex items-center justify-between mb-2">
                                    <span className="text-xs font-medium text-blue-100">
                                        {forecastView === "daily" ? "7-Day Forecast" : "Next Hours"}
                                    </span>
                                    <div className="flex gap-1 bg-white/10 rounded-md p-0.5 text-[11px]">
                                        <button
                                            type="button"
                                            onClick={() => setForecastView("daily")}
                                            className={`px-2 py-0.5 rounded transition-colors ${
                                                forecastView === "daily" ? "bg-white/25 font-semibold" : "text-blue-100 hover:text-white"
                                            }`}
                                        >
                                            7-Day
                                        </button>
                                        <button
                                            type="button"
                                            onClick={() => setForecastView("hourly")}
                                            className={`px-2 py-0.5 rounded transition-colors ${
                                                forecastView === "hourly" ? "bg-white/25 font-semibold" : "text-blue-100 hover:text-white"
                                            }`}
                                        >
                                            Hourly
                                        </button>
                                    </div>
                                </div>

                                {forecastView === "daily" ? (
                                    <div className="flex sm:grid sm:grid-cols-7 gap-1.5 sm:gap-1 overflow-x-auto no-scrollbar pb-1 sm:pb-0 text-center snap-x">
                                        {dailyForecast.slice(0, 7).map((d, idx) => (
                                            <div
                                                key={d.date}
                                                className="min-w-[54px] sm:min-w-0 shrink-0 snap-start bg-white/10 rounded-md py-1.5 px-1.5 sm:px-1 flex flex-col items-center gap-0.5"
                                                title={`${d.day_of_week}: ${d.description}, Rain ${d.rain_chance}%`}
                                            >
                                                <span className="text-[10px] text-blue-100 font-medium">
                                                    {idx === 0 ? "Today" : d.day_of_week.slice(0, 3)}
                                                </span>
                                                <span className="material-symbols-outlined text-base text-yellow-200">
                                                    {getWeatherMaterialIcon(d.condition, d.icon)}
                                                </span>
                                                <span className="text-[11px] font-bold">
                                                    {Math.round(d.temp_max)}°
                                                </span>
                                                <span className="text-[10px] text-blue-200">
                                                    {Math.round(d.temp_min)}°
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                ) : (
                                    <div className="flex sm:grid sm:grid-cols-6 gap-1.5 sm:gap-1 overflow-x-auto no-scrollbar pb-1 sm:pb-0 text-center snap-x">
                                        {hourlyForecast.filter((_, i) => i % 3 === 0).slice(0, 6).map((h) => (
                                            <div
                                                key={h.time}
                                                className="min-w-[58px] sm:min-w-0 shrink-0 snap-start bg-white/10 rounded-md py-1.5 px-1.5 sm:px-1 flex flex-col items-center gap-0.5"
                                                title={`${h.description}, Rain ${h.rain_chance}%`}
                                            >
                                                <span className="text-[10px] text-blue-100">
                                                    {h.time.slice(11, 16)}
                                                </span>
                                                <span className="material-symbols-outlined text-base text-yellow-200">
                                                    {getWeatherMaterialIcon(h.condition, h.icon)}
                                                </span>
                                                <span className="text-[11px] font-bold">
                                                    {Math.round(h.temp)}°
                                                </span>
                                                <span className="text-[10px] text-blue-200">
                                                    {h.rain_chance}%
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                )}
            </CardContent>
        </Card>
    );
}
