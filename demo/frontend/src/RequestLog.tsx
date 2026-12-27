import { useRef, useSyncExternalStore } from "react";
import Timeline from "@mui/icons-material/TimelineRounded";
import Close from "@mui/icons-material/CloseRounded";

type Call = { id: number; method: string; path: string; ms: number; status: number };
let calls: Call[] = [];
let scope = 0, serial = 0;
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
function publish(next: Call[]) {
  calls = next;
  listeners.forEach(listener => listener());
}
export function clearTrace() {
  scope++;
  publish([]);
}

// Record only the request shape. Never store bodies, IDs, filter values,
// response data, headers or authentication routes in the inspector.
export function observeRequest(url: URL, method: string, request: Promise<Response>) {
  const match = /^\/api\/([A-Z][A-Za-z]*)\/?([^/]+)?\/?([A-Za-z_]+)?\/?$/.exec(url.pathname);
  if (!match) return request;
  const [, resource, id, action] = match;
  const route = id === "provision" ? "/provision" : id ? "/{id}" : "";
  const keys = [...new Set(url.searchParams.keys())].filter(k => /^(?:include|sort|fields|filter|page)(?:\[\w+\])*$/.test(k));
  const path = "/api/" + resource + route + (action ? "/" + action : "") +
    (keys.length ? "?" + keys.join("&") : "");
  const start = performance.now(), current = scope;
  function record(status: number) {
    if (current !== scope) return;
    const ms = Math.round(performance.now() - start);
    publish([{ id: ++serial, method, path, status, ms }, ...calls.slice(0, 29)]);
  }
  request.then(response => record(response.status), () => record(0));
  return request;
}

export function RequestLog() {
  const dialog = useRef<HTMLDialogElement>(null);
  const recent = useSyncExternalStore(subscribe, () => calls);
  return <>
    <button className="sessionAction" title="API activity" aria-label="API activity"
      onClick={() => dialog.current?.showModal()}><Timeline /><span>Activity</span></button>
    <dialog ref={dialog} className="traceDialog" aria-labelledby="traceHeading">
      <div className="traceTitle">
        <h2 id="traceHeading">API activity</h2>
        <button onClick={clearTrace} disabled={!recent.length}>Clear</button>
        <button aria-label="Close activity" onClick={() => dialog.current?.close()}><Close /></button>
      </div>
      <p>Latest 30 SAFRS requests in this tab, newest first. Identifiers and query values are hidden. Times measure the wait for response headers.</p>
      {!recent.length && <p role="status">No requests yet. Open a record or try the API explorer.</p>}
      <ol>{recent.map(call => <li key={call.id}>
        <b>{call.method}</b><code>{call.path}</code>
        <strong className={call.status >= 200 && call.status < 300 ? "ok" : "bad"}>{call.status || "Offline"}</strong>
        <small>{call.ms} ms</small>
      </li>)}</ol>
    </dialog>
  </>;
}
