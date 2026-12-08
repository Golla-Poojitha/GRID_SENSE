import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, type ApiError } from "../../api/client";
import "./platform.css";

type Role = { name: string; base_role: string; permissions: string[]; is_builtin: boolean; created_at?: string | null };
type RolesResponse = { roles: Role[]; available_permissions: string[] };
type ManagedUser = { username: string; role_name: string; role: string; is_active: boolean; created_at: string };
type UsersResponse = { users: ManagedUser[] };
type NewRole = { name: string; base_role: string; permissions: string[] };
type NewUser = { username: string; password: string; role_name: string };

const BASE_PERMISSIONS: Record<string, string[]> = {
  admin: ["platform:admin", "users:manage", "roles:manage", "forecast:read", "anomaly:read", "anomaly:feedback", "operations:use", "operations:approve", "knowledge:ask", "knowledge:read", "knowledge:manage", "rawdata:manage"],
  operator: ["forecast:read", "anomaly:read", "anomaly:feedback", "operations:use", "operations:approve", "knowledge:ask"],
  planner: ["forecast:read"],
  engineer: ["knowledge:ask", "knowledge:read"],
};

export default function UserRoleAdmin() {
  const queryClient = useQueryClient();
  const roles = useQuery({ queryKey: ["platform-roles"], queryFn: () => apiGet<RolesResponse>("/api/v1/platform/roles") });
  const users = useQuery({ queryKey: ["platform-users"], queryFn: () => apiGet<UsersResponse>("/api/v1/platform/users") });
  const [roleName, setRoleName] = useState("");
  const [baseRole, setBaseRole] = useState("operator");
  const [permissions, setPermissions] = useState<string[]>(BASE_PERMISSIONS.operator);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [roleNameForUser, setRoleNameForUser] = useState("operator");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const permissionsForBase = useMemo(() => BASE_PERMISSIONS[baseRole] ?? [], [baseRole]);
  const refresh = async () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ["platform-roles"] }),
    queryClient.invalidateQueries({ queryKey: ["platform-users"] }),
  ]);

  const createRole = useMutation({
    mutationFn: (body: NewRole) => apiPost<Role>("/api/v1/platform/roles", body),
    onSuccess: async (role) => {
      setRoleName("");
      setMessage(`Created role ${role.name}`);
      setError("");
      await refresh();
    },
    onError: (cause) => { setError((cause as ApiError).message); setMessage(""); },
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
      <p>New self-service accounts receive the operator role. Admin-created roles can only use permissions allowed by their base role.</p>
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
            {Object.keys(BASE_PERMISSIONS).map((role) => <option key={role} value={role}>{role}</option>)}
          </select></label>
          <fieldset>
            <legend>Permissions</legend>
            {permissionsForBase.map((permission) => <label className="identity-checkbox" key={permission}>
              <input type="checkbox" checked={permissions.includes(permission)} onChange={(event) => {
                setPermissions((current) => event.target.checked
                  ? [...current, permission]
                  : current.filter((item) => item !== permission));
              }} />{permission}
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
            {(roles.data?.roles ?? []).map((role) => <option key={role.name} value={role.name}>{role.name}</option>)}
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
          <ul>{roles.data?.roles.map((role) => <li key={role.name}>
            <strong>{role.name}</strong> <span>({role.base_role}{role.is_builtin ? ", built-in" : ""})</span>
            <small>{role.permissions.length ? role.permissions.join(", ") : "No service permissions"}</small>
          </li>)}</ul>}
      </div>
      <div>
        <h2>Users</h2>
        {users.isLoading ? <p>Loading users…</p> : users.isError ? <p role="alert">Could not load users.</p> :
          <ul>{users.data?.users.map((account) => <li key={account.username}>
            <strong>{account.username}</strong> <span>{account.role_name}</span>
            <small>{account.is_active ? "Active" : "Disabled"} · base role {account.role}</small>
          </li>)}</ul>}
      </div>
    </section>
  </main>;
}
