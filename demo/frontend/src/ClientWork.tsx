import { useEffect, useRef, useState } from "react";
import { useDataProvider } from "react-admin";
import Add from "@mui/icons-material/AddRounded";
import Check from "@mui/icons-material/CheckRounded";
import Edit from "@mui/icons-material/EditOutlined";
import Delete from "@mui/icons-material/DeleteOutlineRounded";
import Parent from "@mui/icons-material/AccountTreeOutlined";
import Previous from "@mui/icons-material/ChevronLeftRounded";
import Next from "@mui/icons-material/ChevronRightRounded";
import Refresh from "@mui/icons-material/RefreshRounded";
import Code from "@mui/icons-material/CodeRounded";
import type { AuthClient } from "./dataProvider";
import "./clientWork.css";

const statuses = { open: "Open", in_progress: "In progress", done: "Done" };
type Status = keyof typeof statuses;
type Task = {
  id: string;
  title: string;
  client_id: string;
  client?: AuthClient;
  status: Status;
  version: number;
  summary: string;
  parent_id: string | null;
  parent?: { title: string };
};
type Editor = { mode: "create" } | { mode: "rename" | "parent"; task: Task };
type Props = { clients: AuthClient[]; clientId: string | null };
const perPage = 6;
const statusOptions = Object.entries(statuses).map(([value, name]) =>
  <option key={value} value={value}>{name}</option>
);

function eligibleParents(tasks: Task[], taskId?: string) {
  if (!taskId) return tasks;
  const byId = new Map(tasks.map(t => [t.id, t]));
  return tasks.filter(task => {
    const seen = new Set([taskId]);
    let cursor: Task | undefined = task;
    while (cursor) {
      if (seen.has(cursor.id)) return false;
      seen.add(cursor.id);
      cursor = cursor.parent_id ? byId.get(cursor.parent_id) : undefined;
    }
    return true;
  });
}

export default function ClientWork({ clients, clientId }: Props) {
  const provider = useDataProvider();
  const [tasks, setTasks] = useState<Task[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState("");
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [lastWrite, setLastWrite] = useState("");
  const [editor, setEditor] = useState<Editor>({ mode: "create" });
  const [client, setClient] = useState(clientId || clients[0]?.id || "");
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [choices, setChoices] = useState<Task[]>([]);
  const [choicesState, setChoicesState] = useState<"loading" | "ready" | "error">("loading");
  const titleField = useRef<HTMLInputElement>(null);
  const parentField = useRef<HTMLSelectElement>(null);
  const editing = editor.mode !== "create" ? editor.task : null;
  const availableClients = clients.filter(c => !clientId || c.id === clientId);
  const clientName = (id: string) => clients.find(c => c.id === id)?.name || "Client";
  const refresh = () => setRevision(n => n + 1);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError(false);
    provider.getList<Task>("Task", {
      pagination: { page, perPage },
      sort: { field: "id", order: "ASC" },
      filter: filter ? { status: filter } : {},
      meta: { include: ["client", "parent"] },
    }).then(({ data, total }) => {
      if (!active) return;
      const count = total ?? data.length;
      const last = Math.max(1, Math.ceil(count / perPage));
      if (page > last) { setPage(last); return; }
      setTasks(data);
      setTotal(count);
      setLoading(false);
    }).catch(() => {
      if (active) { setLoadError(true); setLoading(false); }
    });
    return () => { active = false; };
  }, [provider, filter, page, revision]);

  // A parent can be on another page or outside the current status filter.
  useEffect(() => {
    if (!client || editor.mode === "rename") return;
    let active = true;
    setChoicesState("loading");
    setChoices([]);
    async function loadChoices() {
      const rows: Task[] = [];
      for (let i = 1; active; i++) {
        const { data, total } = await provider.getList<Task>("Task", {
          pagination: { page: i, perPage: 100 },
          sort: { field: "id", order: "ASC" },
          filter: { client_id: client },
          meta: { fields: ["title", "parent_id", "client_id"] },
        });
        rows.push(...data);
        if (!data.length || rows.length >= (total ?? Infinity)) break;
      }
      if (!active) return;
      const parents = eligibleParents(rows.filter(t => t.client_id === client), editing?.id);
      if (parent && !parents.some(t => t.id === parent)) {
        setParent("");
        setError("This parent is no longer available. Choose a new parent or cancel.");
      }
      setChoices(parents.sort((a, b) => a.title.localeCompare(b.title)));
      setChoicesState("ready");
    }
    loadChoices().catch(() => { if (active) setChoicesState("error"); });
    return () => { active = false; };
  }, [provider, client, editor.mode, editing?.id, revision]);

  function openEditor(next: Editor) {
    setError("");
    setNotice("");
    setEditor(next);
    setTitle(next.mode === "rename" ? next.task.title : "");
    setParent(next.mode === "parent" ? next.task.parent_id || "" : "");
    if (next.mode !== "create") setClient(next.task.client_id);
    requestAnimationFrame(() => {
      if (next.mode === "parent") parentField.current?.focus();
      else titleField.current?.focus();
    });
  }

  async function write(request: () => Promise<unknown>, message: string, operation: string, close = false) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await request();
      if (close) {
        setEditor({ mode: "create" });
        setTitle("");
        setParent("");
      }
      setNotice(message);
      setLastWrite(operation);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save this task. Refresh and retry.");
    } finally {
      setBusy(false);
    }
  }

  function changeStatus(task: Task, status: Status) {
    if (status === "done") {
      return write(() => provider.execute("Task", {
        id: task.id, action: "complete", args: { version: task.version },
      }), "Task completed", `POST /api/Task/${task.id}/complete · version ${task.version}`);
    }
    // The adapter merges previousData into PATCH. Pass only the identifier to
    // avoid overwriting unrelated changes made by another reviewer.
    return write(() => provider.update("Task", {
      id: task.id, data: { status }, previousData: { id: task.id },
    }), "Status updated", `PATCH /api/Task/${task.id}`);
  }

  function submit() {
    if (editor.mode === "create") {
      return write(() => provider.create("Task", {
        data: { title: title.trim(), client_id: client, status: "open", parent_id: parent || null },
      }), "Task created", "POST /api/Task", true);
    }
    const id = editor.task.id;
    if (editor.mode === "rename") {
      return write(() => provider.update("Task", {
        id, data: { title: title.trim() }, previousData: { id },
      }), "Title updated", `PATCH /api/Task/${id}`, true);
    }
    // Raw execute defaults object bodies to application/json. A typed Blob
    // preserves the strict JSON:API media type for relationship linkage.
    const linkage = { data: parent ? { type: "Task", id: parent } : null };
    return write(() => provider.execute("Task", {
      id, action: "parent", mode: "raw", method: "PATCH",
      body: new Blob([JSON.stringify(linkage)], { type: "application/vnd.api+json" }),
    }), parent ? "Parent updated" : "Parent cleared", `PATCH /api/Task/${id}/parent`, true);
  }

  const canSubmit = editor.mode === "parent"
    ? choicesState === "ready" && (!parent || choices.some(t => t.id === parent)) && parent !== (editor.task.parent_id || "")
    : !!title.trim() && (editor.mode === "rename" ? title.trim() !== editor.task.title : !!client && (!parent || choices.some(t => t.id === parent)));
  const showResults = !loading && !loadError;

  return <section className="clientWork" aria-label="Client work">
    <div className="workHeading">
      <div>
        <h1>Client work</h1>
        <p>Organize reviews and reconciliations for each client.</p>
      </div>
      <button className="workPrimary" disabled={busy} onClick={() => openEditor({ mode: "create" })}>
        <Add />New task
      </button>
    </div>
    {error && <p className="workAlert" role="alert">{error}</p>}
    {notice && <p className="workNotice" role="status"><Check />{notice}</p>}
    <div className="workColumns">
      <section className="workPanel workList" aria-label="Tasks" aria-busy={loading || busy}>
        <div className="workToolbar">
          <h2>Tasks {showResults && <span>{total}</span>}</h2>
          <select aria-label="Filter by status" value={filter} disabled={busy} onChange={event => {
            setFilter(event.target.value); setPage(1); setNotice("");
          }}>
            <option value="">All statuses</option>{statusOptions}
          </select>
          <button className="workIcon" aria-label="Refresh tasks" title="Refresh tasks" disabled={loading || busy} onClick={() => {
            setNotice(""); setError(""); refresh();
          }}><Refresh /></button>
        </div>
        {loading && <p className="workEmpty" role="status">Loading tasks…</p>}
        {loadError && <p className="workEmpty" role="alert">Could not load tasks. <button onClick={refresh}>Try again</button></p>}
        {showResults && !tasks.length && <p className="workEmpty">
          {filter ? "No tasks match this status." : client ? "No tasks yet. Create one to begin." : "No clients assigned yet."}
        </p>}
        {showResults && tasks.map(task => <article className="workRow" key={task.id}>
          <div className="workIdentity">
            <small>{task.client?.name || clientName(task.client_id)}</small>
            <h3>{task.title}</h3>
            {task.parent_id && <p><Parent />{task.parent?.title || "Parent task"}</p>}
          </div>
          <select className={`workStatus workStatus-${task.status}`} value={task.status}
            aria-label={`Status for ${task.title}`} disabled={busy}
            onChange={event => void changeStatus(task, event.target.value as Status)}>
            {statusOptions}
          </select>
          <div className="workActions">
            <button title="Complete task" aria-label={`Complete ${task.title}`}
              className="workIcon workComplete" disabled={busy || task.status === "done"}
              onClick={() => void changeStatus(task, "done")}><Check /></button>
            <button title="Rename task" aria-label={`Rename ${task.title}`} className="workIcon" disabled={busy}
              onClick={() => openEditor({ mode: "rename", task })}><Edit /></button>
            <button title="Change parent" aria-label={`Change parent of ${task.title}`} className="workIcon" disabled={busy}
              onClick={() => openEditor({ mode: "parent", task })}><Parent /></button>
            <button title="Delete task" aria-label={`Delete ${task.title}`} className="workIcon workDelete" disabled={busy}
              onClick={() => {
                if (window.confirm(`Delete “${task.title}”?`)) {
                  void write(() => provider.delete("Task", { id: task.id, previousData: task }),
                    "Task deleted", `DELETE /api/Task/${task.id}`, editing?.id === task.id);
                }
              }}><Delete /></button>
          </div>
        </article>)}
        {showResults && total > 0 && <div className="workPagination">
          <span>{(page - 1) * perPage + 1}–{(page - 1) * perPage + tasks.length} of {total}</span>
          <button className="workIcon" aria-label="Previous task page" disabled={busy || page === 1} onClick={() => setPage(page - 1)}><Previous /></button>
          <button className="workIcon" aria-label="Next task page" disabled={busy || page * perPage >= total} onClick={() => setPage(page + 1)}><Next /></button>
        </div>}
      </section>
      <div className="workSide">
        <form className="workPanel workEditor" onSubmit={event => { event.preventDefault(); if (canSubmit) void submit(); }}>
          <h2>{editor.mode === "create" ? "New task" : editor.mode === "rename" ? "Rename task" : "Change parent"}</h2>
          {editing && <p>{clientName(editing.client_id)} · {editing.title}</p>}
          {editor.mode !== "parent" && <label>Title
            <input ref={titleField} value={title} required maxLength={200} disabled={busy}
              placeholder="e.g. Verify March receipts" onChange={event => setTitle(event.target.value)} />
          </label>}
          {editor.mode === "create" && <label>Client
            <select value={client} required disabled={busy || !!clientId} onChange={event => {
              setClient(event.target.value); setParent(""); setChoices([]);
            }}>
              {!client && <option value="">Choose client</option>}
              {availableClients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>}
          {editor.mode !== "rename" && <label>Parent task
            <select ref={parentField} value={parent} disabled={busy || !client || choicesState !== "ready"} onChange={event => setParent(event.target.value)}>
              <option value="">None</option>
              {choices.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}
            </select>
            {choicesState === "error" && <small role="alert">Could not load parent tasks. Refresh to try again.</small>}
          </label>}
          <div className="workSave">
            {editing && <button type="button" disabled={busy} onClick={() => openEditor({ mode: "create" })}>Cancel</button>}
            <button className="workPrimary" disabled={busy || !canSubmit}>
              {editor.mode === "create" ? "Create task" : editor.mode === "rename" ? "Save title" : "Save parent"}
            </button>
          </div>
        </form>
        <details className="workPanel workApi">
          <summary><Code />How SAFRS handles tasks</summary>
          <p>Tasks include their client and parent in one paged request. The server computes each task’s summary.</p>
          {showResults && tasks[0]?.summary && <code>{tasks[0].summary}</code>}
          <p>Changing a parent writes the relationship directly. Completing a task calls a method with its current version to detect conflicts.</p>
          {lastWrite && <><small>Last successful change</small><code>{lastWrite}</code></>}
        </details>
      </div>
    </div>
  </section>;
}
