import { createContext, useContext, useMemo, useState, type FormEvent } from "react";
import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { apiPost, setApiToken, type ApiError } from "../api/client";
import AnomalyInbox from "../features/anomalies/AnomalyInbox";
import ForecastExplorer from "../features/forecast/ForecastExplorer";
import UnifiedOperations from "../features/platform/UnifiedOperations";

type TokenSession = { token: string | null; setToken: (token: string | null) => void };
type LoginResponse = { access_token: string; expires_in: number; token_type: string };
const TokenContext = createContext<TokenSession | null>(null);

function LoginControls() {
  const session = useContext(TokenContext);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!session) throw new Error("LoginControls must be inside TokenContext");
  const setSessionToken = session.setToken;
  const hasActiveToken = Boolean(session.token);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const response = await apiPost<LoginResponse>("/api/v1/auth/login", { username, password });
      setSessionToken(response.access_token);
      setPassword("");
    } catch (cause) {
      const apiError = cause as ApiError;
      setError(apiError.message || "Login failed");
    } finally {
      setBusy(false);
    }
  }

  if (hasActiveToken) {
    return <div className="dev-login">
      <span className="token-state">Session token active in memory</span>
      <button type="button" className="quiet-button" onClick={() => setSessionToken(null)}>Sign out</button>
    </div>;
  }

  return <form className="dev-login" onSubmit={(event) => void login(event)} aria-label="Sign in">
    <label className="sr-only" htmlFor="login-username">Username</label>
    <input id="login-username" autoComplete="username" placeholder="Username" value={username}
      onChange={(event) => setUsername(event.target.value)} required />
    <label className="sr-only" htmlFor="login-password">Password</label>
    <input id="login-password" type="password" autoComplete="current-password" placeholder="Password"
      value={password} onChange={(event) => setPassword(event.target.value)} required />
    <button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
    {error && <span className="login-error" role="alert">{error}</span>}
  </form>;
}

export default function App() {
  const [token, setTokenState] = useState<string | null>(null);
  const session = useMemo<TokenSession>(() => ({
    token,
    setToken: (nextToken) => { setApiToken(nextToken); setTokenState(nextToken); },
  }), [token]);

  return <TokenContext.Provider value={session}>
    <div className="shell">
      <header className="shell-header">
        <NavLink className="brand" to="/overview" aria-label="GridSense overview">GridSense</NavLink>
        <nav aria-label="Main navigation" className="top-nav">
          <NavLink to="/overview">Overview</NavLink>
          <NavLink to="/forecast">Forecast</NavLink>
          <NavLink to="/anomalies">Anomalies</NavLink>
        </nav>
        <LoginControls />
      </header>
      <Routes>
        <Route path="/overview" element={<UnifiedOperations />} />
        <Route path="/forecast" element={<ForecastExplorer />} />
        <Route path="/anomalies" element={<AnomalyInbox />} />
        <Route path="*" element={<Navigate to="/overview" replace />} />
      </Routes>
    </div>
  </TokenContext.Provider>;
}
