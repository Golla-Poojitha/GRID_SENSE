import { useQuery } from "@tanstack/react-query";
import { apiGet, type ApiError } from "../../api/client";
import type { AccuracyOut, ForecastOut, ForecastSummaryOut } from "./types";

const FIVE_MINUTES_MS = 5 * 60_000;

export function useForecastSummary() {
  return useQuery<ForecastSummaryOut, ApiError>({
    queryKey: ["forecast-summary"],
    queryFn: () => apiGet<ForecastSummaryOut>("/api/v1/forecast/summary"),
    staleTime: FIVE_MINUTES_MS,
  });
}

export function useFeederForecast(feederId: string, horizon: number, historyWindow?: string) {
  return useQuery<ForecastOut, ApiError>({
    queryKey: ["forecast", feederId, horizon, historyWindow ?? null],
    queryFn: () => {
      const historyParam = historyWindow
        ? `&history_window=${encodeURIComponent(historyWindow)}`
        : "";
      return apiGet<ForecastOut>(
        `/api/v1/forecast/${encodeURIComponent(feederId)}?horizon=${encodeURIComponent(String(horizon))}${historyParam}`,
      );
    },
    enabled: Boolean(feederId),
    staleTime: FIVE_MINUTES_MS,
  });
}

export function useFeederAccuracy(feederId: string, window: string) {
  return useQuery<AccuracyOut, ApiError>({
    queryKey: ["forecast-accuracy", feederId, window],
    queryFn: () =>
      apiGet<AccuracyOut>(
        `/api/v1/forecast/${encodeURIComponent(feederId)}/accuracy?window=${encodeURIComponent(window)}`,
      ),
    enabled: Boolean(feederId),
    staleTime: FIVE_MINUTES_MS,
  });
}
