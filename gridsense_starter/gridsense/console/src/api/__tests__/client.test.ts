import { afterEach, describe, expect, it, vi } from "vitest";
import { apiGet } from "../client";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("API transport failures", () => {
  it("normalizes a fetch network error as service_unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(apiGet("/api/v1/anomalies")).rejects.toMatchObject({
      code: "service_unavailable",
      message: "Anomaly service is not reachable or not ready. Try again shortly.",
      status: 0,
    });
  });

  it.each([502, 503, 504])("normalizes HTTP %i as service_unavailable", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("proxy error", { status })));
    await expect(apiGet("/api/v1/anomalies")).rejects.toMatchObject({
      code: "service_unavailable",
      status,
    });
  });

  it("normalizes a 500 without the API error envelope as service_unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Internal Server Error", { status: 500 })));
    await expect(apiGet("/api/v1/anomalies")).rejects.toMatchObject({
      code: "service_unavailable",
      status: 500,
    });
  });

  it("preserves a 500 API error envelope and its message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      code: "internal_error", message: "Scoring store failed", request_id: "api-500",
    }), { status: 500, headers: { "Content-Type": "application/json", "X-Request-ID": "header-500" } })));
    await expect(apiGet("/api/v1/anomalies")).rejects.toMatchObject({
      code: "internal_error",
      message: "Scoring store failed",
      requestId: "api-500",
      status: 500,
    });
  });

  it("preserves the Anomaly champion readiness reason from a 503 envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      code: "service_not_ready", message: "Missing dependency: champion model", request_id: "anomaly-ready",
    }), { status: 503, headers: { "Content-Type": "application/json" } })));
    await expect(apiGet("/api/v1/anomalies")).rejects.toMatchObject({
      code: "upstream_not_ready",
      message: "Missing dependency: champion model",
      requestId: "anomaly-ready",
      status: 503,
    });
  });
});
