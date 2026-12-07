// TEMPORARY - owned by Platform (Member A), replace with the real shell.
import { createContext, useContext, useMemo, useState, type FormEvent } from "react";
import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { setApiToken } from "../api/client";
import AnomalyInbox from "../features/anomalies/AnomalyInbox";

type TokenSession = { token: string | null; setToken: (token: string | null) => void };
const TokenContext = createContext<TokenSession | null>(null);

function DevLogin() {
  const session = useContext(TokenContext);
  const [tokenInput, setTokenInput] = useState("");
  if (!session) throw new Error("DevLogin must be inside TokenContext");
  const tokenSession = session;

  function saveToken(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanToken = tokenInput.trim();
    if (!cleanToken) return;
    tokenSession.setToken(cleanToken);
    setTokenInput("");
  }

  return <form className="dev-login" onSubmit={saveToken}>
    {tokenSession.token ? (
      <>
        <span className="token-state">Operator token loaded</span>
        <button type="button" className="quiet-button" onClick={() => tokenSession.setToken(null)}>Clear token</button>
      </>
    ) : (
      <>
        <label className="sr-only" htmlFor="dev-token">Dev login token</label>
        <input id="dev-token" aria-label="Dev login token" type="password" autoComplete="off"
          placeholder="Paste local operator token" value={tokenInput}
          onChange={(event) => setTokenInput(event.target.value)} />
        <button type="submit">Use token</button>
      </>
    )}
  </form>;
}

export default function App() {
  // Memory expires with the tab: localStorage is easy for injected scripts to read (XSS risk);
  // HttpOnly cookies hide tokens from scripts but require CSRF protections on cookie-auth writes.
  const [token, setTokenState] = useState<string | null>(null);
  const session = useMemo<TokenSession>(() => ({
    token,
    setToken: (nextToken) => { setApiToken(nextToken); setTokenState(nextToken); },
  }), [token]);

  return (
    <TokenContext.Provider value={session}>
      <div className="shell">
        <header className="shell-header">
          <NavLink className="brand" to="/anomalies" aria-label="GridSense home">GridSense</NavLink>
          <nav aria-label="Main navigation" className="top-nav">
            <NavLink to="/anomalies">Anomalies</NavLink>
            <a href="#forecast" aria-disabled="true">Forecast</a>
            <a href="#knowledge" aria-disabled="true">Knowledge</a>
            <a href="#operations" aria-disabled="true">Operations</a>
          </nav>
          <DevLogin />
        </header>
        <Routes>
          <Route path="/anomalies" element={<AnomalyInbox />} />
          <Route path="*" element={<Navigate to="/anomalies" replace />} />
        </Routes>
      </div>
    </TokenContext.Provider>
  );
}
