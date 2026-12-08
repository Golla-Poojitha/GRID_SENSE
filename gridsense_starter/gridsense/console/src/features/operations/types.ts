export type RunStatus = "running" | "pending_approval" | "approved" | "rejected" | "escalated" | "failed";

export type Run = {
  run_id: string;
  status: RunStatus;
  priority_score: number | null;
  escalation_reason: string | null;
  complaint_id: string | null;
  created_at: string | null;
  ticket_id: string | null;
};

export type Step = {
  step_no: number;
  tool: string;
  args: Record<string, unknown> | null;
  result: Record<string, unknown> | null;
  ts: string;
};

export type FeederResolution = {
  feeder_id: string | null;
  confidence: number;
  method: string;
  reason: string;
  candidates: string[];
};

export type Plan = {
  ticket_text: string;
  crew_recommendation: string;
  customer_message: string;
  plan_source: "llm" | "template";
  notes: string[];
  flags: string[];
  degraded_tools: Array<{ tool: string; note: string }>;
  knowledge: Record<string, unknown> | string;
  requires_human_approval: true;
};

export type PriorityComponent = {
  value: number | boolean | string;
  weight: number;
  contribution: number;
  evidence?: string | null;
  basis?: string;
  cap_h?: number;
};

export type Breakdown = {
  formula: string;
  order: string;
  score: number;
  components: {
    safety_hazard: PriorityComponent;
    critical_facility: PriorityComponent;
    affected_customers: PriorityComponent;
    outage_hours: PriorityComponent;
  };
};

export type Ticket = { ticket_id: string; run_id: string; priority: number | null; status: string; approved_by: string; created_at: string; run_available?: boolean };
export type TicketList = { items: Ticket[] };

export type RunDetail = {
  run_id: string;
  status: RunStatus;
  steps: Step[];
  plan: Plan | null;
  priority_breakdown: Breakdown | null;
  priority_score: number | null;
  feeder: FeederResolution | null;
  escalation_reason: string | null;
  complaint: Record<string, unknown> | null;
  ticket: Ticket | null;
  decided_by: string | null;
  decided_at: string | null;
  decision_notes: string | null;
  created_at: string | null;
};

export type ComplaintItem = {
  complaint_id: string;
  received_ts: string | null;
  channel: string | null;
  consumer_ref: string | null;
  area_text: string | null;
  text: string;
  run_id: string | null;
  run_status: string | null;
};

export type ComplaintList = { items: ComplaintItem[]; total: number };
export type RunList = { items: Run[] };
export type Briefing = {
  text: string;
  sources: string[];
  degraded: string[];
  sections: { pending_runs: string[]; escalated_runs: string[]; open_tickets: string[] } | null;
};
export type DecisionInput = { decision: "approve" | "reject"; approved_by: string; notes?: string };
