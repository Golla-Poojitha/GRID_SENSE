export type Anomaly = {
  meter_id: string;
  score: number;
  rank: number;
  reasons: string[];
  model_version: string;
  run_id: string;
  scored_at: string;
  feeder_id: string;
  category: string;
  flagged: boolean;
};

export type AnomalyList = {
  items: Anomaly[];
  model_version: string;
};

export type FeedbackRecord = {
  inspection_id: string;
  outcome: FeedbackOutcome;
  inspector: string;
  inspected_on: string;
  notes?: string | null;
  created_at?: string | null;
};

export type AnomalyDetail = {
  meter_id: string;
  feeder_id: string;
  category: string;
  history_kwh: Array<number | null>;
  peer_band_kwh: Array<number | null>;
  features: Record<string, number | string | null>;
  history_ts: string[];
  peer_band_low_kwh: Array<number | null>;
  peer_band_high_kwh: Array<number | null>;
  score: number;
  rank: number;
  reasons: string[];
  model_version: string;
  feedback_history?: FeedbackRecord[];
};

export type FeedbackOutcome = "confirmed" | "false_positive" | "no_issue" | "access_denied";

export type FeedbackIn = {
  outcome: FeedbackOutcome;
  inspector: string;
  notes?: string;
};

export type Feedback = {
  inspection_id: string;
  status: "created" | "already_recorded";
};
