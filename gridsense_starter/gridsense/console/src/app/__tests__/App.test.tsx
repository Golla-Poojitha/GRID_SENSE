import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { setApiToken } from "../../api/client";

const accessToken = "test.jwt.token";
const currentUser = { username: "new.operator", role: "operator", role_name: "operator", permissions: ["forecast:read", "anomaly:read", "anomaly:feedback"] };

function json(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
}

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter><App /></MemoryRouter></QueryClientProvider>);
}

describe("Platform auth shell", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    window.sessionStorage.clear();
    setApiToken(null);
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/register")) return json({ access_token: accessToken, token_type: "bearer", expires_in: 3600, role: "operator", role_name: "operator" }, 201);
      if (url.endsWith("/api/v1/auth/me")) return json(currentUser);
      if (url.endsWith("/ready")) return json({ status: "ready", database: "available" });
      if (url.includes("/api/v1/runs")) return json({ items: [{ run_id: "run-1", status: "pending_approval" }] });
      if (url.includes("/api/v1/anomalies") || url.includes("/api/v1/forecast")) {
        return json({ code: "service_not_ready", message: "Missing dependency: champion model", request_id: "test-request" }, 503);
      }
      return json({});
    }));
  });

  it("exposes Platform Health navigation and shows approval queue and system health on Overview", async () => {
    renderApp();
    expect(screen.getByRole("link", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Forecast" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Anomalies" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Platform Health" })).toBeInTheDocument();

    expect(await screen.findByText("Runs awaiting approval")).toBeInTheDocument();
    expect(await screen.findByText("System health")).toBeInTheDocument();
  });

  it("signs up an operator and restores the JWT session after a remount", async () => {
    const firstMount = renderApp();
    fireEvent.click(screen.getByRole("button", { name: "New user? Sign up" }));
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "new.operator" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "new-operator-password" } });
    fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "new-operator-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText("new.operator · Operator")).toBeInTheDocument();
    expect(window.sessionStorage.getItem("gridsense.access_token")).toBe(accessToken);
    firstMount.unmount();

    renderApp();
    expect(await screen.findByText("new.operator · Operator")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(window.sessionStorage.getItem("gridsense.access_token")).toBeNull());
  });
});
