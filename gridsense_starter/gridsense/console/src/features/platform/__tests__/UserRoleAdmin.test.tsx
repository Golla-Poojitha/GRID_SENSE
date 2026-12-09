import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import UserRoleAdmin from "../UserRoleAdmin";

function json(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-ID": "req-role-1" },
  });
}

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("UserRoleAdmin", () => {
  it("shows human-readable permissions without built-in text and lets admin delete custom roles", async () => {
    let roles = [
      { name: "operator", base_role: "operator", permissions: ["forecast:read", "knowledge:ask"], is_builtin: true },
      { name: "forecast_reader", base_role: "planner", permissions: ["forecast:read"], is_builtin: false },
    ];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/platform/roles") && (!init?.method || init.method === "GET")) {
        return json({ roles, available_permissions: ["forecast:read", "knowledge:ask"] });
      }
      if (url.endsWith("/api/v1/platform/roles/forecast_reader") && init?.method === "DELETE") {
        roles = roles.filter((r) => r.name !== "forecast_reader");
        return json({ name: "forecast_reader", deleted: true });
      }
      if (url.endsWith("/api/v1/platform/users")) {
        return json({ users: [{ username: "admin-1", role_name: "admin", role: "admin", is_active: true, created_at: "2024-09-30T00:00:00Z" }] });
      }
      return json({});
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<UserRoleAdmin canManageUsers />);

    expect((await screen.findAllByText("Forecast Reader")).length).toBeGreaterThan(0);
    expect(screen.queryByText(/built-in/i)).not.toBeInTheDocument();
    expect(screen.queryByText("knowledge:ask")).not.toBeInTheDocument();
    expect(screen.getAllByText(/View demand forecasts/i).length).toBeGreaterThan(0);

    const deleteButtons = screen.getAllByRole("button", { name: "Delete role" });
    expect(deleteButtons).toHaveLength(1);
    await userEvent.click(deleteButtons[0]);
    const dialog = screen.getByRole("alertdialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Confirm delete" }));

    await waitFor(() => expect(fetchMock.mock.calls.some(([u, init]) => String(u).endsWith("/api/v1/platform/roles/forecast_reader") && init?.method === "DELETE")).toBe(true));
    expect(await screen.findByText(/Deleted role Forecast Reader/i)).toBeInTheDocument();
  });

  it("shows only own role and status for non-admin users without fetching admin lists", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(
      <UserRoleAdmin
        canManageUsers={false}
        currentUser={{ username: "op-1", role: "operator", role_name: "operator", permissions: ["forecast:read", "knowledge:ask"] }}
      />,
    );

    expect(screen.getByRole("heading", { name: /My role & status/i })).toBeInTheDocument();
    expect(screen.getByText("op-1")).toBeInTheDocument();
    expect(screen.getByText(/Status: Active/i)).toBeInTheDocument();
    expect(screen.getByText(/View demand forecasts, Ask knowledge assistant/i)).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
