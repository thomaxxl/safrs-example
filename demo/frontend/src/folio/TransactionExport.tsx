import { useState } from "react";
import { useDataProvider } from "react-admin";
import type { Row } from "./resources";

export function TransactionExport({
  rows,
  selected,
  select,
}: {
  rows: Row[];
  selected: Set<string>;
  select: (value: Set<string>) => void;
}) {
  const provider = useDataProvider();
  const [busy, setBusy] = useState(false);
  const [statements, include] = useState(false);
  const [error, warn] = useState("");
  const picked = rows.filter((r) => selected.has(r.id));
  const all = rows.length > 0 && picked.length === rows.length;
  async function download() {
    setBusy(true);
    warn("");
    try {
      const { data } = await provider.execute("Period", {
        id: String(picked[0].period_id),
        action: "export_ubl",
        args: { ids: picked.map((r) => Number(r.id)), statements },
      });
      const content = Uint8Array.from(atob(data.content), (c) =>
        c.charCodeAt(0),
      );
      const a = document.createElement("a");
      a.href = URL.createObjectURL(
        new Blob([content], { type: "application/zip" }),
      );
      a.download = "transactions-ubl.zip";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    } catch {
      warn(
        "Export failed. Check source files and dates, or select a smaller batch.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="exportBar">
      <label>
        <input
          type="checkbox"
          checked={all}
          disabled={!rows.length}
          onChange={() => select(new Set(all ? [] : rows.map((r) => r.id)))}
        />{" "}
        Select all filtered
      </label>
      {picked.length > 0 && (
        <label>
          <input
            type="checkbox"
            checked={statements}
            onChange={(e) => include(e.target.checked)}
          />{" "}
          Include full statements (other transactions too)
        </label>
      )}
      <button
        className="save"
        disabled={!picked.length || busy || picked.length > 1000}
        title="UBL 2.1 remittance advice and linked documents"
        onClick={download}
      >
        {busy ? "Preparing ZIP…" : "Export UBL · " + picked.length}
      </button>
      {picked.length > 1000 && <span>Select up to 1,000 transactions</span>}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
