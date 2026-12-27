import { observeRequest } from "./RequestLog";
import { reviewProvider } from "./folio/provider";

// A remembered login may outlast its short-lived access cookie. Check the
// current session before sending a write, never by replaying a failed write.
let workspace: AuthSession | null = null;

export function setWriteSession(session: AuthSession | null) {
  workspace = session?.authenticated ? session : null;
}

// A cached list is private to the same signed-in device, role and client set.
// Check server scope again before reusing it, as we do before writes.
export async function currentWorkspace(signal?: AbortSignal | null) {
  const expected = workspace;
  const response = await authFetch("/auth/session", { signal });
  if (!response.ok) throw Error("Session check failed");
  const current: AuthSession = await response.json();
  if (expected !== workspace) throw Error("Workspace changed");
  const clientIds = (session: AuthSession) =>
    JSON.stringify((session.clients ?? []).map(client => client.id).sort());
  if (
    !expected?.device_id || !current.authenticated || !current.csrf_token ||
    current.device_id !== expected.device_id ||
    current.user?.id !== expected.user?.id ||
    current.user?.role !== expected.user?.role ||
    current.client_id !== expected.client_id ||
    clientIds(current) !== clientIds(expected)
  ) {
    window.dispatchEvent(new CustomEvent("folio:unauthorized"));
    throw Error("Session changed. Sign in again.");
  }
  return current;
}

export const authFetch: typeof fetch = async (input, init) => {
  const url = new URL(
    input instanceof Request ? input.url : String(input),
    location.origin,
  );
  if (url.origin !== location.origin) throw Error("External requests disabled");
  const headers = new Headers(input instanceof Request ? input.headers : undefined);
  new Headers(init?.headers).forEach((value,key) => headers.set(key,value));
  headers.set("X-Folio-Client", "review");
  const method = (init?.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && url.pathname !== "/auth/login") {
    const signal = init?.signal ?? (input instanceof Request ? input.signal : undefined);
    headers.set("X-CSRF-Token", (await currentWorkspace(signal)).csrf_token!);
  }
  const response = await observeRequest(url, method, fetch(input, {
    ...init,
    headers,
    credentials: "same-origin",
    redirect: "error",
    cache: "no-store",
  }));
  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent("folio:unauthorized"));
  }
  return response;
};

export type AuthUser = {
  id: string;
  username: string;
  name: string;
  role: "admin" | "accountant" | "user";
};

export type AuthClient = { id: string; name: string };

export type AuthSession = {
  authenticated: boolean;
  backend?: "flask" | "fastapi";
  user?: AuthUser;
  clients?: AuthClient[];
  client_id?: string | null;
  device_id?: string;
  csrf_token?: string;
};

export async function bootstrap() {
  return reviewProvider(authFetch);
}
