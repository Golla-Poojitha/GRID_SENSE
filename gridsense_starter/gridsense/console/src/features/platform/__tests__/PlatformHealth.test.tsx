import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import PlatformHealth from "../PlatformHealth";

function json(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-ID": "req-health-1" },
  });
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <PlatformHealth />
    </QueryClientProvider>,
  );
}

describe("PlatformHealth panel", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders pipeline runs, quarantine rates, models, and empty drift state", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/ready")) return json({ status: "ready", database: "available" });
      if (url.endsWith("/api/v1/platform/pipeline-status")) {
        return json({
          runs: [
            {
              run_id: "silver-2024-09",
              status: "succeeded",
              started: "2024-09-30T18:30:00Z",
              rows_in: 10000,
              rows_quarantined: 250,
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/platform/models")) {
        return json({
          models: [
            { name: "anomaly", champion: "v1.0.0", challenger: "candidate-abc", metric: 0.72 },
            { name: "forecast", champion: "forecast-dl-v1", challenger: null, metric: 0.048 },
          ],
        });
      }
      if (url.endsWith("/api/v1/platform/drift")) {
        return json({ items: [] });
      }
      return json({});
    }));

    renderPanel();

    expect(await screen.findByText("Operational")).toBeInTheDocument();
    expect(await screen.findByText("silver-2024-09")).toBeInTheDocument();
    expect(screen.getByText("2.50%")).toBeInTheDocument();
    expect(screen.getByText("97.50%")).toBeInTheDocument();
    expect(screen.getByText("forecast-dl-v1")).toBeInTheDocument();
    expect(screen.getByText(/No drift measurements reported yet/i)).toBeInTheDocument();
  });

  it("renders 403 error with request ID and degraded banner on 503", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/ready")) {
        return json({ code: "database_unavailable", message: "Database is not ready", request_id: "req-ready-503" }, 503);
      }
      return json({ code: "forbidden", message: "Admin required", request_id: "req-403-xyz" }, 403);
    }));

    renderPanel();

    expect(await screen.findByText(/Degraded mode:/i)).toBeInTheDocument();
    expect(await screen.findAllByText(/admin role required/i)).not.toHaveLength(0);
    expect(screen.getAllByText("req-403-xyz")).not.toHaveLength(0);
  });

  it("refetches all platform queries and updates the UI when Refresh is clicked", async () => {
    let runCount = 1;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/ready")) return json({ status: "ready", database: "available" });
      if (url.endsWith("/api/v1/platform/pipeline-status")) {
        return json({
          runs: Array.from({ length: runCount }, (_, index) => ({
            run_id: `silver-run-${index + 1}`,
            status: "succeeded",
            started: "2024-09-30T18:30:00Z",
            rows_in: 1000,
            rows_quarantined: 10,
          })),
        });
      }
      if (url.endsWith("/api/v1/platform/models")) return json({ models: [] });
      if (url.endsWith("/api/v1/platform/drift")) return json({ items: [] });
      return json({});
    }));

    const { default: userEvent } = await import("@testing-library/user-event");
    renderPanel();
    expect(await screen.findByText("silver-run-1")).toBeInTheDocument();

    runCount = 2;
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("silver-run-2")).toBeInTheDocument();
  });
});
