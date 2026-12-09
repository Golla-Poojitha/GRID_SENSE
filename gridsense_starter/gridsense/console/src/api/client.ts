// TEMPORARY - owned by Platform (Member A), replace with the real shell client.
export type ApiError = {
  name: "ApiError";
  status: number;
  code: string;
  message: string;
  requestId: string;
};

type ApiErrorEnvelope = { code: string; message: string; request_id: string };

function unavailableMessageFor(path: string): string {
  if (path.startsWith("/api/v1/anomalies")) return "Anomaly service is not reachable or not ready. Try again shortly.";
  if (path.startsWith("/api/v1/forecast")) return "Forecast service is not reachable or not ready. Try again shortly.";
  if (path.startsWith("/api/v1/ask") || path.startsWith("/api/v1/documents") || path.startsWith("/api/v1/chat") || path.startsWith("/api/v1/skills")) {
    return "Knowledge service is not reachable or not ready. Try again shortly.";
  }
  if (path.startsWith("/api/v1/triage") || path.startsWith("/api/v1/runs") || path.startsWith("/api/v1/briefing") || path.startsWith("/api/v1/complaints")) {
    return "Operations Agent service is not reachable or not ready. Try again shortly.";
  }
  return "GridSense service is not reachable or not ready. Try again shortly.";
}

let bearerToken: string | null = null;

export function setApiToken(token: string | null): void {
  bearerToken = token;
}

export function getApiToken(): string | null {
  return bearerToken;
}

function requestId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function isApiErrorEnvelope(value: unknown): value is ApiErrorEnvelope {
  if (!value || typeof value !== "object") return false;
  const envelope = value as Record<string, unknown>;
  return typeof envelope.code === "string"
    && typeof envelope.message === "string"
    && typeof envelope.request_id === "string";
}

async function request<T>(path: string, method: "GET" | "POST" | "DELETE", body?: unknown,
  extraHeaders?: HeadersInit): Promise<T> {
  const id = requestId();
  const headers = new Headers(extraHeaders);
  headers.set("Accept", "application/json");
  headers.set("X-Request-ID", id);
  if (bearerToken) headers.set("Authorization", `Bearer ${bearerToken}`);
  if (body !== undefined) headers.set("Content-Type", "application/json");

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw {
      name: "ApiError",
      status: 0,
      code: "service_unavailable",
      message: unavailableMessageFor(path),
      requestId: id,
    } satisfies ApiError;
  }
  const responseId = response.headers.get("X-Request-ID") ?? id;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const envelope = isApiErrorEnvelope(payload) ? payload : null;
    if ([502, 504].includes(response.status)
      || ([500, 503].includes(response.status) && !envelope)) {
      throw {
        name: "ApiError",
        status: response.status,
        code: "service_unavailable",
        message: unavailableMessageFor(path),
        requestId: envelope?.request_id ?? responseId,
      } satisfies ApiError;
    }
    let errorCode = envelope?.code ?? "http_error";
    let errorMessage = (envelope?.message ?? response.statusText) || "Request failed";
    let errorRequestId = envelope?.request_id ?? responseId;
    if (path.startsWith("/api/v1/anomalies") && response.status === 503
      && envelope?.code === "service_not_ready" && !errorMessage.startsWith("Missing dependency:")) {
      try {
        const readiness = await fetch("/anomaly-ready", {
          headers: { Accept: "application/json", "X-Request-ID": id },
        });
        const statusPayload: unknown = await readiness.json();
        if (isApiErrorEnvelope(statusPayload) && statusPayload.message.startsWith("Missing dependency:")) {
          errorCode = "upstream_not_ready";
          errorMessage = statusPayload.message;
          errorRequestId = statusPayload.request_id || errorRequestId;
        }
      } catch {
        // Keep the original service error if the readiness detail endpoint is unavailable.
      }
    }
    const error: ApiError = {
      name: "ApiError",
      status: response.status,
      code: errorCode === "service_not_ready" && errorMessage.startsWith("Missing dependency:")
        ? "upstream_not_ready"
        : errorCode,
      message: errorMessage,
      requestId: errorRequestId,
    };
    throw error;
  }
  return payload as T;
}

export function apiGet<T>(path: string): Promise<T> {
  return request<T>(path, "GET");
}

export function apiPost<T>(path: string, body: unknown, headers?: HeadersInit): Promise<T> {
  return request<T>(path, "POST", body, headers);
}

export function apiDelete<T>(path: string): Promise<T> {
  return request<T>(path, "DELETE");
}

export async function apiUpload<T>(path: string, file: File): Promise<T> {
  const id = requestId();
  const headers = new Headers({ Accept: "application/json", "X-Request-ID": id });
  if (bearerToken) headers.set("Authorization", `Bearer ${bearerToken}`);
  const form = new FormData();
  form.append("file", file);
  let response: Response;
  try {
    response = await fetch(path, { method: "POST", headers, body: form });
  } catch {
    throw {
      name: "ApiError",
      status: 0,
      code: "service_unavailable",
      message: unavailableMessageFor(path),
      requestId: id,
    } satisfies ApiError;
  }
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const envelope = isApiErrorEnvelope(payload) ? payload : null;
    throw { name: "ApiError", status: response.status, code: envelope?.code ?? "http_error",
      message: envelope?.message ?? response.statusText, requestId: envelope?.request_id ?? id } satisfies ApiError;
  }
  return payload as T;
}
