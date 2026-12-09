import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setApiToken } from "../../../api/client";
import OperationsConsole from "../OperationsConsole";
import type { Briefing, ComplaintList, Run, RunDetail, RunList } from "../types";

function response(payload: unknown, status = 200, requestId = "ops-req-1"): Response {
  return new Response(JSON.stringify(payload), { status,
    headers: { "Content-Type": "application/json", "X-Request-ID": requestId } });
}

const pendingRun: Run = { run_id: "RUN-1", status: "pending_approval", priority_score: 3.4,
  escalation_reason: null, complaint_id: "C-1", created_at: "2025-01-02T00:00:00Z", ticket_id: null };
const complaint: ComplaintList = { total: 1, items: [{ complaint_id: "C-1", received_ts: "2025-01-02T00:00:00Z",
  channel: "app", consumer_ref: "M000101", area_text: "Harbour Road", text: "No power at home",
  run_id: null, run_status: null }] };
const runs: RunList = { items: [pendingRun] };
const detail: RunDetail = {
  run_id: "RUN-1", status: "pending_approval", priority_score: 3.4,
  escalation_reason: null,
  steps: [{ step_no: 1, tool: "get_forecast", args: { feeder_id: "F01" },
    result: { tool: "get_forecast", ok: false, degraded: true, note: "forecast unavailable", latency_ms: 12 }, ts: "2025-01-02T00:00:00Z" }],
  plan: { ticket_text: "Inspect the reported supply issue.", crew_recommendation: "C06",
    customer_message: "We are reviewing your report.", plan_source: "template", notes: [],
    flags: ["Confirm feeder before dispatch"], degraded_tools: [{ tool: "get_forecast", note: "forecast unavailable" }],
    knowledge: { answer: "Keep clear of the wire.", citations: [{ document: "SOP-03", section: "2.1" }] },
    requires_human_approval: true },
  priority_breakdown: { formula: "20*safety + 8*critical + ln(1+customers) + age",
    order: "Safety > critical facility > customers > age", score: 3.4,
    components: { safety_hazard: { value: 0, weight: 20, contribution: 0 },
      critical_facility: { value: 0, weight: 8, contribution: 0 },
      affected_customers: { value: 50, weight: 1, contribution: 3.932, basis: "whole feeder" },
      outage_hours: { value: 0, weight: 0.15, contribution: 0, cap_h: 12 } } },
  feeder: { feeder_id: "F01", confidence: 0.9, method: "area_text", reason: "area maps to F01", candidates: ["F01"] },
  complaint: { text: "No power at home" }, ticket: null, decided_by: null, decided_at: null,
  decision_notes: null, created_at: "2025-01-02T00:00:00Z",
};

function jwtFor(sub: string, role = "operator"): string {
  const payload = btoa(JSON.stringify({ sub, role, permissions: ["operations:use", "operations:approve"] }))
    .replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `header.${payload}.signature`;
}

function renderConsole() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><OperationsConsole /></QueryClientProvider>);
}

function defaultFetch(overrides: { complaints?: Response; runs?: Response; run?: Response; tickets?: Response } = {}) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/api/v1/complaints")) return overrides.complaints ?? response(complaint);
    if (url.includes("/api/v1/tickets")) return overrides.tickets ?? response({ items: [] });
    if (url.endsWith("/api/v1/runs/RUN-1")) return overrides.run ?? response(detail);
    if (url.includes("/api/v1/runs")) return overrides.runs ?? response(runs);
    return response({});
  });
}

afterEach(() => { cleanup(); setApiToken(null); window.sessionStorage.clear(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("Operations console", () => {
  it("renders complaint inbox items and triage status", async () => {
    vi.stubGlobal("fetch", defaultFetch());
    renderConsole();
    expect(await screen.findByText("C-1")).toBeInTheDocument();
    expect(screen.getByText("No power at home")).toBeInTheDocument();
    expect(screen.getByText("Not triaged")).toBeInTheDocument();
  });

  it("shows the empty inbox state", async () => {
    vi.stubGlobal("fetch", defaultFetch({ complaints: response({ items: [], total: 0 }) }));
    renderConsole();
    expect(await screen.findByText("There are no complaints on this page.")).toBeInTheDocument();
  });

  it("shows an API error code and request id", async () => {
    vi.stubGlobal("fetch", defaultFetch({ complaints: response({ code: "bad_data", message: "Inbox unavailable", request_id: "trace-42" }, 500, "trace-42") }));
    renderConsole();
    expect(await screen.findByText("Request failed: bad_data")).toBeInTheDocument();
    expect(screen.getByText("Inbox unavailable")).toBeInTheDocument();
    expect(screen.getByText(/Request ID: trace-42/)).toBeInTheDocument();
  });

  it.each(["network", 503])("shows degraded state when the service is unavailable (%s)", async (failure) => {
    if (failure === "network") vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    else vi.stubGlobal("fetch", defaultFetch({ complaints: response({ status: "not_ready" }, 503, "trace-503") }));
    renderConsole();
    expect(await screen.findByText("Operations service unavailable")).toBeInTheDocument();
  });

  it("shows feeder confidence, degraded step, priority breakdown, and plan flags", async () => {
    vi.stubGlobal("fetch", defaultFetch());
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    expect(await screen.findByText("90% confidence")).toBeInTheDocument();
    expect(screen.getByText("Please confirm this feeder.")).toBeInTheDocument();
    expect(screen.getByText("get_forecast")).toBeInTheDocument();
    expect(screen.getByText("degraded")).toBeInTheDocument();
    expect(document.querySelector(".ops-priority-total")).toHaveTextContent("3.400");
    expect(screen.getByText("Confirm feeder before dispatch")).toBeInTheDocument();
  });

  it("disables decisions unless the run is pending approval", async () => {
    vi.stubGlobal("fetch", defaultFetch({ runs: response({ items: [{ ...pendingRun, status: "approved" }] }),
      run: response({ ...detail, status: "approved" }) }));
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    expect(await screen.findByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
  });

  it("does not post before confirmation and cancel sends nothing", async () => {
    const fetchMock = defaultFetch();
    vi.stubGlobal("fetch", fetchMock);
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    await screen.findByText("90% confidence");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Run RUN-1 · priority 3.400 · crew C06");
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/approve"))).toHaveLength(0);
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel" }));
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/approve"))).toHaveLength(0);
  });

  it("posts approval with the JWT subject after confirmation", async () => {
    const token = jwtFor("operator-7");
    window.sessionStorage.setItem("gridsense.access_token", token);
    setApiToken(token);
    let posted: unknown;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/approve")) { posted = JSON.parse(String(init?.body)); return response({ ...pendingRun, status: "approved" }); }
      if (url.includes("/api/v1/complaints")) return response(complaint);
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(detail);
      if (url.includes("/api/v1/runs")) return response(runs);
      return response({});
    });
    vi.stubGlobal("fetch", fetchMock);
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    await screen.findByText("Approving as operator-7");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm approve" }));
    await waitFor(() => expect(posted).toEqual({ decision: "approve", approved_by: "operator-7" }));
  });

  it("keeps a newly approved run visible and lists its ticket", async () => {
    const token = jwtFor("operator-7");
    window.sessionStorage.setItem("gridsense.access_token", token);
    setApiToken(token);
    let approved = false;
    const approvedRun: Run = { ...pendingRun, status: "approved", ticket_id: "TKT-1" };
    const approvedDetail: RunDetail = { ...detail, status: "approved", decided_by: "operator-7",
      ticket: { ticket_id: "TKT-1", run_id: "RUN-1", priority: 3.4, status: "open", approved_by: "operator-7", created_at: "2025-01-02T00:00:00Z" } };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/tickets")) return response({ items: approved ? [
        { ticket_id: "TKT-1", run_id: "RUN-1", priority: 3.4, status: "open", approved_by: "operator-7",
          created_at: "2025-01-02T00:00:00Z", run_available: true },
      ] : [] });
      if (url.includes("/approve")) { approved = true; return response(approvedRun); }
      if (url.includes("/api/v1/complaints")) return response(complaint);
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(approved ? approvedDetail : detail);
      if (url.includes("/api/v1/runs")) return response({ items: [approved ? approvedRun : pendingRun] });
      return response({});
    }));
    renderConsole();
    await userEvent.selectOptions(await screen.findByLabelText("Status"), "pending_approval");
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm approve" }));

    expect((await screen.findAllByText("TKT-1")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText(/^approved$/i)).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Tickets" })).toBeInTheDocument();
  });

  it.each(["operator", "admin"]) ("allows %s to soft-delete a triage with confirmation", async (role) => {
    const token = jwtFor(`${role}-7`, role);
    window.sessionStorage.setItem("gridsense.access_token", token);
    setApiToken(token);
    let deleted = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "DELETE" && url.endsWith("/api/v1/runs/RUN-1")) {
        deleted = true;
        return response({ run_id: "RUN-1", deleted: true });
      }
      if (url.includes("/api/v1/complaints")) return response(complaint);
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(detail);
      if (url.includes("/api/v1/runs")) return response({ items: deleted ? [] : [pendingRun] });
      return response({});
    });
    vi.stubGlobal("fetch", fetchMock);
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete triage" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("audit history is retained");
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm delete" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(true));
    expect(await screen.findByText("Select or triage a run to review its evidence and plan.")).toBeInTheDocument();
  });

  it("shows a server conflict message after an approval conflict", async () => {
    const token = jwtFor("operator-7");
    window.sessionStorage.setItem("gridsense.access_token", token);
    setApiToken(token);
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/approve")) return response({ code: "conflict", message: "This run is no longer pending.", request_id: "conflict-1" }, 409, "conflict-1");
      if (url.includes("/api/v1/complaints")) return response(complaint);
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(detail);
      if (url.includes("/api/v1/runs")) return response(runs);
      return response({});
    });
    vi.stubGlobal("fetch", fetchMock);
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    await screen.findByText("90% confidence");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm approve" }));
    expect(await screen.findByText("This run is no longer pending.")).toBeInTheDocument();
  });

  it("shows briefing text and degraded sources", async () => {
    const briefing: Briefing = { text: "Morning briefing\nForecast unavailable.", sources: ["agent store"],
      degraded: ["forecast unavailable (URLError)"], sections: { pending_runs: [], escalated_runs: [], open_tickets: [] } };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/briefing")) return response(briefing);
      if (url.includes("/api/v1/complaints")) return response({ items: [], total: 0 });
      if (url.includes("/api/v1/runs")) return response({ items: [] });
      return response({});
    }));
    renderConsole();
    await userEvent.click(screen.getByRole("button", { name: "Generate briefing" }));
    expect(await screen.findByText("forecast unavailable (URLError)")).toBeInTheDocument();
    expect(screen.getByText(/Forecast unavailable\./)).toBeInTheDocument();
    expect(screen.getByText("agent store")).toBeInTheDocument();
  });

  it("posts the selected inbox complaint and opens its run", async () => {
    let posted: unknown;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/triage")) { posted = JSON.parse(String(init?.body)); return response(pendingRun, 202); }
      if (url.includes("/api/v1/complaints")) return response(complaint);
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(detail);
      if (url.includes("/api/v1/runs")) return response(runs);
      return response({});
    }));
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: "Triage" }));
    await waitFor(() => expect(posted).toEqual({ complaint_id: "C-1", text: "No power at home", consumer_ref: "M000101",
      area_text: "Harbour Road", channel: "app" }));
    expect(await screen.findByText("90% confidence")).toBeInTheDocument();
  });

  it("allows an admin or operator to approve an escalated triage run", async () => {
    const payload = btoa(JSON.stringify({ sub: "admin-1", role: "admin", permissions: ["operations:use", "operations:approve"] }))
      .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    const token = `header.${payload}.signature`;
    window.sessionStorage.setItem("gridsense.access_token", token);
    setApiToken(token);
    const escalatedRun: Run = { ...pendingRun, status: "escalated", escalation_reason: "complaint is unclear - a human must read it" };
    const escalatedDetail: RunDetail = { ...detail, status: "escalated", escalation_reason: "complaint is unclear - a human must read it" };
    let posted: unknown;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/approve")) { posted = JSON.parse(String(init?.body)); return response({ ...escalatedRun, status: "approved" }); }
      if (url.includes("/api/v1/complaints")) return response(complaint);
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(escalatedDetail);
      if (url.includes("/api/v1/runs")) return response({ items: [escalatedRun] });
      return response({});
    }));
    renderConsole();
    await userEvent.click(await screen.findByRole("button", { name: /RUN-1/ }));
    const approveBtn = await screen.findByRole("button", { name: "Approve" });
    expect(approveBtn).toBeEnabled();
    await userEvent.click(approveBtn);
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm approve" }));
    await waitFor(() => expect(posted).toEqual({ decision: "approve", approved_by: "admin-1" }));
  });

  it("replaces Triage with Delete immediately after creating a triage and restores Triage on delete", async () => {
    const token = jwtFor("operator-7");
    window.sessionStorage.setItem("gridsense.access_token", token);
    setApiToken(token);
    let triaged = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/triage") && init?.method === "POST") {
        triaged = true;
        return response(pendingRun, 202);
      }
      if (url.endsWith("/api/v1/runs/RUN-1") && init?.method === "DELETE") {
        triaged = false;
        return response({ run_id: "RUN-1", deleted: true });
      }
      if (url.includes("/api/v1/complaints")) {
        return response({
          items: [{ ...complaint.items[0], run_id: triaged ? "RUN-1" : null, run_status: triaged ? "pending_approval" : null }],
          total: 1,
        });
      }
      if (url.endsWith("/api/v1/runs/RUN-1")) return response(detail);
      if (url.includes("/api/v1/runs")) return response({ items: triaged ? [pendingRun] : [] });
      if (url.includes("/api/v1/tickets")) return response({ items: [] });
      return response({});
    });
    vi.stubGlobal("fetch", fetchMock);

    renderConsole();
    const triageButton = await screen.findByRole("button", { name: "Triage" });
    await userEvent.click(triageButton);

    const deleteButton = await screen.findByRole("button", { name: "Delete" });
    expect(deleteButton).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Triage" })).not.toBeInTheDocument();

    await userEvent.click(deleteButton);
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u, init]) => String(u).endsWith("/api/v1/runs/RUN-1") && init?.method === "DELETE")).toBe(true));
    expect(await screen.findByRole("button", { name: "Triage" })).toBeInTheDocument();
  });
});
