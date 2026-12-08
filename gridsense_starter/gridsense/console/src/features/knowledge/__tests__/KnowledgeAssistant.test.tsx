import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import KnowledgeAssistant from "../KnowledgeAssistant";

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("KnowledgeAssistant", () => {
  it("renders empty state with example questions and opens citation drawer on click", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          answer: "Confirm the trip on the monitoring screen and check for safety hazards [C1].",
          refused: false,
          reason: "",
          index_version: "knowledge-idx-v1",
          prompt_version: "rag-prompt-v1.0",
          model: "llama-3.3-70b-versatile",
          citations: [
            {
              document: "SOP-02 Feeder Trip Response (v2.0)",
              doc_id: "SOP-02",
              version: "2.0",
              status: "current",
              section: "2. Immediate actions",
              page: 1,
              score: 6.42,
              snippet: "2.1 Confirm the trip on the monitoring screen and note the protection relay indication.",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json", "X-Request-ID": "req-1" } },
      ),
    );

    renderWithQuery(<KnowledgeAssistant />);
    expect(screen.getByText(/Ask a technical or regulatory question/i)).toBeInTheDocument();

    // Switch off SSE to exercise POST /api/v1/ask path cleanly
    await user.click(screen.getByLabelText(/Stream \(SSE\)/i));
    await user.type(
      screen.getByLabelText(/Technical question/i),
      "What immediate actions does the feeder trip response procedure require?",
    );
    await user.click(screen.getByRole("button", { name: /^Ask$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Confirm the trip on the monitoring screen/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Grounded & Cited/i)).toBeInTheDocument();

    // Click citation chip -> opens source drawer with exact snippet and page
    await user.click(screen.getByRole("button", { name: /SOP-02/i }));
    expect(screen.getByRole("region", { name: /Citation source details/i })).toBeInTheDocument();
    expect(screen.getByText(/Page 1/i)).toBeInTheDocument();
    expect(screen.getByText(/note the protection relay indication/i)).toBeInTheDocument();

    // Feedback requires confirmation before recording
    await user.click(screen.getByRole("button", { name: /^Helpful$/i }));
    expect(screen.getByRole("alertdialog", { name: /Confirm feedback/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Confirm$/i }));
    expect(screen.getByText(/Feedback recorded/i)).toBeInTheDocument();
  });

  it("renders a distinct refusal state with zero citations when out of scope", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          answer: "I cannot find sufficient evidence in the current GridSense procedures.",
          refused: true,
          reason: "Question appears outside the scope of the current GridSense corpus.",
          index_version: "knowledge-idx-v1",
          citations: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json", "X-Request-ID": "req-2" } },
      ),
    );

    renderWithQuery(<KnowledgeAssistant />);
    await user.click(screen.getByLabelText(/Stream \(SSE\)/i));
    await user.type(screen.getByLabelText(/Technical question/i), "Who will win the election?");
    await user.click(screen.getByRole("button", { name: /^Ask$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Refused · Insufficient Evidence/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/outside the scope/i)).toBeInTheDocument();
    expect(screen.queryByText(/Sources \(/i)).not.toBeInTheDocument();
  });

  it("displays readable error message and request ID on 401/503 failures", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          code: "unauthorized",
          message: "Missing or invalid bearer token",
          request_id: "req-auth-401",
        }),
        { status: 401, headers: { "Content-Type": "application/json", "X-Request-ID": "req-auth-401" } },
      ),
    );

    renderWithQuery(<KnowledgeAssistant />);
    await user.click(screen.getByLabelText(/Stream \(SSE\)/i));
    await user.type(screen.getByLabelText(/Technical question/i), "What is SOP-02?");
    await user.click(screen.getByRole("button", { name: /^Ask$/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(screen.getByText(/Sign in required/i)).toBeInTheDocument();
    expect(screen.getByText(/req-auth-401/i)).toBeInTheDocument();
  });

  it("lists current and superseded documents in the Document Corpus tab", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          items: [
            {
              doc_id: "SOP-02",
              title: "Feeder Trip Response",
              version: "2.0",
              effective: "2024-06-01",
              status: "current",
              chunk_count: 5,
            },
            {
              doc_id: "SOP-02",
              title: "Feeder Trip Response",
              version: "1.0",
              effective: "2023-01-01",
              status: "superseded",
              chunk_count: 4,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json", "X-Request-ID": "req-docs" } },
      ),
    );

    renderWithQuery(<KnowledgeAssistant />);
    await user.click(screen.getByRole("tab", { name: /Document Corpus/i }));

    await waitFor(() => {
      expect(screen.getByText(/v2.0/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/v1.0/i)).toBeInTheDocument();
    expect(screen.getByText(/^superseded$/i)).toBeInTheDocument();
  });
});
