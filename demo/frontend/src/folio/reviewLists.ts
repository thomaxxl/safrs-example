import { useEffect, useMemo, useRef, useState } from "react";
import { useDataProvider, type DataProvider } from "react-admin";
import type { SafrsDataProvider } from "safrs-jsonapi-client";
import type { Row } from "./resources";
import { useRuntime } from "./runtime";

// Keep all scalar fields used by the inspector, search, and versioned writes.
// The selected record's includes are fetched separately by Inspect.
export const rowFields = [
  "period_id", "category", "trade", "code", "kind", "dated", "title", "number",
  "filename", "media", "cents", "currency", "bank_status", "payable", "paid_eur",
  "state", "mark", "note", "version", "related",
] satisfies (keyof Row)[];

type Provider = DataProvider & Pick<SafrsDataProvider, "execute">;
type Source = { provider: Provider; period: string; resource: string; supplierRow: string };
type Page = {
  source: Source;
  rows: Row[];
  ready: number;
  total?: number;
  complete: boolean;
  failed: boolean;
  restart?: boolean;
  expires: number;
};
type Counts = { total: number; reviewed: number; kinds: string[] };
type Summary = { documents: Counts; queue: Counts };

class InconsistentPages extends Error {}

async function queuePage(source: Source, offset: number, limit: number, signal: AbortSignal) {
  // getList encodes filter[name] only. The provider's GET action with an
  // empty suffix targets the same collection and supports a grouped filter.
  const { data, meta } = await source.provider.execute<Row[]>("Document", {
    action: "", method: "GET", signal,
    query: {
      filter: JSON.stringify({ and: [
        { name: "period_id", op: "eq", val: Number(source.period) },
        { name: "related", op: "gt", val: 0 },
      ] }),
      sort: "-dated",
      page: { offset, limit },
      fields: { Document: rowFields },
    },
  });
  const counts = meta as { total?: number; count?: number } | undefined;
  if (data.some(row => String(row.period_id) !== source.period || !(row.related > 0)))
    throw Error("Unexpected queue membership");
  return { data, total: counts?.total ?? counts?.count };
}

async function nextPage(page: Page, signal: AbortSignal, fullList = false) {
  const { source } = page;
  const { provider, resource, period } = source;
  const offset = page.rows.length;
  const ordered = !fullList && ["Document", "Queue", "Income", "Costs"].includes(resource);
  // Grow 125, 125, 250, 500. Every offset is an exact page boundary.
  const perPage = source.supplierRow ? 1 : ordered ? Math.min(500, Math.max(125, offset)) : 500;
  const { data, total } = resource === "Queue"
    ? await queuePage(source, offset, perPage, signal)
    : await provider.getList<Row>(source.supplierRow ? "Document" : resource, {
        filter: {
          period_id: period,
          ...(resource === "Item" ? { category: "report" } : {}),
          ...(source.supplierRow ? { id: source.supplierRow } : {}),
        },
        sort: ordered ? { field: "dated", order: "DESC" } : { field: "id", order: "ASC" },
        pagination: { page: offset / perPage + 1, perPage },
        meta: resource === "Transaction"
          ? { include: ["suppliers"], fields: { Transaction: [...rowFields, "suppliers"], Supplier: ["name"] } }
          : { fields: rowFields },
        signal,
      });
  const rows = page.rows.concat(data);
  if (total == null || rows.length > total || (page.total != null && page.total !== total) ||
      (rows.length < total && data.length !== perPage) ||
      new Set(rows.map(row => row.id)).size !== rows.length)
    throw new InconsistentPages("Inconsistent review pages");
  const complete = rows.length === total;
  let ready = rows.length;
  // The backend orders by date then ID. localeCompare on number and title
  // can reorder an entire day, so never expose a day split across requests.
  if (ordered && !complete) {
    const boundary = rows[ready - 1].dated;
    while (ready && rows[ready - 1].dated === boundary) ready--;
  }
  return { ...page, rows, ready, total, complete };
}

function emptyPage(source: Source): Page {
  return { source, rows: [], ready: 0, complete: false, failed: false, expires: Date.now() + 30_000 };
}

async function gallery(page: Page, signal: AbortSignal) {
  // Both sources participate in one ordering and the lightbox needs the
  // entire result. Fetch them concurrently, preserving the original tie order.
  const groups = await Promise.all(["Document", "Item"].map(async resource => {
    let part = emptyPage({ ...page.source, resource });
    while (!part.complete && !signal.aborted) part = await nextPage(part, signal, true);
    return part.rows;
  }));
  const rows = groups.flat();
  return { ...page, rows, ready: rows.length, complete: true, total: rows.length };
}

export function useReviewRows(
  resource: string,
  period: string,
  limit: number,
  choice: string,
  inScope: (row: Row) => boolean,
  scan: boolean,
) {
  const runtime = useRuntime();
  // Local launch keys can be replaced by restarting the server. Always
  // request a fresh page there. Demo cache hits revalidate the session first.
  const currentWorkspace = runtime.mode === "demo" ? runtime.currentWorkspace : null;
  const provider = useDataProvider<Provider>();
  const supplierRow = resource === "Supplier" ? choice : "";
  const source = useMemo(() => ({ provider, period, resource, supplierRow }), [provider, period, resource, supplierRow]);
  const paged = resource === "Document" || resource === "Queue";
  const enabled = !!period && !!resource && (resource !== "Supplier" || !!supplierRow);
  const [state, set] = useState<Page>();
  const [revision, bump] = useState(0);
  const [counts, setCounts] = useState<{ source: Source; revision: number; value: Counts }>();
  // Owned by this mounted, authenticated workspace. Keep only the two exact
  // queries for the current period. Never reuse across providers or writes.
  const cache = useRef(new Map<string, Page>());
  useEffect(() => {
    for (const [key, entry] of cache.current) {
      if (entry.source.provider !== provider || entry.source.period !== period || entry.expires <= Date.now())
        cache.current.delete(key);
    }
    const saved = cache.current.get(resource);
    if (!currentWorkspace || !saved || !enabled) {
      set(enabled ? emptyPage(source) : undefined);
      return;
    }
    // A login or assignment can change in another tab. Don't flash a
    // previous user's records while waiting for the server to confirm scope.
    const controller = new AbortController();
    const { signal } = controller;
    currentWorkspace(signal).then(() => {
      if (!signal.aborted) set(cache.current.get(resource) === saved && saved.expires > Date.now()
        ? { ...saved, source } : emptyPage(source));
    }).catch(() => {
      if (signal.aborted) return;
      cache.current.clear();
      set({ ...emptyPage(source), failed: true });
    });
    return () => controller.abort();
  }, [source]);
  const page = state?.source === source ? state : undefined;
  // Only a committed page may enter the cache. A superseded response can
  // resolve just as a local write invalidates (and replaces) the active page.
  useEffect(() => {
    if (currentWorkspace && paged && page && !page.failed && page.total != null && page.expires > Date.now())
      cache.current.set(resource, page);
  }, [page]);
  const complete = !!page?.complete;
  const rows = useMemo(() => page?.rows.slice(0, page.ready) ?? [], [page]);
  const summary = counts?.source === source && counts.revision === revision ? counts.value : undefined;
  const need = !complete && (!paged || scan || rows.filter(inScope).length < limit ||
    (!!choice && !rows.some(row => row.id === choice)));
  const loading = enabled && need && !page?.failed;

  function accessLost(error: unknown) {
    const status = (error as { status?: number } | null)?.status;
    if (status !== 401 && status !== 403) return false;
    cache.current.clear();
    setCounts(undefined);
    set(old => old?.source === source ? { ...emptyPage(source), failed: true } : old);
    return true;
  }

  useEffect(() => {
    if (!page || !loading) return;
    const controller = new AbortController();
    const { signal } = controller;
    const load = resource === "Gallery" ? gallery : nextPage;
    load(page, signal).then(result => {
      if (signal.aborted) return;
      set(old => old === page ? result : old);
    }).catch(error => {
      if (!signal.aborted && !accessLost(error)) {
        cache.current.delete(resource);
        set(old => old === page ? { ...page, failed: true, restart: error instanceof InconsistentPages } : old);
        controller.abort();
      }
    });
    return () => controller.abort();
  }, [page, loading]);

  const [failedSource, failSummary] = useState<Source>();
  const summaryFailed = failedSource === source && !complete;
  // Start the list first. Small periods can compute the totals locally.
  const needsSummary = paged && !!page?.total && !complete;
  useEffect(() => {
    if (!needsSummary) return;
    const controller = new AbortController();
    const { signal } = controller;
    failSummary(undefined);
    provider.execute<Summary>("Period", {
      id: period, action: "document_summary", method: "GET", signal,
    }).then(({ data }) => {
      if (!signal.aborted) setCounts({
        source, revision, value: resource === "Queue" ? data.queue : data.documents,
      });
    }).catch(error => { if (!signal.aborted && !accessLost(error)) failSummary(source); });
    return () => controller.abort();
  }, [source, revision, needsSummary]);

  function updateRows(transform: (rows: Row[]) => Row[]) {
    cache.current.clear();
    bump(value => value + 1);
    set(old => old && { ...old, rows: transform(old.rows), expires: 0 });
  }
  function retry() {
    if (page?.restart) {
      set(emptyPage(source));
      bump(value => value + 1);
      return;
    }
    if (page?.failed) set({ ...page, failed: false });
    if (summaryFailed) bump(value => value + 1);
  }
  return {
    rows, loading, complete, summary, revision, retry, updateRows,
    total: page?.total, loaded: page?.rows.length ?? 0,
    failed: !!page?.failed, summaryFailed,
  };
}
