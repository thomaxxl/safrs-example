import { useState, useEffect } from "react";
import { useDataProvider } from "react-admin";
import ChevronLeft from "@mui/icons-material/ChevronLeftRounded";
import ChevronRight from "@mui/icons-material/ChevronRightRounded";
import Refresh from "@mui/icons-material/RefreshRounded";
import Open from "@mui/icons-material/OpenInNewRounded";
import type { AuthClient } from "./dataProvider";
import "./explorer.css";

const examples = {
  documents: ["Documents", "Nested includes", "Follow each document to its period, then to the owning client. Related resources appear once in included, even when several documents share them."],
  books: ["Client ledgers", "Relationship pagination", "Each client includes one period. Change the document limit to page inside each period independently of the client list."],
  periods: ["Client periods", "Related records", "Read a client's periods through its relationship endpoint. Request only the columns you need with a sparse fieldset."],
  tasks: ["Client work", "Filters & computed fields", "Filter by workflow status. SAFRS computes summary on the server. Include children to follow two levels of the task tree."],
  items: ["Review queue", "Sorting & pagination", "Find reviewed or pending entries across the selected books. The second sort key keeps rows with the same date in a stable order."],
  audit: ["Audit trail", "Scoped history", "Reviews, reconciliations and task completions create events. Try completing a task, then return to see the action here."],
};
type Example = keyof typeof examples;
type Query = Record<string, string>;
type Document = {
  data: {type: string; id: string}[];
  included?: {type: string; id: string}[];
  meta?: { count?: number; total?: number };
  links?: { next?: string | null };
};
const resources = { documents: "Document", books: "Client", periods: "Client", tasks: "Task", items: "Item", audit: "AuditEvent" };
const sorts = { documents: "id", books: "id", periods: "id", tasks: "title", items: "dated", audit: "created" };
const options = {
  tasks: [["open", "Open"], ["in_progress", "In progress"], ["done", "Done"]],
  items: [["pending", "Pending"], ["reviewed", "Reviewed"]],
};

export default function ApiExplorer({ clients }: { clients: AuthClient[] }) {
  const [example, choose] = useState<Example>("documents");
  return <section className="explorer" aria-label="API explorer">
    <div className="explorerTitle">
      <div><h1>API explorer</h1><p>Run live JSON:API requests with your current client access.</p></div>
      <a href="/docs" target="_blank" rel="noreferrer">API documentation <Open /></a>
    </div>
    <div className="explorerGrid">
      <div className="examples" role="group" aria-label="Request examples">
        {(Object.keys(examples) as Example[]).map(name =>
          <button key={name} onClick={() => choose(name)} aria-pressed={name === example}>
            {examples[name][0]}<small>{examples[name][1]}</small>
          </button>)}
      </div>
      <ExamplePanel key={example} example={example} clients={clients} />
    </div>
  </section>;
}

function ExamplePanel({ example, clients }: { example: Example; clients: AuthClient[] }) {
  const provider = useDataProvider();
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(3);
  const [client, setClient] = useState(clients[0]?.id || "");
  const [desc, setDesc] = useState(["audit","items"].includes(example));
  const [filter, setFilter] = useState("");
  const [nested, setNested] = useState(2);
  const [include, setInclude] = useState(true);
  const [revision, refresh] = useState(0);
  const [result, receive] = useState<{ path: string; data?: Document; error?: string; ms: number }>();
  const [name, feature, explanation] = examples[example];
  const resource = resources[example];
  const id = example === "periods" ? client : undefined;
  const action = example === "periods" ? "periods" : "";
  const sort = sorts[example];
  const query: Query = {
    sort: (desc ? "-" : "") + sort + (sort === "id" ? "" : ",id"),
    "page[limit]": String(size), "page[offset]": String(page * size),
  };
  if (example === "documents") {
    query["fields[Document]"] = "title,number,dated" + (include ? ",period,suppliers" : "");
    if (include) Object.assign(query, {
      include: "period.client,suppliers", "fields[Period]": "label,client",
      "fields[Supplier]": "name", "fields[Client]": "name",
    });
  } else if (example === "books") {
    Object.assign(query, { include: "periods.documents", "page[periods][limit]": "1",
      "page[documents][limit]": String(nested), "fields[Client]": "name,periods",
      "fields[Period]": "label,company,documents", "fields[Document]": "title,number,dated" });
  } else if (example === "periods") {
    query["fields[Period]"] = "company,label,cutoff";
  } else if (example === "tasks") {
    if (filter) query["filter[status]"] = filter;
    if (include) query.include = "children.children,client";
  } else if (example === "items") {
    query["fields[Item]"] = "title,dated,mark,version";
    if (filter) query["filter[mark]"] = filter;
  }
  const search = new URLSearchParams(query).toString();
  const path = "/api/" + resource + (id ? "/" + encodeURIComponent(id) : "") + "/" + action + "?" + search;
  const available = !action || !!id;
  useEffect(() => {
    if (!available) return;
    let active = true;
    const start = performance.now();
    receive(undefined);
    provider.execute(resource, { method: "GET", action, id, mode: "raw",
      query: Object.fromEntries(new URLSearchParams(search)) })
      .then(({ data }: { data: Document }) => {
        if (!Array.isArray(data?.data)) throw Error("Unexpected response");
        if (active) receive({ path, data, ms: Math.round(performance.now() - start) });
      })
      .catch(() => {
        if (active) receive({ path, error: "Could not load this query. Check API activity for the status, then retry.", ms: 0 });
      });
    return () => { active = false; };
  }, [action, available, id, path, provider, resource, revision, search]);
  const response = result?.path === path ? result : undefined;
  const body = response?.data;
  // Older Flask builds returned the page length even with a next link.
  // Show the total only when it is consistent with the current page.
  const total = body?.meta?.total ?? body?.meta?.count;
  const minimum = page * size + (body?.data.length ?? 0) + (body?.links?.next ? 1 : 0);
  const count = total != null && total >= minimum ? total : undefined;
  const next = !!body?.links?.next || (count != null && (page + 1) * size < count);
  const filters = example === "items" || example === "tasks" ? options[example] : null;
  return <section className="queryPanel">
    <h2>{name} <span>{feature}</span></h2>
    <p>{explanation}</p>
    {!available ? <p role="status">No clients assigned. Choose a different example or ask your administrator for access.</p> : <>
      <div className="queryOptions">
        {action && <label>Client<select value={client} onChange={e => { setClient(e.target.value); setPage(0); }}>
          {clients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select></label>}
        {filters && <label>Status<select value={filter} onChange={e => { setFilter(e.target.value); setPage(0); }}>
          <option value="">All statuses</option>
          {filters.map(([v,label]) => <option key={v} value={v}>{label}</option>)}
        </select></label>}
        <label>Sort by {sort}<select value={desc ? "desc" : "asc"} onChange={e => { setDesc(e.target.value === "desc"); setPage(0); }}>
          <option value="asc">Ascending</option><option value="desc">Descending</option>
        </select></label>
        <label>Page size<select value={size} onChange={e => { setSize(Number(e.target.value)); setPage(0); }}>
          {[1, 3, 5, 10].map(n => <option key={n}>{n}</option>)}
        </select></label>
        {example === "books" && <label>Documents per period<select value={nested} onChange={e => setNested(Number(e.target.value))}>
          {[1,2,3,5].map(n => <option key={n}>{n}</option>)}
        </select></label>}
        {["documents","tasks"].includes(example) && <label className="includeToggle">
          <input type="checkbox" checked={include} onChange={e => setInclude(e.target.checked)} /> Include related records
        </label>}
        <button className="runQuery" onClick={() => refresh(n => n + 1)}><Refresh />Run query</button>
      </div>
      <div className="queryUrl"><strong>GET</strong><code>{decodeURIComponent(path)}</code></div>
      {response?.error && <p role="alert">{response.error}</p>}
      {!response && <p role="status">Running query…</p>}
      {body && <div className="queryResult">
        <div className="querySummary">
          <span role="status"><b>{body.data.length}{count != null ? " of " + count : ""}</b> records{count == null ? " on this page" : ""} · <b>{body.included?.length ?? 0}</b> included · {response.ms} ms</span>
          <div>
            <button disabled={!page} aria-label="Previous result page" onClick={() => setPage(page - 1)}><ChevronLeft /></button>
            Page {page + 1}
            <button disabled={!next} aria-label="Next result page" onClick={() => setPage(page + 1)}><ChevronRight /></button>
          </div>
        </div>
        <pre tabIndex={0} aria-label="JSON:API response">{JSON.stringify(body, null, 2)}</pre>
      </div>}
    </>}
  </section>;
}
