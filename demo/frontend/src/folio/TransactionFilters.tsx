import { useRef, useState } from "react";
import Filter from "@mui/icons-material/FilterListRounded";
import Close from "@mui/icons-material/CloseRounded";
import type { Row } from "./resources";

export const settledStates = [
  "Invoice matched",
  "Receipt matched",
  "VAT settlement",
  "Withholding tax settlement",
  "Bank fees",
  "Social contributions",
  "Visa settlement",
  "Refund linked",
  "Documents linked",
];
export const needsReview = (r: Row) => !settledStates.includes(r.state);

export const emptyFilters = {
  source: "",
  review: "",
  reconciliation: "",
  needs: false,
  start: "",
  end: "",
  minimum: "",
  maximum: "",
  otherDates: false,
};
type Filters = typeof emptyFilters;
type Scope = (row: Row) => boolean;

function cents(input: string) {
  const value = input.trim().replace("−", "-").replace(",", ".");
  if (!value) return null;
  if (!/^[+-]?(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(value)) return NaN;
  const [whole, fraction = ""] = value.replace(/^[+-]/, "").split(".");
  const n = Number(whole + fraction.padEnd(2, "0"));
  return Number.isSafeInteger(n) ? (value.startsWith("-") ? -n : n) : NaN;
}

export function transactionResults(rows: Row[], f: Filters, inPeriod: Scope) {
  const min = cents(f.minimum),
    max = cents(f.maximum);
  const error =
    f.start && f.end && f.start > f.end
      ? "End date must be on or after start date."
      : Number.isNaN(min) || Number.isNaN(max)
        ? "Enter amounts with up to two decimal places."
        : min !== null && max !== null && min > max
          ? "Maximum amount must be at least the minimum."
          : "";
  const scoped = rows.filter(
    (r) =>
      (f.otherDates || inPeriod(r)) &&
      (!f.review || f.review === r.mark) &&
      (!f.start || (r.dated && r.dated >= f.start)) &&
      (!f.end || (r.dated && r.dated <= f.end)) &&
      (min === null || (r.cents !== null && r.cents >= min)) &&
      (max === null || (r.cents !== null && r.cents <= max)),
  );
  const source = scoped.filter((r) => !f.source || r.kind === f.source);
  const counts = new Map<string, number>();
  for (const name of [
    "Missing support",
    "Check match",
    "Owner transfer",
    ...settledStates,
    ...rows.map((r) => r.state),
    f.reconciliation,
  ]) {
    if (name) counts.set(name, 0);
  }
  for (const r of source)
    if (r.state) counts.set(r.state, (counts.get(r.state) ?? 0) + 1);
  const visible = source.filter(
    (r) =>
      (!f.needs || needsReview(r)) &&
      (!f.reconciliation || f.reconciliation === r.state),
  );
  return { visible, scoped, source, counts, error };
}

const stateLabel = (state: string) =>
  state === "Missing support" ? "Unaccounted" : state;
const sources = [
  ["", "All"],
  ["bank", "Bank"],
  ["visa", "Visa"],
];

export function TransactionFilters({
  value,
  apply,
  rows,
  inPeriod,
  limited,
}: {
  value: Filters;
  apply: (value: Filters) => void;
  rows: Row[];
  inPeriod: Scope;
  limited: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState(value);
  const edit = (changes: Partial<Filters>) =>
    setDraft((old) => ({ ...old, ...changes }));
  const { visible, scoped, source, counts, error } = transactionResults(
    rows,
    draft,
    inPeriod,
  );
  const active = Object.values(value).filter(Boolean).length;
  return (
    <>
      <button
        type="button"
        className="txFilterButton"
        aria-haspopup="dialog"
        aria-label="Transaction filters"
        data-active={active > 0}
        onClick={() => {
          setDraft(value);
          dialog.current?.showModal();
        }}
      >
        <Filter /> Filters {active > 0 && <b>{active}</b>}
      </button>
      <dialog
        ref={dialog}
        className="txDialog"
        aria-labelledby="txFilterHeading"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!error) {
              dialog.current?.close();
              apply(draft);
            }
          }}
        >
          <div className="txDialogTitle">
            <Filter />
            <h2 id="txFilterHeading">Transaction filters</h2>
            <button
              type="button"
              aria-label="Close filters"
              onClick={() => dialog.current?.close()}
            >
              <Close />
            </button>
          </div>
          <div className="txDialogBody">
            <fieldset>
              <legend>Source</legend>
              <div className="txSources">
                {sources.map(([key, label]) => (
                  <button
                    type="button"
                    key={key}
                    aria-pressed={draft.source === key}
                    onClick={() => edit({ source: key })}
                  >
                    {label} ·{" "}
                    {scoped.filter((r) => !key || r.kind === key).length}
                  </button>
                ))}
              </div>
            </fieldset>
            <div className="txPair">
              <label>
                Reconciliation type
                <select
                  aria-label="Reconciliation type"
                  value={draft.reconciliation}
                  onChange={(e) =>
                    edit({ reconciliation: e.target.value, needs: false })
                  }
                >
                  <option value="">All types · {source.length}</option>
                  {Array.from(counts, ([state, count]) => (
                    <option key={state} value={state}>
                      {stateLabel(state)} · {count}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Review status
                <select
                  value={draft.review}
                  onChange={(e) => edit({ review: e.target.value })}
                >
                  <option value="">All statuses</option>
                  <option value="pending">Pending</option>
                  <option value="flagged">Flagged</option>
                  <option value="reviewed">Reviewed</option>
                </select>
              </label>
            </div>
            <label className="txCheck">
              <input
                type="checkbox"
                checked={draft.needs}
                onChange={(e) =>
                  edit({ needs: e.target.checked, reconciliation: "" })
                }
              />{" "}
              Needs attention · {source.filter(needsReview).length}
            </label>
            <div className="txPair">
              <label>
                Start date
                <input
                  type="date"
                  value={draft.start}
                  onChange={(e) => edit({ start: e.target.value })}
                />
              </label>
              <label>
                End date
                <input
                  type="date"
                  value={draft.end}
                  onChange={(e) => edit({ end: e.target.value })}
                />
              </label>
            </div>
            {limited && (
              <label className="txCheck">
                <input
                  type="checkbox"
                  checked={draft.otherDates}
                  onChange={(e) => edit({ otherDates: e.target.checked })}
                />{" "}
                Include other dates
              </label>
            )}
            <div className="txPair">
              <label>
                Min amount (€)
                <input
                  type="text"
                  placeholder="No minimum"
                  aria-describedby="txAmountHelp"
                  value={draft.minimum}
                  onChange={(e) => edit({ minimum: e.target.value })}
                />
              </label>
              <label>
                Max amount (€)
                <input
                  type="text"
                  placeholder="No maximum"
                  aria-describedby="txAmountHelp"
                  value={draft.maximum}
                  onChange={(e) => edit({ maximum: e.target.value })}
                />
              </label>
            </div>
            <small id="txAmountHelp">
              Payments are negative and deposits are positive. Both limits are
              inclusive.
            </small>
            {error && <p role="alert">{error}</p>}
          </div>
          <div className="txDialogActions">
            <button type="button" onClick={() => setDraft(emptyFilters)}>
              Reset
            </button>
            <button type="button" onClick={() => dialog.current?.close()}>
              Cancel
            </button>
            <button className="txApply" type="submit" disabled={!!error}>
              Apply filters{!error && " · " + visible.length}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}

export function FilterSummary({
  value,
  apply,
}: {
  value: Filters;
  apply: (filters: Filters) => void;
}) {
  const tags: Partial<Record<keyof Filters, string>> = {
    source: sources.find(([k]) => k === value.source)?.[1],
    review: value.review,
    reconciliation: stateLabel(value.reconciliation),
    needs: "Needs attention",
    start: "From " + value.start,
    end: "Through " + value.end,
    minimum: "Min €" + value.minimum,
    maximum: "Max €" + value.maximum,
    otherDates: "Include other dates",
  };
  const active = (Object.keys(tags) as (keyof Filters)[]).filter(
    (key) => value[key],
  );
  if (!active.length) return null;
  return (
    <div className="txSummary">
      {active.map((key) => (
        <button
          key={key}
          aria-label={"Remove " + tags[key]}
          onClick={() => apply({ ...value, [key]: emptyFilters[key] })}
        >
          {tags[key]}
          <Close />
        </button>
      ))}
      <button onClick={() => apply(emptyFilters)}>Clear filters</button>
    </div>
  );
}
