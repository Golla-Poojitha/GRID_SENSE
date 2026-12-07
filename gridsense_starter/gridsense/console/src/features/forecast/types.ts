export type HourPoint = {
  target_ts: string;
  predicted_kw: number;
  actual_kw?: number | null;
  p10_kw?: number | null;
  p90_kw?: number | null;
};

export type ActualPoint = {
  target_ts: string;
  actual_kw: number | null;
};

export type ForecastOut = {
  feeder_id: string;
  model_version: string;
  as_of?: string | null;
  is_stale?: boolean;
  points: HourPoint[];
  actuals?: ActualPoint[];
};

export type ForecastSummaryItem = {
  feeder_id: string;
  peak_kw: number;
  peak_ts: string;
  energy_kwh: number;
  rated_kw?: number | null;
  peak_utilization_pct?: number | null;
};

export type ForecastSummaryOut = {
  items: ForecastSummaryItem[];
  model_version: string;
  as_of?: string | null;
  is_stale?: boolean;
};

export type MetricBlock = {
  wape: number;
  mae?: number;
  rmse?: number;
};

export type AccuracyOut = {
  feeder_id: string;
  window: string;
  wape: number;
  rmse: number;
  mae?: number | null;
  baselines: Record<string, MetricBlock>;
  slices?: Record<string, MetricBlock> | null;
  model_version: string;
};
