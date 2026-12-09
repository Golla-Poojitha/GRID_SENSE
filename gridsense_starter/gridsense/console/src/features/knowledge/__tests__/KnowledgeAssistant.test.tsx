import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import KnowledgeAssistant from "../KnowledgeAssistant";

function json(payload: unknown, status = 200, requestId = "req-1"): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-ID": requestId },
  });
}

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const fullSkills = {
  role: "admin",
  skills: [
    { id: "knowledge_qa", label: "Knowledge Q&A", description: "Ask grounded SOP questions", mode: "read_only" },
    { id: "knowledge_documents", label: "Document Corpus", description: "Inspect indexed documents", mode: "read_only" },
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("KnowledgeAssistant", () => {
  it("loads role skills and chat history and renders permitted tabs", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/skills")) return json(fullSkills);
      if (url.endsWith("/api/v1/chat/history")) return json({ messages: [] });
      return json({});
    });

    renderWithQuery(<KnowledgeAssistant />);

    expect(screen.getByRole("heading", { name: /Knowledge & Agentic/i })).toBeInTheDocument();
    expect(await screen.findByRole("tab", { name: /Document corpus/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Agentic chat/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Knowledge Q&A · read only/i })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /Document Corpus · read only/i })).toHaveAttribute("aria-pressed", "true");
  });

  it("sends a chat message and renders the assistant reply", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/skills")) return json(fullSkills);
      if (url.endsWith("/api/v1/chat/history")) return json({ messages: [] });
      if (url.endsWith("/api/v1/chat") && init?.method === "POST") {
        return json({
          messages: [
            { id: "m1", role: "user", content: "What does SOP-02 require?", source: "user", created_at: "2024-09-30T10:00:00Z" },
            { id: "m2", role: "assistant", content: "Confirm the trip on the monitoring screen [C1].", source: "knowledge", created_at: "2024-09-30T10:00:01Z" },
          ],
        });
      }
      return json({});
    });

    renderWithQuery(<KnowledgeAssistant />);

    const composer = await screen.findByRole("textbox");
    await user.type(composer, "What does SOP-02 require?");
    await user.click(screen.getByRole("button", { name: /Send/i }));

    expect(await screen.findByText(/Confirm the trip on the monitoring screen/i)).toBeInTheDocument();
    expect(screen.getByText(/GridSense knowledge base/i)).toBeInTheDocument();
  });

  it("displays an error alert when skills fail to load on 401", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/skills")) {
        return json({ code: "unauthorized", message: "Missing or invalid bearer token", request_id: "req-auth-401" }, 401, "req-auth-401");
      }
      if (url.endsWith("/api/v1/chat/history")) return json({ messages: [] });
      return json({});
    });

    renderWithQuery(<KnowledgeAssistant />);

    expect(await screen.findByText(/Could not load Agentic skills/i)).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Document corpus/i })).not.toBeInTheDocument();
  });

  it("lists current and superseded documents in the Document corpus tab", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/skills")) return json(fullSkills);
      if (url.endsWith("/api/v1/chat/history")) return json({ messages: [] });
      if (url.endsWith("/api/v1/documents")) {
        return json({
          items: [
            { doc_id: "SOP-02", title: "Feeder Trip Response", version: "2.0", effective: "2024-06-01", status: "current", chunk_count: 5 },
            { doc_id: "SOP-02", title: "Feeder Trip Response", version: "1.0", effective: "2023-01-01", status: "superseded", chunk_count: 4 },
          ],
        });
      }
      return json({});
    });

    renderWithQuery(<KnowledgeAssistant />);
    const docsTab = await screen.findByRole("tab", { name: /Document corpus/i });
    await user.click(docsTab);

    await waitFor(() => {
      expect(screen.getByText(/v2.0/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/v1.0/i)).toBeInTheDocument();
    expect(screen.getByText(/^superseded$/i)).toBeInTheDocument();
  });
});
