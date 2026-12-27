import { useState } from "react";
import { useDataProvider, useGetList } from "react-admin";
import type { Row } from "./resources";

type Comment = { id: string; code: string; body: string; created: string };

export function RecordComments({
  row,
  clientId,
  draft,
  change,
}: {
  row: Row;
  clientId?: string;
  draft: string;
  change: (value: string) => void;
}) {
  const provider = useDataProvider();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [page, setPage] = useState(1);
  const { data, total, error, refetch } = useGetList<Comment>("Comment", {
    filter: clientId == null ? { code: row.code } : { code: row.code, client_id: clientId },
    sort: { field: "created", order: "DESC" },
    pagination: { page, perPage: 10 },
  });
  async function post() {
    setBusy(true);
    setFailed(false);
    try {
      await provider.execute("Item", {
        id: row.id,
        action: "add_comment",
        args: { body: draft.trim() },
      });
      change("");
      setPage(1);
      await refetch();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="comments">
      <summary>Comments{total ? " · " + total : ""}</summary>
      <small>Private to this workspace · kept across runs</small>
      <textarea
        aria-label="Comment"
        placeholder="Add a comment…"
        maxLength={4000}
        value={draft}
        disabled={busy}
        onChange={(e) => change(e.target.value)}
      />
      <button className="save" disabled={busy || !draft.trim()} onClick={post}>
        Add comment
      </button>
      {failed && <p role="alert">Could not save your comment. Try again.</p>}
      {error && <button onClick={() => refetch()}>Reload comments</button>}
      {data?.map((c) => (
        <article key={c.id}>
          <small>{new Date(c.created).toLocaleString()}</small>
          <p>{c.body}</p>
        </article>
      ))}
      {page > 1 && <button onClick={() => setPage(page - 1)}>Newer</button>}
      {(total ?? 0) > page * 10 && (
        <button onClick={() => setPage(page + 1)}>Older</button>
      )}
    </details>
  );
}
