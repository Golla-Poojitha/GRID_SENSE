import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPost, getApiToken, type ApiError } from "../../api/client";
import type { Answer, ChatExchange, ChatHistory, DocCreateInput, DocItem, DocList, ModelReport, SkillCatalog, StreamEvent } from "./types";

const TOKEN_KEY = "gridsense.access_token";

export function askKnowledge(
  question: string,
  filters: Record<string, unknown> = {},
): Promise<Answer> {
  return apiPost<Answer>("/api/v1/ask", { question, filters });
}

export function fetchDocuments(): Promise<DocList> {
  return apiGet<DocList>("/api/v1/documents");
}

export function fetchSkills(): Promise<SkillCatalog> {
  return apiGet<SkillCatalog>("/api/v1/skills");
}

export function fetchModelReport(): Promise<ModelReport> {
  return apiGet<ModelReport>("/api/v1/reports/models");
}

export function fetchChatHistory(): Promise<ChatHistory> {
  return apiGet<ChatHistory>("/api/v1/chat/history");
}

export function sendChatMessage(message: string, active_skills: string[] = []): Promise<ChatExchange> {
  return apiPost<ChatExchange>("/api/v1/chat", { message, active_skills });
}

export function saveSkillExchange(skill_id: string, user_message: string, assistant_message: string): Promise<ChatExchange> {
  return apiPost<ChatExchange>("/api/v1/chat/events", { skill_id, user_message, assistant_message });
}

export function deleteChatHistory(): Promise<void> {
  return apiDelete<void>("/api/v1/chat/history");
}

export function ingestDocument(payload: DocCreateInput): Promise<DocItem> {
  return apiPost<DocItem>("/api/v1/documents", payload);
}

export function useDocumentsQuery(enabled = true) {
  return useQuery<DocList, ApiError>({
    queryKey: ["knowledge", "documents"],
    queryFn: fetchDocuments,
    staleTime: 60_000,
    retry: false,
    enabled,
  });
}

export function useIngestDocumentMutation() {
  const queryClient = useQueryClient();
  return useMutation<DocItem, ApiError, DocCreateInput>({
    mutationFn: ingestDocument,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge", "documents"] });
    },
  });
}

/**
 * Authenticated SSE stream reader using fetch + ReadableStream.
 * Sends the Bearer JWT in the Authorization header (never in the URL query string).
 */
export async function streamKnowledgeAnswer(
  question: string,
  docType: string,
  onEvent: (evt: StreamEvent) => void,
  signal: AbortSignal,
): Promise<Answer> {
  const params = new URLSearchParams({ question });
  if (docType) params.set("doc_type", docType);

  const reqId =
    globalThis.crypto?.randomUUID?.() ??
    `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const headers = new Headers({
    Accept: "text/event-stream",
    "X-Request-ID": reqId,
  });
  const token = getApiToken() ?? window.sessionStorage.getItem(TOKEN_KEY);
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response: Response;
  try {
    response = await fetch(`/api/v1/ask/stream?${params.toString()}`, {
      method: "GET",
      headers,
      signal,
    });
  } catch (err) {
    if (signal.aborted) {
      throw err;
    }
    throw {
      name: "ApiError",
      status: 0,
      code: "service_unavailable",
      message: "Knowledge service is not reachable or not ready. Try again shortly.",
      requestId: reqId,
    } satisfies ApiError;
  }

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as
      | { code?: string; message?: string; request_id?: string }
      | null;
    throw {
      name: "ApiError",
      status: response.status,
      code: payload?.code ?? "http_error",
      message: payload?.message ?? (response.statusText || "Request failed"),
      requestId: payload?.request_id ?? response.headers.get("X-Request-ID") ?? reqId,
    } satisfies ApiError;
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw {
      name: "ApiError",
      status: 500,
      code: "stream_error",
      message: "Browser could not read SSE stream.",
      requestId: response.headers.get("X-Request-ID") ?? reqId,
    } satisfies ApiError;
  }

  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let finalAnswer: Answer | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      let eventName = "message";
      let dataLine = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
      }
      if (!dataLine) continue;
      const parsed: unknown = JSON.parse(dataLine);
      if (eventName === "status") {
        onEvent({ event: "status", data: parsed as { stage: string; refused?: boolean } });
      } else if (eventName === "token") {
        onEvent({ event: "token", data: parsed as { delta: string } });
      } else if (eventName === "done") {
        finalAnswer = parsed as Answer;
        onEvent({ event: "done", data: finalAnswer });
      }
    }
  }

  if (!finalAnswer) {
    throw {
      name: "ApiError",
      status: 502,
      code: "incomplete_stream",
      message: "Stream ended before receiving a verified answer.",
      requestId: response.headers.get("X-Request-ID") ?? reqId,
    } satisfies ApiError;
  }
  return finalAnswer;
}
