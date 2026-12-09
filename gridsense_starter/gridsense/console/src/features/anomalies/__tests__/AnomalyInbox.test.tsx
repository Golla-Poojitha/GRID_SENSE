import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import AnomalyInbox from "../AnomalyInbox";
import type { AnomalyDetail, AnomalyList } from "../types";
import { formatTime } from "../format";

function mockResponse<T>(payload: T, status = 200, requestId = "trace-abc"): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-ID": requestId },
  });
}

function renderInbox() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/anomalies"]}><AnomalyInbox /></MemoryRouter></QueryClientProvider>);
}

const firstMeter = {
  meter_id: "M000001", score: 0.91, rank: 1, reasons: ["Flat use versus peers"],
  model_version: "anomaly-v1", run_id: "run-1", scored_at: "2024-09-01T00:00:00Z",
  feeder_id: "F01", category: "home", flagged: true,
};

const detail: AnomalyDetail = {
  meter_id: "M000001", feeder_id: "F01", category: "home", history_kwh: [1.2],
  peer_band_kwh: [1.5], peer_band_low_kwh: [0.8], peer_band_high_kwh: [2.1],
  history_ts: ["2024-08-31"], features: { as_of: "2024-09-01T00:00:00Z", load_factor: 0.42 },
  score: 0.91, rank: 1, reasons: ["Flat use versus peers"], model_version: "anomaly-v1",
};

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("AnomalyInbox", () => {
  it("renders ranked table rows and reason chips from the list response", async () => {
    const payload: AnomalyList = { items: [firstMeter, { ...firstMeter, meter_id: "M000002", rank: 2, score: 0.7, flagged: false }], model_version: "anomaly-v1" };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(mockResponse(payload)).mockResolvedValue(mockResponse(detail)));
    renderInbox();

    const meterOne = await screen.findByRole("button", { name: "View details for M000001" });
    const meterTwo = screen.getByRole("button", { name: "View details for M000002" });
    expect(meterOne.compareDocumentPosition(meterTwo) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByText("Flat use versus peers").length).toBeGreaterThan(0);
  });

  it("shows the empty state when the list has no items", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse({ items: [], model_version: "anomaly-v1" } satisfies AnomalyList)));
    renderInbox();
    expect(await screen.findByText("No meters match these filters")).toBeInTheDocument();
  });

  it("shows the degraded service message and request id for a 503", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse({ code: "service_not_ready", message: "service not ready", request_id: "req-503" }, 503, "req-503")));
    renderInbox();
    expect(await screen.findByText("Anomaly service is not reachable or not ready. Try again shortly.")).toBeInTheDocument();
    expect(screen.getByText("Request ID: req-503")).toBeInTheDocument();
  });

  it("shows the degraded state when a list fetch has a network error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderInbox();
    expect(await screen.findByText("Anomaly service is not reachable or not ready. Try again shortly.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.getByText(/^Request ID: /)).not.toHaveTextContent("unavailable");
  });

  it("shows the degraded state in meter detail when the proxy returns 502", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(mockResponse({ items: [firstMeter], model_version: "anomaly-v1" } satisfies AnomalyList))
      .mockResolvedValueOnce(new Response("Bad Gateway", { status: 502, statusText: "Bad Gateway", headers: { "X-Request-ID": "proxy-502" } })));
    renderInbox();
    expect(await screen.findByText("Anomaly service is not reachable or not ready. Try again shortly.")).toBeInTheDocument();
    expect(screen.getByText("Request ID: proxy-502")).toBeInTheDocument();
  });

  it("keeps an API 500 envelope message in the normal error view", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse({
      code: "internal_error", message: "Scoring store failed", request_id: "api-500",
    }, 500, "api-500")));
    renderInbox();
    expect(await screen.findByText("Scoring store failed")).toBeInTheDocument();
    expect(screen.getByText("Request ID: api-500")).toBeInTheDocument();
    expect(screen.queryByText("Anomaly service is not reachable or not ready. Try again shortly.")).not.toBeInTheDocument();
  });

  it("asks for confirmation before posting and prevents a second submit while saving", async () => {
    const user = userEvent.setup();
    let resolvePost: ((response: Response) => void) | undefined;
    let postCount = 0;
    const listPayload: AnomalyList = { items: [firstMeter], model_version: "anomaly-v1" };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(mockResponse(listPayload))
      .mockResolvedValueOnce(mockResponse(detail))
      .mockImplementationOnce(() => {
        postCount += 1;
        return new Promise<Response>((resolve) => { resolvePost = resolve; });
      }).mockImplementation((input: RequestInfo | URL) => {
        const path = String(input);
        return Promise.resolve(path.includes("?") ? mockResponse(listPayload) : mockResponse(detail));
      });
    vi.stubGlobal("fetch", fetchMock);
    renderInbox();

    await screen.findByRole("heading", { name: "M000001" });
    await user.type(screen.getByLabelText("Inspector"), "Ravi");
    await user.click(screen.getByRole("button", { name: "Confirmed" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Record CONFIRMED for M000001? This saves one inspection label.");
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole("button", { name: "Yes, record" }));
    await waitFor(() => expect(postCount).toBe(1));
    expect(await screen.findByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel" })).toBeDisabled();

    resolvePost?.(mockResponse({ inspection_id: "FB-123", status: "created" }, 201));
    expect(await screen.findByText("Saved (FB-123)")).toBeInTheDocument();
    expect(postCount).toBe(1);
  });

  it("renders persisted inspection feedback returned by meter detail", async () => {
    const detailWithFeedback: AnomalyDetail = {
      ...detail,
      feedback_history: [
        {
          inspection_id: "FB-999",
          outcome: "confirmed",
          inspector: "Meera",
          inspected_on: "2024-09-30",
          notes: "Broken terminal seal verified on site",
          created_at: "2024-09-30T10:00:00Z",
        },
      ],
    };
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(mockResponse({ items: [firstMeter], model_version: "anomaly-v1" } satisfies AnomalyList))
      .mockResolvedValueOnce(mockResponse(detailWithFeedback)));
    renderInbox();

    expect(await screen.findByText("Recorded feedback")).toBeInTheDocument();
    expect(screen.getByText(/Meera/)).toBeInTheDocument();
    expect(screen.getByText("Broken terminal seal verified on site")).toBeInTheDocument();
  });
});

describe("formatTime", () => {
  it("displays a UTC timestamp in Asia/Kolkata", () => {
    expect(formatTime("2024-01-01T00:00:00Z")).toContain("5:30");
  });
});
