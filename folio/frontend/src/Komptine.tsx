import { useState } from "react";
import { useDataProvider, useGetList } from "react-admin";
import { useQuery } from "@tanstack/react-query";
import Compare from "@mui/icons-material/CompareArrowsRounded";
import Download from "@mui/icons-material/DownloadOutlined";
import type { Row } from "./folio/resources";
import type { ComparisonProps } from "./folio/runtime";
import "./komptine.css";

type Amount = number | null;
const count = (n: number, noun: string, plural = noun + "s") =>
  n + " " + (n === 1 ? noun : plural);
type Draft = { name: string; label: string; size: number; sha256: string };
type Summary = {
  available: true;
  revision: string;
  period: string;
  cutoff: string;
  metrics: { label: string; value: string }[];
  issues: {
    severity: "blocked" | "warning" | "info";
    code: string;
    message: string;
  }[];
  matches: { document: string; movement: string; basis: string }[];
  vat: { grid: string; accounting_cents: Amount; komptine_cents: Amount }[];
  artifacts: Draft[];
};

export function Komptine({ period, linked, euro }: ComparisonProps) {
  const provider = useDataProvider();
  const id = String(period.id);
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["Period", id, "komptine", period.run],
    retry: false,
    queryFn: async (): Promise<Summary | { available: false }> => {
      const { data } = await provider.execute("Period", {
        id,
        action: "komptine",
        method: "GET",
        args: { expected_run: period.run },
      });
      return data;
    },
  });
  const [busy, setBusy] = useState<number | null>(null);
  const [failure, setFailure] = useState(false);
  const [limit, setLimit] = useState(12);
  // The dashboard now reads only outstanding invoice labels. Resolve the
  // comparison links for the visible pairs against the same period.
  const codes = data?.available
    ? [...new Set(data.matches.slice(0, limit).flatMap(m => [m.document, m.movement]))]
    : [];
  const links = useGetList<Row>("Document", {
    filter: { period_id: id, code: codes.join(",") },
    sort: { field: "id", order: "ASC" },
    pagination: { page: 1, perPage: Math.max(1, codes.length) },
  }, { enabled: codes.length > 0 });
  if (isPending) return <small role="status">Checking comparison…</small>;
  if (isError)
    return (
      <section className="panel comparison" role="alert">
        <div className="comparisonHead">
          Could not verify the Komptine comparison for this run.
          <button onClick={() => refetch()}>Retry</button>
        </div>
      </section>
    );
  if (!data.available) return null;

  const { revision, metrics, issues, matches, vat, artifacts } = data;
  const blocked = issues.filter((item) => item.severity === "blocked").length;
  const records = new Map(
    (links.data ?? [])
      .filter((r) => String(r.period_id) === id && r.category === "document")
      .map((r) => [r.code, r]),
  );
  function reference(code: string) {
    const row = records.get(code);
    if (!row) return <span>{code}</span>;
    return (
      <button onClick={() => linked(row)}>
        {row.title || row.number || code}
        <small>
          {[row.number, row.dated, code].filter(Boolean).join(" · ")}
        </small>
      </button>
    );
  }
  async function download(draft: Draft, slot: number) {
    setBusy(slot);
    setFailure(false);
    try {
      const { data } = await provider.execute("Period", {
        id,
        action: "komptine_draft",
        method: "GET",
        args: { expected_run: period.run, slot, digest: draft.sha256 },
      });
      const bytes = Uint8Array.from(atob(data.content), (c) => c.charCodeAt(0));
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob([bytes], { type: "application/octet-stream" }),
      );
      link.download = draft.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch {
      setFailure(true);
    } finally {
      setBusy(null);
    }
  }
  return (
    <section className="panel comparison" aria-label="Komptine comparison">
      <div className="comparisonHead">
        <h3>
          <Compare /> Komptine comparison
        </h3>
        <small>
          {data.period} · Through {data.cutoff} · Revision {revision.slice(0, 8)}
        </small>
      </div>
      <p>For review only. The figures above and your books stay unchanged.</p>
      {metrics.length > 0 && (
        <dl>
          {metrics.map((metric, i) => (
            <div key={i}>
              <dt>{metric.label}</dt>
              <dd>{metric.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <details>
        <summary>
          Review comparison{" "}
          {blocked > 0 && <b className="blocked">{blocked} blocked </b>}
          <small>
            {count(issues.length, "check")} · {count(vat.length, "VAT grid")} ·{" "}
            {count(matches.length, "proposed match", "proposed matches")} ·{" "}
            {count(artifacts.length, "draft")}
          </small>
        </summary>
        {issues.length > 0 && (
          <ul aria-label="Checks">
            {issues.map(({ severity, code, message }, i) => (
              <li key={i}>
                <b className={severity}>{severity}</b>
                <span>
                  {message} <small>{code}</small>
                </span>
              </li>
            ))}
          </ul>
        )}
        {vat.length > 0 && (
          <div className="vatRows">
            <table>
              <caption>VAT by grid</caption>
              <thead>
                <tr>
                  <th>Grid</th>
                  <th>Accounting</th>
                  <th>Komptine</th>
                  <th>Komptine − Accounting</th>
                </tr>
              </thead>
              <tbody>
                {vat.map(({ grid, accounting_cents: a, komptine_cents: b }, i) => {
                  const delta = a === null || b === null ? null : b - a;
                  return (
                    <tr key={i}>
                      <th scope="row">{grid}</th>
                      <td data-column="Accounting">{euro(a)}</td>
                      <td data-column="Komptine">{euro(b)}</td>
                      <td
                        data-column="Komptine − Accounting"
                        className={delta ? "warning" : ""}
                      >
                        {euro(delta)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {matches.length > 0 && (
          <>
            <h4>Proposed matches</h4>
            {links.error && <p role="alert">Could not load links.{" "}
              <button onClick={() => links.refetch()}>Retry</button>
            </p>}
            <ul aria-label="Proposed matches">
              {matches.slice(0, limit).map((match, i) => (
                <li className="matchPair" key={i}>
                  <div>
                    <small>Document</small>
                    {reference(match.document)}
                  </div>
                  <div>
                    <small>Movement</small>
                    {reference(match.movement)}
                  </div>
                  <span>{match.basis}</span>
                </li>
              ))}
            </ul>
            {matches.length > limit && (
              <button onClick={() => setLimit(limit + 12)}>
                Show more matches ({matches.length - limit} left)
              </button>
            )}
          </>
        )}
        {artifacts.length > 0 && (
          <>
            <h4>Download drafts</h4>
            <div className="drafts">
              {artifacts.map((draft, i) => (
                <button
                  key={i}
                  onClick={() => download(draft, i)}
                  disabled={busy !== null}
                >
                  <Download />
                  {busy === i ? "Verifying…" : draft.label}
                  <small>
                    {draft.name.split(".").pop()?.toUpperCase()} ·{" "}
                    {Math.ceil(draft.size / 1024)} KB
                  </small>
                </button>
              ))}
            </div>
            {failure && (
              <p role="alert">
                Could not verify the draft.{" "}
                <button
                  onClick={() => {
                    setFailure(false);
                    refetch();
                  }}
                >
                  Reload comparison
                </button>
              </p>
            )}
          </>
        )}
        {!issues.length && !vat.length && !matches.length && !artifacts.length && (
          <p>No additional checks or drafts for this run.</p>
        )}
      </details>
    </section>
  );
}
