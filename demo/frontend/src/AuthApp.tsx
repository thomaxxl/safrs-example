import { useRef, useState, useEffect, FormEvent } from "react";
import { AdminContext, memoryStore } from "react-admin";
import type { DataProvider } from "react-admin";
import { Workspace } from "./folio/resources";
import { FolioRuntime } from "./folio/runtime";
import {
  authFetch,
  currentWorkspace,
  setWriteSession,
  bootstrap,
  AuthSession,
} from "./dataProvider";
import DemoTools from "./DemoTools";
import ApiExplorer from "./ApiExplorer";
import ClientWork from "./ClientWork";
import { RequestLog, clearTrace } from "./RequestLog";
import Logout from "@mui/icons-material/LogoutRounded";
import Docs from "@mui/icons-material/MenuBookOutlined";
type Schema = Awaited<ReturnType<typeof bootstrap>>["schema"];
import "./auth.css";
import "./workspace.css";

export function AuthApp() {
  const dirty = useRef(false);
  function canLeave() {
    if (dirty.current && !window.confirm("Discard your unsaved note or comment?")) return false;
    dirty.current = false;
    return true;
  }
  const [view,setView] = useState<"accounting"|"tasks"|"admin"|"explorer">("accounting");
  const [store,setStore] = useState(() => memoryStore());
  const [session, setSession] = useState<AuthSession | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [validation, setValidation] = useState("");
  const [schema, setSchema] = useState<Schema>();
  const [dataProvider, setDataProvider] = useState<DataProvider>();

  useEffect(() => {
    checkSession();
  }, []);

  useEffect(() => {
    const handler = () => {
      setValidation("Your session expired or changed. Sign in again.");
      setWriteSession(null);
      setSession(null);
      setView("accounting");
      dirty.current = false;
      clearTrace();
      setSchema(undefined);
      setDataProvider(undefined);
    };
    window.addEventListener("folio:unauthorized", handler);
    return () => window.removeEventListener("folio:unauthorized", handler);
  }, []);

  async function checkSession() {
    setLoading(true);
    setError("");
    // Reconcile server scope before showing data after an ambiguous failure.
    setSchema(undefined);
    setDataProvider(undefined);
    try {
      const response = await authFetch("/auth/session");
      if (!response.ok) throw Error("Could not check authentication. Retry session to reconnect.");
      const data: AuthSession = await response.json();
      setWriteSession(data);
      setSession(data);
      if (data.authenticated && data.user) {
        await loadWorkspace();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the session. Please retry.");
    } finally {
      setLoading(false);
    }
  }

  async function loadWorkspace() {
    try {
      clearTrace();
      const { schema, dataProvider } = await bootstrap();
      setStore(memoryStore());
      setSchema(schema);
      setDataProvider(dataProvider);
    } catch {
      throw Error("Could not load workspace. Retry session to reconnect.");
    }
  }

  async function refreshSessionMetadata() {
    try {
      const response = await authFetch("/auth/session");
      if (!response.ok) throw Error("Session refresh failed");
      const data: AuthSession = await response.json();
      if (!data.authenticated || !data.user) {
        setSession(null);
        setView("accounting");
        dirty.current = false;
        clearTrace();
        setSchema(undefined);
        setDataProvider(undefined);
        setWriteSession(null);
        return;
      }
      setWriteSession(data);
      const scopeChanged = data.device_id !== session?.device_id ||
        data.user.role !== session?.user?.role || data.user.id !== session?.user?.id ||
        (data.client_id || null) !== (session?.client_id || null);
      if (scopeChanged) {
        setView("accounting");
        setSchema(undefined);
        setDataProvider(undefined);
      }
      setSession(data);
      // Updating client choices alone preserves the current workspace and forms.
      if (scopeChanged) await loadWorkspace();
      setError("");
    } catch {
      const message = "Changes saved, but the session could not be refreshed. Retry session before continuing.";
      setError(message);
      throw Error(message);
    }
  }

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    if (busy) return;

    setValidation("");
    if (!username.trim()) {
      setValidation("Username is required.");
      return;
    }
    if (!password) {
      setValidation("Password is required.");
      return;
    }

    setBusy(true);
    setError("");
    setSchema(undefined);
    setDataProvider(undefined);
    try {
      const response = await authFetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password, remember }),
      });
      if (!response.ok) throw Error("Login failed. Please check your credentials and try again.");
      const data: AuthSession = await response.json();
      setWriteSession(data);
      setSession(data);
      setUsername("");
      setPassword("");
      if (data.authenticated && data.user) {
        await loadWorkspace();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not sign in. Please retry.");
    } finally {
      setBusy(false);
    }
  }

  async function handleClientSwitch(clientId: string | null) {
    if (busy || !canLeave()) return;
    clearTrace();
    setBusy(true);
    setError("");
    setSchema(undefined);
    setDataProvider(undefined);
    try {
      const response = await authFetch("/auth/client", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: clientId }),
      });
      if (!response.ok) throw Error("Session request failed");
      const data: AuthSession = await response.json();
      setWriteSession(data);
      setSession(data);
      await loadWorkspace();
    } catch {
      setError("Could not switch client or load its workspace. Retry session to reconnect to the current client.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    if (busy || !canLeave()) return;
    setBusy(true);
    setError("");
    try {
      const response = await authFetch("/auth/logout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      if (!response.ok) throw Error("Logout failed");
      setWriteSession(null);
      setSession(null);
      setView("accounting");
      dirty.current = false;
      clearTrace();
      setSchema(undefined);
      setDataProvider(undefined);
    } catch {
      setError("Could not logout. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="authContainer">
        <div className="authCard">
          <p role="status" className="authLoading">
            Checking session…
          </p>
        </div>
      </div>
    );
  }

  if (!session?.authenticated) {
    return (
      <div className="authContainer">
        <div className="authCard">
          <div className="authHeader">
            <h1>Folio Review</h1>
            <p className="authSubtitle">Explore SAFRS with synthetic accounts</p>
          </div>

          <form onSubmit={handleLogin} className="authForm">
            <div className="authField">
              <label htmlFor="username">Username</label>
              <input
                id="username"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                disabled={busy}
                autoComplete="username"
                autoFocus
              />
            </div>

            <div className="authField">
              <label htmlFor="password">Password</label>
              <input
                id="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={busy}
                autoComplete="current-password"
              />
            </div>

            <div className="authCheckbox">
              <input
                id="remember"
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
                disabled={busy}
              />
              <label htmlFor="remember">Remember me</label>
            </div>

            {validation && (
              <p role="alert" className="authError">
                {validation}
              </p>
            )}

            {error && (
              <div role="alert" className="authError">
                <p>{error}</p>
                <button type="button" disabled={busy || loading} onClick={() => void checkSession()}>Retry session</button>
              </div>
            )}

            <button
              type="submit"
              className="authSubmit"
              disabled={busy || !username.trim() || !password}
            >
              {busy ? "Signing in…" : "Sign in"}
            </button>
          </form>

          <div className="authHints">
            <p className="authHintTitle">Choose a demo account</p>
            <div className="sampleUsers">
              {[
                ["admin", "All clients", "DemoAdmin!2026"],
                ["accountant", "ACME", "DemoAccountant!2026"],
                ["accountant2", "Sandbox", "DemoAccountant!2026"],
                ["client", "ACME", "DemoClient!2026"],
                ["client2", "Sandbox", "DemoClient!2026"],
              ].map(([user,company,pass]) =>
                <button key={user} disabled={busy} aria-pressed={username === user}
                  onClick={() => {setUsername(user); setPassword(pass); setValidation(""); setError("");}}>
                  <b>{user}</b><span>{company}</span>
                </button>)}
            </div>
            <p>Pick a sample to fill in the form, then sign in.</p>
          </div>
        </div>
      </div>
    );
  }

  const roleLabel =
    session.user?.role === "admin"
      ? "Administrator"
      : session.user?.role === "accountant"
        ? "Accountant"
        : "User";

  const clients = (session.clients || []).filter(c => !session.client_id || c.id === session.client_id);
  const views = { accounting: "Accounting", tasks: "Client work", admin: "People & access", explorer: "API explorer" };
  const displayName = session.user?.name || session.user?.username;
  return (
    <div className="authAppWrapper">
      <div className="workspaceBar">
        <div className="folioLogo">
          <svg width="35" height="35" viewBox="0 0 36 36" aria-hidden="true">
            <rect width="36" height="36" rx="10" fill="#4355cf" />
            <path d="M9 10L27 7V13L15 15V26L9 29Z" fill="white" />
            <path d="M17 17L25 15.5V21L17 23Z" fill="#a5efdc" />
          </svg>
          <div>Folio<small>SAFRS · {session.backend === "flask" ? "Flask" : "FastAPI"}</small></div>
        </div>
        <div className="demoNav" role="navigation" aria-label="Demo sections">
          {(Object.keys(views) as (keyof typeof views)[]).map(v =>
            (v !== "admin" || session.user?.role === "admin") &&
            <button key={v} aria-current={view === v ? "page" : undefined}
              onClick={() => { if (v !== view && canLeave()) setView(v); }}>{views[v]}</button>)}
        </div>
        <div className="workspaceControls">
          {!!session.clients?.length && <select aria-label="Workspace client"
            value={session.client_id || ""} onChange={e => handleClientSwitch(e.target.value || null)}
            disabled={busy}>
            <option value="">All clients</option>
            {session.clients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>}
          <RequestLog />
          <a href="/docs" target="_blank" rel="noopener noreferrer" className="sessionAction" title="API documentation" aria-label="API documentation">
            <Docs /><span>Docs</span>
          </a>
          <div className="workspaceIdentity" title={displayName}>{session.user?.username}<small>{roleLabel}</small></div>
          <button className="sessionAction" aria-label="Logout" title={"Logout · " + displayName}
            onClick={handleLogout} disabled={busy}><Logout /></button>
        </div>
      </div>

      {error && (
        <div className="sessionError" role="alert">
          {error}{" "}
          <button type="button" disabled={busy || loading} onClick={() => void checkSession()}>Retry session</button>
        </div>
      )}

      <div className="authWorkspace" key={view}>
        {dataProvider && schema ? (
          <AdminContext
            key={`${session.user?.id}-${session.client_id || "all"}`}
            dataProvider={dataProvider}
            store={store}
          >
            {view === "accounting" && (
              <FolioRuntime.Provider value={{ mode: "demo", currentWorkspace }}>
                <Workspace schema={schema} dirty={dirty} />
              </FolioRuntime.Provider>
            )}
            {view === "tasks" && <ClientWork clients={clients} clientId={session.client_id || null} />}
            {view === "explorer" && <ApiExplorer clients={clients} />}
            {view === "admin" && session.user?.role === "admin" &&
              <DemoTools role={session.user.role} clients={clients} clientId={session.client_id || null}
                onSessionRefresh={refreshSessionMetadata} />}
          </AdminContext>
        ) : (
          !error && <p className="authLoading">Loading workspace…</p>
        )}
      </div>
    </div>
  );
}