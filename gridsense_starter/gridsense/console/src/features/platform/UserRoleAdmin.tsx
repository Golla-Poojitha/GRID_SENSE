import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPost, type ApiError } from "../../api/client";
import "./platform.css";

type Role = { name: string; base_role: string; permissions: string[]; is_builtin: boolean; created_at?: string | null };
type RolesResponse = { roles: Role[]; available_permissions: string[] };
type ManagedUser = { username: string; role_name: string; role: string; is_active: boolean; created_at: string };
type UsersResponse = { users: ManagedUser[] };
type NewRole = { name: string; base_role: string; permissions: string[] };
type NewUser = { username: string; password: string; role_name: string };
type CurrentUser = { username: string; role: string; role_name: string; permissions: string[] };

const BASE_PERMISSIONS: Record<string, string[]> = {
  admin: ["platform:admin", "users:manage", "roles:manage", "forecast:read", "anomaly:read", "anomaly:feedback", "operations:use", "operations:approve", "knowledge:ask", "knowledge:read", "knowledge:manage", "rawdata:manage"],
  operator: ["forecast:read", "anomaly:read", "anomaly:feedback", "operations:use", "operations:approve", "knowledge:ask"],
  planner: ["forecast:read", "knowledge:ask"],
  engineer: ["knowledge:ask", "knowledge:read"],
};

const PERMISSION_LABELS: Record<string, string> = {
  "platform:admin": "Platform administration",
  "users:manage": "Manage users",
  "roles:manage": "Manage roles",
  "forecast:read": "View demand forecasts",
  "anomaly:read": "View anomaly inbox",
  "anomaly:feedback": "Record inspection feedback",
  "operations:use": "Use operations triage",
  "operations:approve": "Approve or reject triage",
  "knowledge:ask": "Ask knowledge assistant",
  "knowledge:read": "Browse document corpus",
  "knowledge:manage": "Manage document corpus",
  "rawdata:manage": "Upload and manage raw data",
};

export function formatPermissionLabel(permission: string): string {
  if (PERMISSION_LABELS[permission]) return PERMISSION_LABELS[permission];
  return permission
    .replace(/[:_]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

export function formatRoleLabel(roleName: string): string {
  return roleName
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

export default function UserRoleAdmin({
  currentUser = null,
  canManageUsers = true,
}: {
  currentUser?: CurrentUser | null;
  canManageUsers?: boolean;
}) {
  const queryClient = useQueryClient();
  const roles = useQuery({
    queryKey: ["platform-roles"],
    queryFn: () => apiGet<RolesResponse>("/api/v1/platform/roles"),
    enabled: canManageUsers,
  });
  const users = useQuery({
    queryKey: ["platform-users"],
    queryFn: () => apiGet<UsersResponse>("/api/v1/platform/users"),
    enabled: canManageUsers,
  });
  const [roleName, setRoleName] = useState("");
  const [baseRole, setBaseRole] = useState("operator");
  const [permissions, setPermissions] = useState<string[]>(BASE_PERMISSIONS.operator);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [roleNameForUser, setRoleNameForUser] = useState("operator");
  const [confirmDeleteRole, setConfirmDeleteRole] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const permissionsForBase = useMemo(() => BASE_PERMISSIONS[baseRole] ?? [], [baseRole]);
  const usersByRole = useMemo(() => {
    const grouped = new Map<string, ManagedUser[]>();
    for (const account of users.data?.users ?? []) {
      const list = grouped.get(account.role_name) ?? [];
      list.push(account);
      grouped.set(account.role_name, list);
    }
    return grouped;
  }, [users.data?.users]);
  const refresh = async () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ["platform-roles"] }),
    queryClient.invalidateQueries({ queryKey: ["platform-users"] }),
  ]);

  const createRole = useMutation({
    mutationFn: (body: NewRole) => apiPost<Role>("/api/v1/platform/roles", body),
    onSuccess: async (role) => {
      setRoleName("");
      setMessage(`Created role ${formatRoleLabel(role.name)}`);
      setError("");
      await refresh();
    },
    onError: (cause) => { setError((cause as ApiError).message); setMessage(""); },
  });
  const deleteRole = useMutation({
    mutationFn: (name: string) => apiDelete<{ name: string; deleted: boolean }>(`/api/v1/platform/roles/${encodeURIComponent(name)}`),
    onSuccess: async (result) => {
      setConfirmDeleteRole(null);
      if (roleNameForUser === result.name) setRoleNameForUser("operator");
      setMessage(`Deleted role ${formatRoleLabel(result.name)}`);
      setError("");
      await refresh();
    },
    onError: (cause) => {
      setConfirmDeleteRole(null);
      setError((cause as ApiError).message);
      setMessage("");
    },
  });
  const createUser = useMutation({
    mutationFn: (body: NewUser) => apiPost<ManagedUser>("/api/v1/platform/users", body),
    onSuccess: async (account) => {
      setUsername("");
      setPassword("");
      setMessage(`Created user ${account.username}`);
      setError("");
      await refresh();
    },
    onError: (cause) => { setError((cause as ApiError).message); setMessage(""); },
  });

  if (!canManageUsers) {
    return <main className="identity-admin">
      <header className="identity-heading">
        <span className="operations-eyebrow">Account access</span>
        <h1>My role &amp; status</h1>
        <p>You can view your own assigned role, account status, and permissions.</p>
      </header>

      <section className="identity-panel">
        <h2>Assigned role</h2>
        {currentUser ? (
          <ul>
            <li>
              <strong>{currentUser.username}</strong>{" "}
              <span>{formatRoleLabel(currentUser.role_name)} ({formatRoleLabel(currentUser.role)})</span>
              <small>Status: Active</small>
              <small>
                Permissions:{" "}
                {currentUser.permissions.length
                  ? currentUser.permissions.map(formatPermissionLabel).join(", ")
                  : "No service permissions"}
              </small>
            </li>
          </ul>
        ) : (
          <p role="status">Sign in to view your role and status.</p>
        )}
      </section>
    </main>;
  }

  function submitRole(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    createRole.mutate({ name: roleName, base_role: baseRole, permissions });
  }
  function submitUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    createUser.mutate({ username, password, role_name: roleNameForUser });
  }

  return <main className="identity-admin">
    <header className="identity-heading">
      <span className="operations-eyebrow">Platform administration</span>
      <h1>Users &amp; roles</h1>
      <p>New self-service accounts receive the Operator role. Admin-created roles can only use permissions allowed by their base role.</p>
    </header>

    {message && <p className="identity-message" role="status">{message}</p>}
    {error && <p className="identity-error" role="alert">{error}</p>}

    <div className="identity-columns">
      <section className="identity-panel">
        <h2>Create role</h2>
        <form onSubmit={submitRole} className="identity-form">
          <label>Role name<input value={roleName} onChange={(event) => setRoleName(event.target.value)}
            pattern="[a-z][a-z0-9_-]{2,31}" minLength={3} maxLength={32} placeholder="forecast_reader" required /></label>
          <label>Base role<select value={baseRole} onChange={(event) => {
            const next = event.target.value;
            setBaseRole(next);
            setPermissions(BASE_PERMISSIONS[next] ?? []);
          }}>
            {Object.keys(BASE_PERMISSIONS).map((role) => <option key={role} value={role}>{formatRoleLabel(role)}</option>)}
          </select></label>
          <fieldset>
            <legend>Permissions</legend>
            {permissionsForBase.map((permission) => <label className="identity-checkbox" key={permission}>
              <input type="checkbox" checked={permissions.includes(permission)} onChange={(event) => {
                setPermissions((current) => event.target.checked
                  ? [...current, permission]
                  : current.filter((item) => item !== permission));
              }} />{formatPermissionLabel(permission)}
            </label>)}
            {!permissionsForBase.length && <small>This base role has no service permissions.</small>}
          </fieldset>
          <button type="submit" disabled={createRole.isPending}>{createRole.isPending ? "Creating…" : "Create role"}</button>
        </form>
      </section>

      <section className="identity-panel">
        <h2>Create user</h2>
        <form onSubmit={submitUser} className="identity-form">
          <label>Username<input autoComplete="off" value={username} onChange={(event) => setUsername(event.target.value)}
            minLength={3} maxLength={64} required /></label>
          <label>Initial password<input type="password" autoComplete="new-password" value={password}
            onChange={(event) => setPassword(event.target.value)} minLength={12} maxLength={256} required /></label>
          <label>Role<select value={roleNameForUser} onChange={(event) => setRoleNameForUser(event.target.value)}>
            {(roles.data?.roles ?? []).map((role) => <option key={role.name} value={role.name}>{formatRoleLabel(role.name)}</option>)}
          </select></label>
          <button type="submit" disabled={createUser.isPending || !roles.data?.roles.length}>
            {createUser.isPending ? "Creating…" : "Create user"}
          </button>
        </form>
      </section>
    </div>

    <section className="identity-panel identity-lists">
      <div>
        <h2>Roles</h2>
        {roles.isLoading ? <p>Loading roles…</p> : roles.isError ? <p role="alert">Could not load roles.</p> :
          <ul>{roles.data?.roles.map((role) => {
            const assignedUsers = usersByRole.get(role.name) ?? [];
            return <li key={role.name} className="identity-role-card">
              <div className="identity-role-header">
                <strong>{formatRoleLabel(role.name)}</strong>
                <span>Base: {formatRoleLabel(role.base_role)}{role.is_builtin ? "" : " · Custom"}</span>
              </div>
              <div className="identity-chip-list">
                {role.permissions.length
                  ? role.permissions.map((perm) => <small key={perm} className="identity-chip">{formatPermissionLabel(perm)}</small>)
                  : <small>No service permissions</small>}
              </div>
              <small className="identity-role-users">
                Users: {assignedUsers.length
                  ? assignedUsers.map((account) => `${account.username} (${account.is_active ? "Active" : "Disabled"})`).join(", ")
                  : "None assigned"}
              </small>
              {!role.is_builtin && (
                confirmDeleteRole === role.name ? (
                  <div className="identity-role-actions" role="alertdialog" aria-label={`Confirm deleting role ${role.name}`}>
                    <small>Delete role {formatRoleLabel(role.name)}?</small>
                    <button type="button" disabled={deleteRole.isPending} onClick={() => deleteRole.mutate(role.name)}>
                      {deleteRole.isPending ? "Deleting…" : "Confirm delete"}
                    </button>
                    <button type="button" disabled={deleteRole.isPending} onClick={() => setConfirmDeleteRole(null)}>Cancel</button>
                  </div>
                ) : (
                  <div className="identity-role-actions">
                    <button type="button" className="quiet-button" disabled={deleteRole.isPending} onClick={() => setConfirmDeleteRole(role.name)}>
                      Delete role
                    </button>
                  </div>
                )
              )}
            </li>;
          })}</ul>}
      </div>
      <div>
        <h2>Users</h2>
        {users.isLoading ? <p>Loading users…</p> : users.isError ? <p role="alert">Could not load users.</p> :
          <ul>{users.data?.users.map((account) => <li key={account.username}>
            <strong>{account.username}</strong> <span>Role: {formatRoleLabel(account.role_name)}</span>
            <small>{account.is_active ? "Active" : "Disabled"} · Base: {formatRoleLabel(account.role)}</small>
          </li>)}</ul>}
      </div>
    </section>
  </main>;
}
