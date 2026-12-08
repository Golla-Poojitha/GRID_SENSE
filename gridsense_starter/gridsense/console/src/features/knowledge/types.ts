/** Strict TypeScript contracts matching contracts/api/knowledge.yaml (+ additive fields). */

export type Citation = {
  document: string;
  section: string;
  page: number;
  score: number;
  snippet: string;
  doc_id?: string | null;
  version?: string | null;
  status?: string | null;
};

export type Answer = {
  answer: string;
  refused: boolean;
  reason: string;
  citations: Citation[];
  index_version: string;
  prompt_version?: string | null;
  model?: string | null;
  retrieval_mode?: string | null;
};

export type DocItem = {
  doc_id: string;
  title: string;
  version: string;
  effective: string;
  status: "current" | "superseded" | string;
  doc_type?: string | null;
  pages?: number | null;
  chunk_count?: number | null;
  checksum?: string | null;
};

export type DocList = {
  items: DocItem[];
};

export type AssistantSkill = { id: string; label: string; mode: "read" | "write" | "approval_required" };
export type SkillCatalog = { role: string; skills: AssistantSkill[] };
export type ModelReport = {
  report: string;
  forecast: Record<string, unknown>;
  forecast_model: Record<string, unknown>;
  anomalies: Record<string, unknown>;
  anomaly_model: Record<string, unknown>;
  caveat: string;
};

export type ChatMessage = { id: number; role: "user" | "assistant"; content: string; source: string; created_at: string };
export type ChatHistory = { messages: ChatMessage[] };
export type ChatExchange = { messages: ChatMessage[] };

export type DocCreateInput = {
  doc_id?: string;
  title: string;
  version: string;
  effective: string;
  doc_type: string;
  text?: string;
  csv_base64?: string;
  csv_filename?: string;
};

export type StreamEvent =
  | { event: "status"; data: { stage: string; refused?: boolean } }
  | { event: "token"; data: { delta: string } }
  | { event: "done"; data: Answer };

export type FeedbackChoice = "helpful" | "not_helpful";
