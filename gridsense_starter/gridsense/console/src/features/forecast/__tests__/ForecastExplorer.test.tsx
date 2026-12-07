import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import ForecastExplorer from "../ForecastExplorer";
import { formatIstDateTime, formatKw, formatSkillPct } from "../format";
import type { AccuracyOut, ForecastOut, ForecastSummaryOut } from "../types";

function mockResponse<T>(payload: T, status = 200, requestId = "req-fc-1"): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-ID": requestId },
  });
}

function renderExplorer(initialUrl = "/forecast") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialUrl]}>
        <ForecastExplorer />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleSummary: ForecastSummaryOut = {
  model_version: "forecast-gru-v1",
  as_of: "2024-09-30T18:30:00Z",
  is_stale: false,
  items: [
    {
      feeder_id: "F01",
      peak_kw: 61.5,
      peak_ts: "2024-10-01T13:30:00Z",
      energy_kwh: 980.0,
      rated_kw: 88.0,
      peak_utilization_pct: 69.89,
    },
    {
      feeder_id: "F06",
      peak_kw: 64.0,
      peak_ts: "2024-10-01T14:30:00Z",
      energy_kwh: 720.0,
      rated_kw: 71.0,
      peak_utilization_pct: 90.14,
    },
  ],
};

const sampleForecast: ForecastOut = {
  feeder_id: "F01",
  model_version: "forecast-gru-v1",
  as_of: "2024-09-30T18:30:00Z",
  is_stale: false,
  points: [
    { target_ts: "2024-09-30T18:30:00Z", predicted_kw: 38.2, actual_kw: 37.9, p10_kw: 34.0, p90_kw: 42.5 },
    { target_ts: "2024-10-01T13:30:00Z", predicted_kw: 61.5, actual_kw: null, p10_kw: 56.0, p90_kw: 67.0 },
  ],
  actuals: [
    { target_ts: "2024-09-30T16:30:00Z", actual_kw: 36.5 },
    { target_ts: "2024-09-30T17:30:00Z", actual_kw: 37.2 },
  ],
};

const sampleAccuracy: AccuracyOut = {
  feeder_id: "F01",
  window: "30d",
  wape: 0.043,
  rmse: 2.9,
  mae: 2.1,
  model_version: "forecast-gru-v1",
  baselines: {
    ridge: { wape: 0.051, mae: 2.5, rmse: 3.4 },
    naive_last_week: { wape: 0.072, mae: 3.5, rmse: 4.9 },
  },
  slices: {
    weekday: { wape: 0.04, mae: 1.9 },
    holiday: { wape: 0.14, mae: 5.2 },
  },
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("ForecastExplorer", () => {
  it("renders forecast chart metadata, summary table, baseline comparison, and model version", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/summary")) return Promise.resolve(mockResponse(sampleSummary));
        if (url.includes("/accuracy")) return Promise.resolve(mockResponse(sampleAccuracy));
        return Promise.resolve(mockResponse(sampleForecast));
      }),
    );

    renderExplorer();

    expect(await screen.findByRole("heading", { name: "F01 · Actual vs. Forecast" })).toBeInTheDocument();
    expect(screen.getAllByText("forecast-gru-v1").length).toBeGreaterThan(0);
    expect(screen.getByText(/Peak 61.5 kW/)).toBeInTheDocument();
    expect(screen.getByText("Regularized Ridge")).toBeInTheDocument();
    expect(screen.getByText("Same-hour last week")).toBeInTheDocument();
    expect(screen.getByText("90.1%")).toBeInTheDocument();
  });

  it("switches feeder when clicking a row in Feeder Peak & Energy table", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/summary")) return Promise.resolve(mockResponse(sampleSummary));
      if (url.includes("/accuracy")) {
        const fid = url.includes("F06") ? "F06" : "F01";
        return Promise.resolve(mockResponse({ ...sampleAccuracy, feeder_id: fid }));
      }
      const fid = url.includes("F06") ? "F06" : "F01";
      return Promise.resolve(mockResponse({ ...sampleForecast, feeder_id: fid }));
    });
    vi.stubGlobal("fetch", fetchMock);

    renderExplorer();
    await screen.findByRole("heading", { name: "F01 · Actual vs. Forecast" });

    await user.click(screen.getByRole("button", { name: "Select feeder F06" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "F06 · Actual vs. Forecast" })).toBeInTheDocument(),
    );
  });

  it("reloads the chart history when the accuracy window changes", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/summary")) return Promise.resolve(mockResponse(sampleSummary));
      if (url.includes("/accuracy")) return Promise.resolve(mockResponse(sampleAccuracy));
      return Promise.resolve(mockResponse(sampleForecast));
    });
    vi.stubGlobal("fetch", fetchMock);

    renderExplorer();
    await screen.findByRole("heading", { name: "F01 · Actual vs. Forecast" });
    await user.selectOptions(screen.getByLabelText("Accuracy window"), "7d");

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([input]) => String(input).includes("history_window=7d"))).toBe(true),
    );
  });

  it("shows degraded banner with request id on 503", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        mockResponse(
          { code: "service_not_ready", message: "missing model", request_id: "fc-503" },
          503,
          "fc-503",
        ),
      ),
    );
    renderExplorer();
    expect(
      (await screen.findAllByText("Forecast service is not reachable or not ready. Try again shortly.")).length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("Request ID: fc-503").length).toBeGreaterThan(0);
  });

  it("shows role/auth messages for 401 and 403 and stale badge when stale", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        mockResponse({ code: "unauthorized", message: "Missing token", request_id: "fc-401" }, 401, "fc-401"),
      ),
    );
    renderExplorer();
    expect((await screen.findAllByText("Please log in")).length).toBeGreaterThan(0);

    cleanup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        mockResponse({ code: "forbidden", message: "Forbidden", request_id: "fc-403" }, 403, "fc-403"),
      ),
    );
    renderExplorer();
    expect((await screen.findAllByText("Your role cannot see this")).length).toBeGreaterThan(0);

    cleanup();
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/summary")) return Promise.resolve(mockResponse({ ...sampleSummary, is_stale: true }));
        if (url.includes("/accuracy")) return Promise.resolve(mockResponse(sampleAccuracy));
        return Promise.resolve(mockResponse({ ...sampleForecast, is_stale: true, points: [] }));
      }),
    );
    renderExplorer();
    expect(await screen.findByText("Stale relative to data as-of")).toBeInTheDocument();
    expect(await screen.findByText("No hourly forecast points available for this feeder.")).toBeInTheDocument();
  });
});

describe("forecast formatters", () => {
  it("converts UTC ISO timestamp to Asia/Kolkata (+05:30)", () => {
    expect(formatIstDateTime("2024-09-30T18:30:00Z")).toContain("00:00");
    expect(formatIstDateTime("2024-09-30T18:30:00Z")).toContain("Oct");
  });

  it("formats kW and positive skill percentage cleanly", () => {
    expect(formatKw(42.34)).toBe("42.3 kW");
    expect(formatKw(null)).toBe("—");
    expect(formatSkillPct(2.1, 3.5)).toBe("+40.0%");
  });
});
