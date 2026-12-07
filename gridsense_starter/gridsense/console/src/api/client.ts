// TEMPORARY - owned by Platform (Member A), replace with the real shell client.
export type ApiError = {
  name: "ApiError";
  status: number;
  code: string;
  message: string;
  requestId: string;
};

type ApiErrorEnvelope = { code: string; message: string; request_id: string };
const unavailableMessage = "Anomaly service is not reachable or not ready. Try again shortly.";

let bearerToken: string | null = null;

export function setApiToken(token: string | null): void {
  bearerToken = token;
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

async function request<T>(path: string, method: "GET" | "POST", body?: unknown,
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
      message: unavailableMessage,
      requestId: id,
    } satisfies ApiError;
  }
  const responseId = response.headers.get("X-Request-ID") ?? id;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const envelope = isApiErrorEnvelope(payload) ? payload : null;
    if ([502, 503, 504].includes(response.status) || (response.status === 500 && !envelope)) {
      throw {
        name: "ApiError",
        status: response.status,
        code: "service_unavailable",
        message: unavailableMessage,
        requestId: envelope?.request_id ?? responseId,
      } satisfies ApiError;
    }
    const error: ApiError = {
      name: "ApiError",
      status: response.status,
      code: envelope?.code ?? "http_error",
      message: (envelope?.message ?? response.statusText) || "Request failed",
      requestId: envelope?.request_id ?? responseId,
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
