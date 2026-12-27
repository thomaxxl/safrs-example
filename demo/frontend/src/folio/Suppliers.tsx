import { useEffect, useState } from "react";
import { useDataProvider, type DataProvider } from "react-admin";
import type { SafrsDataProvider } from "safrs-jsonapi-client";
import { ProfileNotes } from "./ProfileNotes";
import { rowFields } from "./reviewLists";
import { dates, money, pretty, documentAmount, type Row } from "./resources";

type Supplier = {
  id: string;
  name: string;
  rules: string[];
  aliases: string[];
  document_count: number;
};

function complete(loaded: number, pageSize: number, total?: number) {
  if (total == null) return pageSize === 0;
  if (loaded === total) return true;
  if (!pageSize || loaded > total) throw Error("Incomplete supplier response");
  return false;
}

function useSuppliers(period: string) {
  const provider = useDataProvider();
  const [profiles, set] = useState<Supplier[]>([]);
  const [status, tell] = useState("Loading suppliers…");
  useEffect(() => {
    set([]);
    tell("Loading suppliers…");
    if (!period) return;
    const controller = new AbortController();
    const { signal } = controller;
    async function load() {
      const results: Supplier[] = [];
      for (let page = 1; !signal.aborted; page++) {
        const { data, total } = await provider.getList<Supplier>("Supplier", {
          filter: { period_id: period },
          sort: { field: "id", order: "ASC" },
          pagination: { page, perPage: 100 },
          meta: { fields: ["name", "aliases", "rules", "document_count"] },
          signal,
        });
        results.push(...data);
        if (complete(results.length, data.length, total)) break;
      }
      if (!signal.aborted) {
        set(
          results.sort(
            (a, b) =>
              b.document_count - a.document_count ||
              a.name.localeCompare(b.name),
          ),
        );
        tell("No matching suppliers.");
      }
    }
    load().catch(() => {
      if (!signal.aborted) tell("Could not load suppliers.");
    });
    return () => controller.abort();
  }, [period, provider]);
  return { profiles, status };
}

function SupplierRecords({
  period,
  supplierId,
  open,
}: {
  period: string;
  supplierId: string;
  open: (row: Row) => void;
}) {
  const provider =
    useDataProvider<DataProvider & Pick<SafrsDataProvider, "execute">>();
  const [records, setRecords] = useState<{ documents: Row[]; payments: Row[] }>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setRecords(undefined);
    setFailed(false);
    const controller = new AbortController();
    const { signal } = controller;
    async function related(action: "documents" | "transactions") {
      const resource = action === "documents" ? "Document" : "Transaction";
      const rows: Row[] = [];
      const seen = new Set<string>();
      while (!signal.aborted) {
        const { data, meta } = await provider.execute<Row[]>("Supplier", {
          id: supplierId,
          action,
          method: "GET",
          query: {
            filter: { period_id: period },
            sort: "id",
            page: { offset: rows.length, limit: 100 },
            fields: { [resource]: rowFields },
          },
          signal,
        });
        const counts = meta as { total?: number; count?: number } | undefined;
        const total = counts?.total ?? counts?.count;
        // Never present a truncated or overlapping page as a final count.
        for (const row of data) {
          if (seen.has(row.id)) throw Error("Overlapping supplier pages");
          seen.add(row.id);
          rows.push(row);
        }
        if (complete(rows.length, data.length, total)) break;
      }
      // The adapters differ for multi-key sorts on relationship lists.
      // Page by unique ID, then restore the date/code order of this profile.
      return rows.sort((a, b) => b.dated.localeCompare(a.dated) ||
        (a.code < b.code ? -1 : a.code > b.code ? 1 : 0));
    }
    Promise.all([related("documents"), related("transactions")])
      .then(([documents, payments]) => {
        if (!signal.aborted) setRecords({ documents, payments });
      })
      .catch(() => {
        if (!signal.aborted) setFailed(true);
        controller.abort();
      });
    return () => controller.abort();
  }, [period, provider, supplierId]);

  if (failed) return <p role="alert">Could not load supplier records.</p>;
  if (!records) return <p role="status">Loading supplier records…</p>;
  const { documents, payments } = records;
  const invoices = documents.filter((d) => d.kind === "purchase_invoice");
  const due = payments.filter((r) =>
    [
      "Missing support",
      "Missing DIGI main invoice",
      "Check DIGI main invoice",
    ].includes(r.state),
  );
  function record(r: Row) {
    return (
      <button className="vendorRow" key={r.id} onClick={() => open(r)}>
        <span>
          <b>{r.number || r.filename || r.title}</b>
          <small>
            {pretty(r.kind)} · {dates(r.dated)}
          </small>
        </span>
        <span>{r.bank_status || r.state || "Review"}</span>
        <span>
          <b>{documentAmount(r) || "—"}</b>
          {r.payable != null && r.payable !== r.cents && (
            <small>Payable {money(r.payable, r.currency)}</small>
          )}
        </span>
      </button>
    );
  }
  return (
    <>
      <div className="vendorStats">
        <span>{invoices.length} invoices</span>
        <span>{payments.length} transactions</span>
        <span>{due.length} without support</span>
      </div>
      {["Invoices", "Other documents"].map((heading, i) => {
        const group = i === 0
          ? invoices
          : documents.filter((d) => d.kind !== "purchase_invoice");
        return group.length ? (
          <div key={heading}>
            <h3>
              {heading} · {group.length}
            </h3>
            {group.map(record)}
          </div>
        ) : null;
      })}
      {payments.length > 0 && (
        <div>
          <h3>Bank and Visa · {payments.length}</h3>
          {payments.map(record)}
        </div>
      )}
    </>
  );
}

export function Suppliers({
  period,
  initialId,
  refresh = 0,
  open,
}: {
  period: string;
  initialId: string;
  refresh?: number;
  open: (row: Row) => void;
}) {
  const [selectedId, choose] = useState(initialId),
    [q, search] = useState("");
  const { profiles, status } = useSuppliers(period);
  const matches = profiles.filter((s) =>
    [s.name, ...s.aliases].some((n) =>
      n.toLowerCase().includes(q.trim().toLowerCase()),
    ),
  );
  const profile =
    matches.find((s) => String(s.id) === selectedId) || matches[0];
  return (
    <div className="directory">
      <section className="panel vendorList">
        <input
          aria-label="Search suppliers"
          placeholder="Search suppliers"
          value={q}
          onChange={(e) => search(e.target.value)}
        />
        <small>{matches.length} suppliers</small>
        <div>
          {matches.map((s) => (
            <button
              key={s.id}
              aria-pressed={profile === s}
              onClick={() => choose(String(s.id))}
            >
              <b>{s.name}</b>
              <span>{s.document_count}</span>
            </button>
          ))}
        </div>
      </section>
      {profile ? (
        <section className="panel vendor" key={profile.id}>
          <div className="vendorTop">
            <div>
              <small>Supplier profile</small>
              <h2>{profile.name}</h2>
            </div>
            <ProfileNotes
              key={profile.name}
              supplier={profile.name}
              period={period}
            />
          </div>
          {profile.aliases.length > 0 && (
            <p>Recognized aliases · {profile.aliases.join(", ")}</p>
          )}
          {profile.rules.length > 0 && (
            <details>
              <summary>Invoice and payment rules</summary>
              <ul>
                {profile.rules.map((rule) => (
                  <li key={rule}>{rule}</li>
                ))}
              </ul>
            </details>
          )}
          <SupplierRecords
            key={refresh}
            period={period}
            supplierId={profile.id}
            open={open}
          />
        </section>
      ) : (
        <p className="panel empty">{status}</p>
      )}
    </div>
  );
}
