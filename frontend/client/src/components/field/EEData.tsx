
import React, { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Satellite, Loader2 } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useField } from "@/context/FieldContext";
import { useTheme } from "@/components/layout/ThemeProvider";
import {
  ActivityLogIcon,
  BarChartIcon,
  SunIcon,
  MixerHorizontalIcon,
  Half2Icon,
} from "@radix-ui/react-icons";

import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  ChartOptions,
  ChartData,
} from "chart.js";
import { Line } from "react-chartjs-2";

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend
);

import { apiFetch } from "@/lib/api";
import { EEDataResponse } from "@/types/field";
import { logger } from "@/lib/logger";

export function EEData() {
  const { token } = useAuth();
  const { selectedField } = useField();
  const { resolvedTheme } = useTheme();
  const [data, setData] = useState<EEDataResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchFieldData = async () => {
      // If no token or no selected field, strictly speaking we might want to wait or clear data
      if (!token) {
        setLoading(false);
        return;
      }

      setLoading(true);
      try {
        let endpoint = '/field/ee';
        if (selectedField) {
          endpoint += `?field_id=${selectedField.id}`;
        }

        const json = await apiFetch<EEDataResponse>(endpoint);
        setData(json);
      } catch (err) {
        logger.error("EE fetch error:", err);
        setData(null);
      } finally {
        setLoading(false);
      }
    };
    fetchFieldData();
  }, [token, selectedField]);

  // Chart data
  const chartData: ChartData<"line"> = {
    labels: data?.ndvi_time_series?.map((d) => d.date) || [],
    datasets: [
      {
        label: "NDVI",
        data: data?.ndvi_time_series?.map((d) => d.NDVI) || [],
        borderColor: "#16a34a",
        backgroundColor: "rgba(22, 163, 74, 0.2)",
        tension: 0.3,
        pointBackgroundColor: "#16a34a",
      },
    ],
  };

  const tickColor = resolvedTheme === "dark" ? "#a7f3d0" : "#065f46";
  const gridColor = resolvedTheme === "dark" ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.08)";

  const chartOptions: ChartOptions<"line"> = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: true, position: "top", labels: { color: tickColor } },
      title: { display: false },
    },
    scales: {
      x: { ticks: { color: tickColor, maxRotation: 0, autoSkip: true, maxTicksLimit: 5 }, grid: { color: gridColor } },
      y: { min: 0, max: 1, ticks: { color: tickColor }, grid: { color: gridColor } },
    },
  };

  return (
    <Card className="bg-card border-border">
      <CardHeader className="pb-3 border-b border-border/50">
        <CardTitle className="flex items-center text-primary">
          <Satellite className="mr-2 h-5 w-5" />
          Field Summary
        </CardTitle>
      </CardHeader>
      <CardContent className="pt-5">
        {loading ? (
          <div className="flex justify-center items-center h-32">
            <Loader2 className="h-6 w-6 animate-spin text-primary" />
            <span className="ml-2 text-sm text-primary">
              Fetching satellite data...
            </span>
          </div>
        ) : data?.error ? (
          <div className="p-4 rounded-lg bg-destructive/10 border border-destructive/20 text-destructive">
            <div className="flex items-center gap-2 mb-2 font-semibold">
              <span className="text-xl">⚠️</span>
              Data Unavailable
            </div>
            <p className="text-sm">{data.error}</p>
            {data.details && <p className="text-xs mt-1 opacity-80">{data.details}</p>}
          </div>
        ) : data ? (
          <div className="flex flex-col gap-5">
            {/* Compact Stats Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-sm text-foreground">
              {data.NDVI !== null && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/40 border border-border/60 px-3 py-2 min-w-0">
                  <ActivityLogIcon className="shrink-0 text-primary" />
                  <span className="truncate"><span className="font-semibold">NDVI:</span> {data.NDVI.toFixed(3)}</span>
                </div>
              )}
              {data.EVI !== null && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/40 border border-border/60 px-3 py-2 min-w-0">
                  <BarChartIcon className="shrink-0 text-primary" />
                  <span className="truncate"><span className="font-semibold">EVI:</span> {data.EVI.toFixed(3)}</span>
                </div>
              )}
              {data.rainfall_mm !== null && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/40 border border-border/60 px-3 py-2 min-w-0">
                  <MixerHorizontalIcon className="shrink-0 text-blue-500" />
                  <span className="truncate"><span className="font-semibold">Rain:</span> {data.rainfall_mm.toFixed(2)} mm</span>
                </div>
              )}
              {data.temperature_K !== null && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/40 border border-border/60 px-3 py-2 min-w-0">
                  <SunIcon className="shrink-0 text-amber-500" />
                  <span className="truncate"><span className="font-semibold">Temp:</span> {(data.temperature_K - 273.15).toFixed(1)} °C</span>
                </div>
              )}
              {data.soil_moisture !== null && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/40 border border-border/60 px-3 py-2 min-w-0">
                  <Half2Icon className="shrink-0 text-teal-500" />
                  <span className="truncate"><span className="font-semibold">Moisture:</span> {data.soil_moisture.toFixed(3)}</span>
                </div>
              )}
            </div>

            {/* NDVI Chart */}
            <div className="h-52 w-full min-w-0">
              {data.ndvi_time_series && data.ndvi_time_series.length > 0 ? (
                <Line data={chartData} options={chartOptions} />
              ) : (
                <div className="h-full flex items-center justify-center rounded-lg border border-dashed border-border text-xs text-muted-foreground">
                  No NDVI time-series points available for this boundary yet
                </div>
              )}
            </div>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            Save your field location in "My Field" to see satellite data
          </p>
        )}
      </CardContent>
    </Card>
  );
}
