import { createContext, useContext, useEffect, useMemo, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { apiGet, apiPost, setApiToken, type ApiError } from "../api/client";
import { formatLabel } from "../shared/format";
import AnomalyInbox from "../features/anomalies/AnomalyInbox";
import ForecastExplorer from "../features/forecast/ForecastExplorer";
import KnowledgeAssistant from "../features/knowledge/KnowledgeAssistant";
import OperationsConsole from "../features/operations/OperationsConsole";
import PlatformHealth from "../features/platform/PlatformHealth";
import UnifiedOperations from "../features/platform/UnifiedOperations";
import UserRoleAdmin from "../features/platform/UserRoleAdmin";
import PlatformDataAdmin from "../features/platform/PlatformDataAdmin";
import ErrorBoundary from "./ErrorBoundary";

const TOKEN_KEY = "gridsense.access_token";
type User = { username: string; role: string; role_name: string; permissions: string[] };
type TokenSession = {
  token: string | null;
  user: User | null;
  setToken: (token: string | null) => void;
};
type LoginResponse = { access_token: string; expires_in: number; token_type: string };
const TokenContext = createContext<TokenSession | null>(null);

function LoginControls() {
  const session = useContext(TokenContext);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [signup, setSignup] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!session) throw new Error("LoginControls must be inside TokenContext");
  const setSessionToken = session.setToken;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (signup && password !== confirmPassword) {
      setError("Passwords do not match");
      return;
    }
    setBusy(true);
    try {
      const response = await apiPost<LoginResponse>(
        signup ? "/api/v1/auth/register" : "/api/v1/auth/login",
        { username, password },
      );
      setSessionToken(response.access_token);
      setPassword("");
      setConfirmPassword("");
    } catch (cause) {
      const apiError = cause as ApiError;
      setError(apiError.message || (signup ? "Could not create account" : "Login failed"));
    } finally {
      setBusy(false);
    }
  }

  if (session.token) {
    if (!session.user) return <div className="dev-login" role="status">Restoring session…</div>;
    return <div className="dev-login">
      <span className="token-state">{session.user.username} · {formatLabel(session.user.role_name)}</span>
      <button type="button" className="quiet-button" onClick={() => session.setToken(null)}>Sign out</button>
    </div>;
  }

  return <form className="dev-login" onSubmit={(event) => void submit(event)} aria-label={signup ? "Create account" : "Sign in"}>
    <input aria-label="Username" autoComplete="username" placeholder="Username" value={username}
      onChange={(event) => setUsername(event.target.value)} minLength={3} required />
    <input aria-label="Password" type="password" autoComplete={signup ? "new-password" : "current-password"}
      placeholder="Password" value={password} onChange={(event) => setPassword(event.target.value)}
      minLength={signup ? 12 : 1} required />
    {signup && <input aria-label="Confirm password" type="password" autoComplete="new-password"
      placeholder="Confirm password" value={confirmPassword}
      onChange={(event) => setConfirmPassword(event.target.value)} minLength={12} required />}
    <button type="submit" disabled={busy}>{busy ? "Please wait…" : signup ? "Create account" : "Sign in"}</button>
    <button type="button" className="quiet-button" onClick={() => { setSignup(!signup); setError(""); }}>
      {signup ? "Back to sign in" : "New user? Sign up"}
    </button>
    {error && <span className="login-error" role="alert">{error}</span>}
  </form>;
}

export default function App() {
  const queryClient = useQueryClient();
  const location = useLocation();
  const [token, setTokenState] = useState<string | null>(() => {
    const saved = window.sessionStorage.getItem(TOKEN_KEY);
    setApiToken(saved);
    return saved;
  });
  const [user, setUser] = useState<User | null>(null);
  const canManageUsers = user?.permissions.includes("users:manage") && user.permissions.includes("roles:manage");
  const canUseOperations = user?.permissions.includes("operations:use");
  const canManageRawData = user?.permissions.includes("rawdata:manage");
  const canManageDocuments = user?.permissions.includes("knowledge:manage");
  const canUseAgentic = user?.permissions.some((permission) => [
    "knowledge:ask", "knowledge:read", "forecast:read", "anomaly:read", "operations:use", "rawdata:manage",
  ].includes(permission));

  function setToken(nextToken: string | null) {
    queryClient.clear();
    if (nextToken) window.sessionStorage.setItem(TOKEN_KEY, nextToken);
    else window.sessionStorage.removeItem(TOKEN_KEY);
    setApiToken(nextToken);
    setUser(null);
    setTokenState(nextToken);
  }

  useEffect(() => {
    if (!token) {
      setUser(null);
      return;
    }
    let cancelled = false;
    setApiToken(token);
    apiGet<User>("/api/v1/auth/me")
      .then((current) => { if (!cancelled) setUser(current); })
      .catch(() => { if (!cancelled) setToken(null); });
    return () => { cancelled = true; };
  }, [token]);

  const session = useMemo<TokenSession>(() => ({ token, user, setToken }), [token, user]);

  return <TokenContext.Provider value={session}>
    <div className="shell">
      <header className="shell-header">
        <NavLink className="brand" to="/overview" aria-label="GridSense overview">GridSense</NavLink>
        <nav aria-label="Main navigation" className="top-nav">
          <NavLink to="/overview">Overview</NavLink>
          <NavLink to="/forecast">Forecast</NavLink>
          <NavLink to="/anomalies">Anomalies</NavLink>
          {canUseOperations && <NavLink to="/operations">Operations</NavLink>}
          {canUseAgentic && <NavLink to="/knowledge">Knowledge &amp; Agentic</NavLink>}
          <NavLink to="/platform">Platform Health</NavLink>
          {user && <NavLink to="/admin/users">{canManageUsers ? "Users & roles" : "My role"}</NavLink>}
          {canManageRawData && <NavLink to="/admin/data">Data &amp; models</NavLink>}
        </nav>
        <LoginControls />
      </header>
      <ErrorBoundary key={location.pathname}>
        <Routes>
          <Route path="/overview" element={<UnifiedOperations />} />
          <Route path="/forecast" element={<ForecastExplorer />} />
          <Route path="/anomalies" element={<AnomalyInbox />} />
          <Route path="/operations" element={canUseOperations ? <OperationsConsole /> : <Navigate to="/overview" replace />} />
          <Route path="/knowledge" element={canUseAgentic ? <KnowledgeAssistant canManageDocuments={Boolean(canManageDocuments)} /> : <Navigate to="/overview" replace />} />
          <Route path="/platform" element={<PlatformHealth />} />
          <Route path="/admin/users" element={user ? <UserRoleAdmin currentUser={user} canManageUsers={Boolean(canManageUsers)} /> : <Navigate to="/overview" replace />} />
          <Route path="/admin/data" element={canManageRawData ? <PlatformDataAdmin /> : <Navigate to="/overview" replace />} />
          <Route path="*" element={<Navigate to="/overview" replace />} />
        </Routes>
      </ErrorBoundary>
    </div>
  </TokenContext.Provider>;
}
