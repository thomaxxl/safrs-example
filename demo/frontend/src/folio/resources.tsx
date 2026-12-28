import { useRuntime } from "./runtime";
import { useQueryClient } from "@tanstack/react-query";
import { RecordComments } from "./RecordComments";
import { TransactionExport } from "./TransactionExport";
import { createContext, Fragment, useContext } from "react";
import {
  TransactionFilters,
  FilterSummary,
  emptyFilters,
  transactionResults,
  needsReview,
  settledStates,
} from "./TransactionFilters";
import { Suppliers } from "./Suppliers";
import { rowFields, useReviewRows } from "./reviewLists";
import { Corrections } from "./Corrections";
import { ProfileNotes } from "./ProfileNotes";
import { Dashboard } from "./Dashboard";
import Overview from "@mui/icons-material/DashboardOutlined";
import Income from "@mui/icons-material/TrendingUpRounded";
import Costs from "@mui/icons-material/ShoppingBagOutlined";
import List from "@mui/icons-material/ViewListOutlined";
import Ledger from "@mui/icons-material/MenuBookOutlined";
import { useEffect, useState, useMemo, useRef } from "react";
import { useDataProvider, useGetOne, useGetList } from "react-admin";
import type { Schema } from "safrs-jsonapi-client";
import Menu from "@mui/material/Menu";
import MenuItem from "@mui/material/MenuItem";
import Inbox from "@mui/icons-material/InboxOutlined";
import Files from "@mui/icons-material/FolderOpenRounded";
import Flag from "@mui/icons-material/FlagOutlined";
import Done from "@mui/icons-material/CheckRounded";
import Check from "@mui/icons-material/CheckCircleRounded";
import Search from "@mui/icons-material/SearchRounded";
import Forward from "@mui/icons-material/ChevronRightRounded";
import Back from "@mui/icons-material/ChevronLeftRounded";
import Down from "@mui/icons-material/KeyboardArrowDownRounded";
import Calendar from "@mui/icons-material/CalendarTodayOutlined";
import Shield from "@mui/icons-material/VerifiedUserOutlined";
import Plus from "@mui/icons-material/AddRounded";
import Minus from "@mui/icons-material/RemoveRounded";
import Filter from "@mui/icons-material/TuneRounded";
import Expand from "@mui/icons-material/OpenInFullRounded";
import Close from "@mui/icons-material/CloseRounded";
import Rotate from "@mui/icons-material/RotateRightRounded";
import Paper from "@mui/icons-material/DescriptionOutlined";
import Receipt from "@mui/icons-material/ReceiptLongOutlined";
import Bank from "@mui/icons-material/AccountBalanceOutlined";
import Info from "@mui/icons-material/ErrorOutlineRounded";
import Accounts from "@mui/icons-material/BusinessRounded";
import Report from "@mui/icons-material/InsertChartOutlinedRounded";
import Grid from "@mui/icons-material/GridViewRounded";
import LinkIcon from "@mui/icons-material/LinkRounded";

export type Row = {
  bank_status?: string | null;
  paid_eur?: number | null;
  payable?: number | null;
  suppliers?: { id: string; name: string }[];
  id: string;
  media: string;
  trade: string;
  filename: string;
  period_id: number;
  category: string;
  code: string;
  kind: string;
  dated: string;
  title: string;
  number: string;
  cents: number | null;
  currency: string;
  mark: string;
  note: string;
  state: string;
  version: number;
  related: number;
};
type MatchResult = {
  id: string;
  status: string;
  version: number;
  movement: { id: string; state: string };
};
const MatchContext = createContext<((id: string, movement: string) => Promise<void>) | null>(null);
function useAcceptMatch() {
  const acceptMatch = useContext(MatchContext);
  if (!acceptMatch) throw Error("Accounting workspace required");
  return acceptMatch;
}
type ReviewRecord = Row & {
  documents?: Row[];
  findings?: Row[];
  transactions?: Row[];
  candidate_transactions?: Row[];
};
type Transaction = Row & {
  documents?: Row[];
  candidates?: Row[];
  linked_movements?: Row[];
};
type PaymentRef = {
  code: string;
  basis: string;
  allocated?: number;
  possible?: boolean;
};
type Detail = {
  id: string;
  fields: string;
  body: string;
  filename: string;
  preview: boolean;
  page: number;
};
type Period = {
  client_id?: string;
  run: string;
  metrics: string;
  id: string;
  company: string;
  private: boolean;
  label: string;
  cutoff: string;
};
type Media = { image: string; pages: number };
const sections = {
  dashboard: { label: "Dashboard", icon: Overview },
  queue: { label: "Review queue", icon: Inbox },
  income: { label: "Income", icon: Income },
  costs: { label: "Costs", icon: Costs },
  suppliers: { label: "Suppliers", icon: Accounts },
  transactions: { label: "Transactions", icon: Bank },
  documents: { label: "Documents", icon: Files },
  findings: { label: "Findings", icon: Flag },
  reports: { label: "Reports", icon: Report },
  gallery: { label: "Gallery", icon: Grid },
};
type Section = keyof typeof sections;
const navigation = [
  "dashboard", "review", "income", "costs", "suppliers", "transactions", "documents",
] as const;
const reviewSections: Section[] = ["queue", "findings", "reports"];
function initialSection(): Section {
  const view = new URLSearchParams(location.search).get("view");
  return (Object.keys(sections) as Section[]).find((key) => key === view) ?? "dashboard";
}

function ReviewMenu({ section, jump }: {
  section: Section;
  jump: (next: Section) => void;
}) {
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const close = () => setAnchor(null);
  useEffect(close, [section]);
  return (
    <>
      <button
        className={reviewSections.includes(section) ? "active" : ""}
        aria-haspopup="menu"
        aria-expanded={!!anchor}
        aria-controls={anchor ? "review-sections" : undefined}
        onClick={(event) => setAnchor(event.currentTarget)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setAnchor(event.currentTarget);
          }
        }}
      >
        <Inbox />
        Review
        <Down className="reviewChevron" />
      </button>
      <Menu
        anchorEl={anchor}
        open={!!anchor}
        onClose={close}
        slotProps={{
          list: { id: "review-sections", "aria-label": "Review" },
          paper: { className: "reviewMenu" },
        }}
      >
        {reviewSections.map((key) => {
          const { label, icon: Icon } = sections[key];
          return (
            <MenuItem
              key={key}
              selected={section === key}
              aria-current={section === key ? "page" : undefined}
              onClick={() => {
                close();
                jump(key);
              }}
            >
              <Icon fontSize="small" />
              {label}
            </MenuItem>
          );
        })}
      </Menu>
    </>
  );
}

const kinds: Record<string, string> = {
  sales_invoice: "Customer invoice",
  possible_income: "Possible customer invoice",
  present_unreadable: "Unreadable evidence",
  processing_blocked: "Blocked",
  purchase_invoice: "Supplier invoice",
  service_detail: "Third-party statement",
  usage_annex: "Usage annex",
  payment_receipt: "Payment receipt",

  ledger: "Ledger entry",
  pdf: "PDF",
  visa: "Visa",
  bank: "Bank",
  bank_statement: "Bank statement",
  blocked: "Blocked",
  needs_review: "Needs review",
  suspected_missing: "Unconfirmed support",
};
export const pretty = (s: string) =>
  kinds[s] || s.replaceAll("_", " ").replace(/^./, (x) => x.toUpperCase());
export const dates = (s: string, short = false) =>
  !s
    ? "—"
    : new Date(s + "T12:00:00").toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: short ? undefined : "numeric",
      });
export function money(c: number | null, code: string) {
  if (c == null) return "";
  return (
    (code === "EUR" ? "€" : code + " ") +
    (c / 100).toLocaleString("en-GB", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
  );
}
function icon(row: Row) {
  const Icon =
    row.category === "finding"
      ? Flag
      : row.category === "report"
        ? Report
        : row.kind === "receipt"
          ? Receipt
          : row.kind === "bank"
            ? Bank
            : row.kind === "ledger"
              ? Ledger
              : Paper;
  return (
    <span className={"docicon " + row.kind}>
      <Icon />
    </span>
  );
}
export function documentAmount(row: Row) {
  return row.paid_eur != null
    ? "Paid " + money(row.paid_eur, "EUR")
    : money(row.cents, row.currency);
}
function documentBadge(row: Row) {
  if (row.category !== "document") return null;
  const bank = row.bank_status;
  if (
    ["Duplicate copy", "Disputed total", "Possible duplicate"].includes(
      row.state,
    )
  )
    return { tone: "candidate", label: row.state };
  if (row.state === "Partially paid")
    return { tone: "candidate", label: "Partially paid" };
  if (row.state === "Settled") return { tone: "linked", label: "Settled" };
  if (
    bank &&
    [
      "Allocated",
      "Included in payment",
      "Document matched",
      "Usage linked",
      "Ride linked",
    ].includes(bank)
  )
    return { tone: "linked", label: bank };
  if (settledStates.includes(row.state))
    return { tone: "linked", label: row.state };
  if (row.state === "Owner transfer")
    return { tone: "owner", label: row.state };
  if (
    bank &&
    [
      "Possible match",
      "Multiple candidates",
      "Check currency",
      "Review first",
    ].includes(bank)
  )
    return { tone: "candidate", label: bank };
  if (row.state === "Check match")
    return { tone: "candidate", label: "Check match" };
  if (bank === "Cash") return null;
  if (row.state === "Open") return { tone: "open", label: "Open" };
  if (row.state === "Missing support" || bank === "No match")
    return { tone: "open", label: "Unaccounted" };
  if (bank === "Missing date" || bank === "No statement")
    return { tone: "open", label: bank };
  return null;
}

function Tile({ row, open }: { row: Row; open: () => void }) {
  const badge = documentBadge(row);
  const ref = useRef<HTMLButtonElement>(null);
  const provider = useDataProvider();
  const [src, setSrc] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        provider
          .execute("Item", {
            action: "preview",
            method: "GET",

            id: row.id,
            // Gallery tiles represent the file, even when evidence starts later.
            args: { thumbnail: true, page: 1 },
            signal: abort.signal,
          })
          .then(({ data }: { data: Media }) =>
            setSrc("data:image/jpeg;base64," + data.image),
          )
          .catch(() => setSrc("error"));
      },
      { rootMargin: "180px" },
    );
    observer.observe(ref.current!);
    return () => {
      observer.disconnect();
      abort.abort();
    };
  }, [row.id, provider]);
  return (
    <button className="tile" ref={ref} onClick={open} title={row.filename}>
      <span className="thumb">
        {badge && (
          <span className={"txnState galleryState " + badge.tone}>
            {badge.tone === "linked" && <Check />}
            {badge.label}
          </span>
        )}
        {src === "error" ? (
          "Preview unavailable"
        ) : src ? (
          <img src={src} alt={row.filename} />
        ) : (
          <Paper />
        )}
        <small className={row.media}>
          {row.media === "pdf"
            ? "PDF"
            : row.filename.split(".").pop()?.toUpperCase()}
        </small>
      </span>
      <span className="caption">
        <b>{row.title}</b>
        <small>
          {pretty(row.kind)}
          {row.number ? " · " + row.number : ""}
        </small>
        <span>
          {row.dated ? dates(row.dated) : row.filename}
          <b>{documentAmount(row)}</b>
        </span>
      </span>
    </button>
  );
}
function Lightbox({
  rows,
  index,
  select,
  go,
}: {
  rows: Row[];
  index: number;
  select: (i: number) => void;
  go: (r: Row) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const row = rows[index];
  const { data, error } = useGetOne<Detail>("Detail", { id: row.id });
  const fields = data && JSON.parse(data.fields);
  const review: BankMatch | undefined = fields?.bank_review;
  const panel =
    review &&
    (canMatch(review.status) ||
      ["Document matched", "Usage linked", "Ride linked"].includes(
        review.status,
      ));
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={panel ? "matchDialog" : undefined}
      aria-label="Document preview"
      onCancel={() => select(-1)}
      onClick={(e) => {
        if (e.target === ref.current) select(-1);
      }}
      onKeyDown={(e) => {
        if (e.target instanceof HTMLInputElement) return;
        if (e.key === "ArrowLeft" && index > 0) select(index - 1);
        if (e.key === "ArrowRight" && index + 1 < rows.length)
          select(index + 1);
      }}
    >
      <div className="light">
        <div className="bar">
          <div className="controls">
            <button
              title="Previous document"
              disabled={!index}
              onClick={() => select(index - 1)}
            >
              <Back />
            </button>
            {index + 1} of {rows.length}
            <button
              title="Next document"
              disabled={index + 1 === rows.length}
              onClick={() => select(index + 1)}
            >
              <Forward />
            </button>
          </div>
          <strong>{row.title}</strong>
          <button className="save" onClick={() => go(row)}>
            Open review
          </button>
          <button title="Close preview" onClick={() => select(-1)}>
            <Close />
          </button>
        </div>
        {data ? (
          <div className="previewBody">
            <Viewer
              key={row.id}
              row={row}
              detail={data}
              modal
              sideMatch={panel}
            />
            {panel && review && (
              <aside
                key={row.id}
                className="matchPanel"
                aria-label="Bank match"
              >
                <h2>Bank match</h2>
                <BankComparison
                  row={row}
                  review={review}
                  payable={fields.payable}
                  autoSearch
                />
              </aside>
            )}
          </div>
        ) : (
          <p className="empty">{error ? "Preview unavailable" : "Opening…"}</p>
        )}
      </div>
    </dialog>
  );
}

type BankMatch = {
  status: string;
  reason: string;
  matches: Array<{
    id: string;
    kind: string;
    date: string;
    value_date?: string;
    amount: number;
    currency: string;
    payee?: string;
    communication?: string;
    description?: string;
    reference?: string;
    row?: number;
    account?: string;
    basis: string;
    allocated?: number;
  }>;
};

function canMatch(status: string) {
  return [
    "Possible match",
    "Multiple candidates",
    "No match",
    "Check currency",
    "Missing date",
    "No statement",
  ].includes(status);
}

function BankComparison({
  autoSearch = false,
  row,
  review,
  payable,
}: {
  row: Row;
  review: BankMatch;
  autoSearch?: boolean;
  payable?: number;
}) {
  const provider = useDataProvider();
  const acceptMatch = useAcceptMatch();
  const [picked, pick] = useState("");
  const [busy, wait] = useState(false);
  const [failure, warn] = useState("");
  const [search, query] = useState("");
  const [open, show] = useState(false);
  const [rows, setRows] = useState<Row[]>();
  const possible = canMatch(review.status);
  useEffect(() => {
    if (autoSearch && possible && !review.matches.length) void load();
  }, [autoSearch, possible, row.id, review.matches.length]);
  async function load() {
    show(true);
    warn("");
    if (rows) return;
    try {
      const list: Row[] = [];
      for (let page = 1; ; page++) {
        const { data, total } = await provider.getList<Row>("Transaction", {
          filter: { period_id: row.period_id },
          sort: { field: "dated", order: "DESC" },
          pagination: { page, perPage: 500 },
        });
        list.push(...data);
        if (!data.length || list.length >= (total ?? Infinity)) break;
      }
      const amount = payable ?? row.cents;
      const gap = (t: Row) =>
        amount == null || t.cents == null || t.currency !== row.currency
          ? Infinity
          : Math.abs(Math.abs(t.cents) - Math.abs(amount));
      const days = (t: Row) =>
        row.dated && t.dated
          ? Math.abs(Date.parse(t.dated) - Date.parse(row.dated))
          : Infinity;
      setRows(
        list
          .sort((a, b) => gap(a) - gap(b) || days(a) - days(b))
          .filter(
            (t) =>
              ["Missing support", "Check match"].includes(t.state) &&
              !review.matches.some((m) => m.id === t.code),
          ),
      );
    } catch {
      warn("Could not load open transactions. Try again.");
      show(false);
    }
  }
  async function accept() {
    if (!picked || busy) return;
    wait(true);
    warn("");
    try {
      await acceptMatch(row.id, picked);
    } catch {
      warn(
        "Could not accept this match. Reload to check if either record already has a match.",
      );
    } finally {
      wait(false);
    }
  }
  const options = rows?.filter((t) =>
    [t.title, t.number, t.dated, ((t.cents ?? 0) / 100).toFixed(2)]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase().replace(",", ".")),
  );
  const selected = review.matches.find((m) => m.id === picked);
  const alternative = rows?.find((t) => t.code === picked);
  function radio(code: string) {
    return (
      <input
        type="radio"
        name={"movement-" + row.id}
        checked={picked === code}
        disabled={busy}
        onChange={() => pick(code)}
      />
    );
  }
  return (
    <div className="bankComparison">
      <h3>{review.status}</h3>
      <p>{review.reason}</p>
      <div className="bankLine">
        <span>Document · {row.dated ? dates(row.dated) : "Date unknown"}</span>
        <b>
          {row.cents == null
            ? row.kind === "usage_annex"
              ? "Usage only"
              : "Total unconfirmed"
            : money(row.cents, row.currency)}
        </b>
      </div>
      {row.paid_eur != null && (
        <div className="bankLine">
          <span>Paid by bank</span>
          <strong>{money(row.paid_eur, "EUR")}</strong>
        </div>
      )}
      {payable != null && payable !== row.cents && (
        <div className="bankLine">
          <span>Total payable</span>
          <strong>{money(payable, row.currency)}</strong>
        </div>
      )}
      {review.matches.map((m) => (
        <article key={m.id} className={picked === m.id ? "picked" : ""}>
          {possible && <label>{radio(m.id)} Select this transaction</label>}
          <div className="bankLine">
            <span>
              {m.kind === "visa" ? "Visa" : "Bank"} · {dates(m.date)} ·{" "}
              {m.amount < 0 ? "Debit" : "Credit"}
            </span>
            <strong>{money(m.amount, m.currency)}</strong>
          </div>
          <h4>{m.payee || m.description || "Bank movement"}</h4>
          {m.payee && m.communication && <p>{m.communication}</p>}
          <div className="bankBasis">
            {m.allocated != null
              ? "Allocated " + money(m.allocated, m.currency) + " · "
              : ""}
            {m.basis}
          </div>
          <dl>
            {m.value_date && (
              <>
                <dt>Value date</dt>
                <dd>{dates(m.value_date)}</dd>
              </>
            )}
            {m.reference && (
              <>
                <dt>Reference</dt>
                <dd>{m.reference}</dd>
              </>
            )}
            {m.account && (
              <>
                <dt>Account</dt>
                <dd>{m.account}</dd>
              </>
            )}
            <dt>Statement</dt>
            <dd>
              {m.id}
              {m.row ? " · Row " + m.row : ""}
            </dd>
          </dl>
        </article>
      ))}
      {possible && (
        <>
          {open ? (
            <section className="matchSearch">
              <strong>Open transactions</strong>
              <input
                type="search"
                aria-label="Search open transactions"
                placeholder="Payee, date, reference or amount"
                value={search}
                onChange={(e) => query(e.target.value)}
              />
              {options?.map((t) => (
                <label key={t.code}>
                  {radio(t.code)}
                  <span>
                    {t.title}
                    <small>
                      {pretty(t.kind)} · {dates(t.dated)} · {t.number}
                    </small>
                  </span>
                  <b>{money(t.cents, t.currency)}</b>
                </label>
              ))}
              {!rows ? (
                <p>Loading movements…</p>
              ) : (
                !options?.length && (
                  <p>No other open movements found in this period.</p>
                )
              )}
            </section>
          ) : (
            <button className="save" onClick={load}>
              Search other bank and Visa transactions
            </button>
          )}
          <div className="acceptMatch">
            {picked ? (
              <span>
                {selected?.payee || selected?.description || alternative?.title}{" "}
                · {dates(selected?.date || alternative?.dated || "")} ·{" "}
                {money(
                  selected?.amount ?? alternative?.cents ?? null,
                  selected?.currency || alternative?.currency || "",
                )}
              </span>
            ) : (
              <span>Select a transaction to link it as evidence.</span>
            )}
            <button
              className="save"
              disabled={!picked || busy}
              onClick={accept}
            >
              {busy ? "Saving…" : "Accept match"}
            </button>
          </div>
          {failure && <p role="alert">{failure}</p>}
        </>
      )}
    </div>
  );
}

function Viewer({
  row,
  detail,
  modal = false,
  sideMatch = false,
}: {
  row: Row;
  detail: Detail;
  modal?: boolean;
  sideMatch?: boolean;
}) {
  const provider = useDataProvider();
  const [page, setPage] = useState(Number(detail.page)),
    [zoom, setZoom] = useState(100),
    [rotation, setRotation] = useState(0);
  const [full, setFull] = useState(false),
    [tab, setTab] = useState(() => detail.preview ? "original" :
      JSON.parse(detail.fields).bank_review && !sideMatch ? "bank" : "text"),
    [bad, setBad] = useState(false);
  const text = tab !== "original";
  const [media, setMedia] = useState<Media>();
  useEffect(() => {
    if (!detail.preview) return;
    let active = true;
    setMedia(undefined);
    setBad(false);
    provider
      .execute("Item", {
        action: "preview",
        method: "GET",

        id: row.id,
        args: { page },
      })
      .then(({ data }: { data: Media }) => {
        if (active) setMedia(data);
      })
      .catch(() => {
        if (active) setBad(true);
      });
    return () => {
      active = false;
    };
  }, [page, row.id, detail.preview, provider]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFull(false);
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  const fields = JSON.parse(detail.fields);
  const fallback = Object.entries(fields)
    .filter(
      ([k]) =>
        ![
          "bank_review",
          "linked_movements",
          "component_ids",
          "can_correct",
          "payment_references",
        ].includes(k),
    )
    .map(
      ([k, v]) =>
        pretty(k) +
        "    " +
        (typeof v === "number" &&
        [
          "amount",
          "opening_balance",
          "closing_balance",
          "third_party",
          "credit_amount",
          "payable",
          "gross",
          "net",
          "vat",
          "allocated_eur",
          "open_eur",
        ].includes(k)
          ? money(v, k.endsWith("_eur") ? "EUR" : row.currency)
          : String(v ?? "—")),
    )
    .join("\n");
  return (
    <section className={"viewer panel" + (full ? " fullscreen" : "")}>
      <div className="bar">
        <strong title={detail.filename}>
          <Paper />
          {detail.filename || row.code}
        </strong>
        <div className="controls">
          <button
            title="Zoom out"
            disabled={zoom <= 50}
            onClick={() => setZoom(zoom - 25)}
          >
            <Minus />
          </button>
          <button
            className="zoom"
            title="Reset zoom"
            onClick={() => {
              setZoom(100);
              setRotation(0);
            }}
          >
            {zoom}%
          </button>
          <button
            title="Zoom in"
            disabled={zoom >= 300}
            onClick={() => setZoom(zoom + 25)}
          >
            <Plus />
          </button>
          {!text && (
            <button
              title="Rotate"
              onClick={() => setRotation((rotation + 90) % 360)}
            >
              <Rotate />
            </button>
          )}
          {!modal && (
            <button
              title={full ? "Close fullscreen" : "Fullscreen"}
              onClick={() => setFull(!full)}
            >
              {full ? <Close /> : <Expand />}
            </button>
          )}
        </div>
      </div>
      <div className={"canvas" + (text ? " textual" : "")}>
        {tab === "bank" ? (
          <BankComparison
            row={row}
            review={fields.bank_review}
            payable={fields.payable}
          />
        ) : text ? (
          <pre style={{ fontSize: (14 * zoom) / 100 }}>
            {detail.body || fallback || row.title}
          </pre>
        ) : media ? (
          <div
            className={modal && zoom === 100 ? "sheet fitted" : "sheet"}
            style={{
              width: zoom + "%",
              transform: "rotate(" + rotation + "deg)",
            }}
          >
            <img
              alt={detail.filename}
              src={"data:image/jpeg;base64," + media.image}
            />
          </div>
        ) : (
          <p className="empty">
            {bad
              ? "Preview unavailable. Check the original or view extracted text."
              : "Loading preview…"}
          </p>
        )}
      </div>
      <div className="foot">
        {detail.preview ? (
          <>
            <button
              className={!text ? "active" : ""}
              onClick={() => setTab("original")}
            >
              Original
            </button>
            {detail.body && (
              <button
                className={tab === "text" ? "active" : ""}
                onClick={() => setTab("text")}
              >
                Extracted text
              </button>
            )}
          </>
        ) : (
          <button className={tab === "text" ? "active" : ""} onClick={() => setTab("text")}>
            {row.category === "document" ? "Extracted record" : pretty(row.category)}
          </button>
        )}
        {fields.bank_review && !sideMatch && (
          <button
            className={tab === "bank" ? "active" : ""}
            aria-pressed={tab === "bank"}
            onClick={() => setTab("bank")}
          >
            Bank match
          </button>
        )}
        {fields.can_correct && (
          <Corrections
            id={row.id}
            current={{
              date: row.dated,
              merchant: fields.merchant,
              number: row.number,
              gross: row.cents == null ? "" : (row.cents / 100).toFixed(2),
              currency: row.currency,
            }}
          />
        )}
        {!text && media && (
          <div className="pages">
            <button
              title="Previous page"
              disabled={page <= 1}
              onClick={() => {
                setMedia(undefined);
                setPage(page - 1);
              }}
            >
              <Back />
            </button>
            {page} / {media.pages}
            <button
              title="Next page"
              disabled={page >= media.pages}
              onClick={() => {
                setMedia(undefined);
                setPage(page + 1);
              }}
            >
              <Forward />
            </button>
          </div>
        )}
      </div>
    </section>
  );
}

function Evidence({
  docs,
  refs,
  index,
  setIndex,
}: {
  docs: Row[];
  refs: string;
  index: number;
  setIndex: (i: number) => void;
}) {
  const doc = docs[index];
  const { data, error } = useGetOne<Detail>(
    "Detail",
    { id: doc?.id ?? 0 },
    { enabled: !!doc },
  );
  if (!doc)
    return (
      <div className="viewer panel empty">
        <Info />
        <h3>No supporting document linked</h3>
        <p>
          {refs ||
            "This finding concerns a missing record or a check across the period."}
        </p>
      </div>
    );
  return (
    <div className="evidence">
      <div className="evidencehead">
        <div>
          <h3>
            Supporting documents <span className="count">{docs.length}</span>
          </h3>
          {docs.length > 1 && (
            <div className="controls">
              <button
                title="Previous evidence"
                disabled={!index}
                onClick={() => setIndex(index - 1)}
              >
                <Back />
              </button>
              {index + 1} / {docs.length}
              <button
                title="Next evidence"
                disabled={index === docs.length - 1}
                onClick={() => setIndex(index + 1)}
              >
                <Forward />
              </button>
            </div>
          )}
        </div>
        {docs.length > 1 ? (
          <select
            aria-label="Supporting document"
            value={index}
            onChange={(e) => setIndex(Number(e.target.value))}
          >
            {docs.map((d, i) => (
              <option value={i} key={d.id}>
                {i + 1}. {d.title} · {d.number || d.filename}
              </option>
            ))}
          </select>
        ) : (
          <strong>{doc.title}</strong>
        )}
        <div>
          <small>
            {pretty(doc.kind)} {doc.number && " · " + doc.number}{" "}
            {doc.dated && " · " + dates(doc.dated)}
          </small>
          <b>{money(doc.cents, doc.currency)}</b>
        </div>
      </div>
      {data ? (
        <Viewer key={doc.id} row={doc} detail={data} />
      ) : (
        <p className="empty">
          {error ? "Could not load this document." : "Opening evidence…"}
        </p>
      )}
    </div>
  );
}

type Suggestion = { id: string; rank: number; basis: string; document: Row };

function BestMatches({
  originalAmount,
  row,
  close,
}: {
  row: Row;
  originalAmount?: string;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const acceptMatch = useAcceptMatch();
  const { data, error, refetch } = useGetList<Suggestion>("MatchSuggestion", {
    filter: { transaction_id: row.id },
    sort: { field: "rank", order: "ASC" },
    pagination: { page: 1, perPage: 5 },
    meta: { include: ["document"] },
  });
  const [picked, pick] = useState<string>();
  const [reading, read] = useState(false);
  const [busy, wait] = useState(false);
  const [failure, warn] = useState("");
  const selected = data?.find((s) => s.id === picked) ?? data?.[0];
  const doc = selected?.document;
  const detail = useGetOne<Detail>(
    "Detail",
    { id: doc?.id ?? "" },
    { enabled: !!doc },
  );
  useEffect(() => {
    const el = dialog.current!;
    const trigger = document.activeElement;
    el.showModal();
    return () => {
      el.close();
      if (trigger instanceof HTMLElement) trigger.focus();
    };
  }, []);
  async function accept() {
    if (!doc || busy) return;
    wait(true);
    warn("");
    try {
      await acceptMatch(doc.id, row.code);
      close();
    } catch {
      warn("Could not save this match. Check whether either record was already matched.");
    } finally {
      wait(false);
    }
  }
  const invalid = error || data?.some((s) => !s.document);
  return (
    <dialog
      ref={dialog}
      aria-label="Best match"
      className="bestDialog"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
      onClick={(e) => {
        if (e.target === dialog.current && !busy) close();
      }}
    >
      <div className="light">
        <header className="bar">
          <strong>Best match</strong>
          <button title="Close matches" disabled={busy} onClick={close}>
            <Close />
          </button>
        </header>
        <div className="matchTransaction">
          <span>
            <b>{row.title}</b>
            <small>
              {pretty(row.kind)} · {dates(row.dated)} · {row.number}
            </small>
          </span>
          <strong>
            {money(row.cents, row.currency)}
            {originalAmount && <small>Original · {originalAmount}</small>}
          </strong>
        </div>
        {invalid ? (
          <p role="alert" className="empty">
            Could not load suggestions.{" "}
            <button onClick={() => refetch()}>Retry</button>
          </p>
        ) : !data ? (
          <p className="empty">Finding possible matches…</p>
        ) : !data.length ? (
          <p className="empty">
            No close matches in this period. Check the transaction date and
            amount or add the missing document.
          </p>
        ) : (
          <div className={"previewBody" + (reading ? " reading" : "")}>
            <section className="ranked" aria-label="Possible matches">
              <h3>Possible matches · {data.length}</h3>
              <p>
                {data.every((s) => s.basis.startsWith("Weak match"))
                  ? "Only weak matches found. Check the original before accepting."
                  : "Closest first, based on reference, supplier, amount and date."}
              </p>
              <ol>
                {data.map(({ id, rank, document: d, basis }) => (
                  <li key={id}>
                    <button
                      className="matchChoice"
                      aria-pressed={id === selected?.id}
                      disabled={busy}
                      onClick={() => {
                        pick(id);
                        read(true);
                        warn("");
                        requestAnimationFrame(() =>
                          dialog.current
                            ?.querySelector<HTMLButtonElement>(".returnMatches")
                            ?.focus(),
                        );
                      }}
                    >
                      <span className="matchRank">{rank}</span>
                      <span className="matchInfo">
                        <b>
                          {d.kind === "other"
                            ? d.filename || d.title
                            : d.title || d.filename}
                        </b>
                        <small>
                          {pretty(d.kind)} · {dates(d.dated)}
                        </small>
                        {d.kind !== "other" && (
                          <small>{d.number || d.filename}</small>
                        )}
                      </span>
                      <strong>{money(d.payable ?? d.cents, d.currency)}</strong>
                      <span className="matchReasons">
                        {basis.split(" · ").map((reason) => (
                          <span key={reason}>{reason}</span>
                        ))}
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            </section>
            <section className="matchPreview" aria-label="Selected document">
              <button
                className="returnMatches"
                onClick={() => {
                  read(false);
                  requestAnimationFrame(() =>
                    dialog.current
                      ?.querySelector<HTMLButtonElement>(
                        ".matchChoice[aria-pressed=true]",
                      )
                      ?.focus(),
                  );
                }}
              >
                <Back /> All matches
              </button>
              {doc &&
              detail.data &&
              String(detail.data.id) === String(doc.id) ? (
                <Viewer
                  key={doc.id}
                  row={doc}
                  detail={detail.data}
                  modal
                  sideMatch
                />
              ) : detail.error ? (
                <p role="alert" className="empty">
                  Could not open document.{" "}
                  <button onClick={() => detail.refetch()}>Retry</button>
                </p>
              ) : (
                <p className="empty">Opening document…</p>
              )}
              {failure && <p role="alert">{failure}</p>}
              {doc && (
                <div className="acceptMatch">
                  <span>
                    <b>{doc.title}</b> ·{" "}
                    {money(doc.payable ?? doc.cents, doc.currency)}
                    <small>
                      {dates(doc.dated)} · {doc.number || doc.filename}
                    </small>
                  </span>
                  {canMatch(doc.bank_status || "") ? (
                    <button
                      className="save"
                      disabled={
                        busy ||
                        !detail.data ||
                        String(detail.data.id) !== String(doc.id)
                      }
                      onClick={accept}
                    >
                      {busy ? "Saving…" : "Accept match"}
                    </button>
                  ) : (
                    <small>Preview only</small>
                  )}
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </dialog>
  );
}

function Inspect({
  clientId,
  row,
  go,
  update,
  schema,
  openSupplier,
  dirty,
}: {
  row: Row;
  go: (r: Row) => void;
  update: (changes: Pick<Row, "mark" | "note" | "version">) => void;
  schema: Schema;
  openSupplier: (id: string) => void;
  clientId?: string;
  dirty: (b: boolean) => void;
}) {
  const provider = useDataProvider();
  const { data: detail, error } = useGetOne<Detail>("Detail", { id: row.id });
  const fields = useMemo(() => detail ? JSON.parse(detail.fields) : {}, [detail]);
  // Component links and statement references can point outside the current
  // window. Read those exact records instead of treating absent rows as absent links.
  const codes = Array.from(new Set<string>([
    ...(fields.component_ids || []), ...(fields.linked_movements || []),
  ]));
  const lookup = codes.length > 0;
  const references = useGetList<Row>("Document", {
    filter: { period_id: row.period_id, code: codes.join(",") },
    sort: { field: "id", order: "ASC" },
    pagination: { page: 1, perPage: Math.max(codes.length, 1) },
    meta: { fields: rowFields },
  }, { enabled: lookup });
  const contextRows = lookup ? references.data ?? [] : [];
  const [suggesting, setSuggesting] = useState(false);
  const movement =
    row.category === "document" && ["bank", "visa"].includes(row.kind);
  const { data: transaction, error: transactionError } = useGetOne<Transaction>(
    "Transaction",
    {
      id: row.id,
      meta: { include: ["documents", "candidates", "linked_movements"] },
    },
    { enabled: movement },
  );
  const unsupported =
    movement && ["Missing support", "Check match"].includes(row.state);
  const finding = row.category === "finding";
  const [selected, select] = useState(0);
  const reviewResource = finding ? "Finding" : "Document";
  const reviewable = finding || row.category === "document";
  const include = [
    finding ? "documents" : "findings",
    "suppliers",
    "transactions",
    "candidate_transactions",
  ];
  const { data: record, error: recordError } = useGetOne<ReviewRecord>(
    reviewResource,
    {
      id: row.id,
      meta: {
        include: include.filter((name) =>
          schema.resources[reviewResource].relationships.some(
            (r) => r.name === name,
          ),
        ),
      },
    },
    { enabled: reviewable },
  );
  const linked = record?.findings ?? [];
  const [comment, setComment] = useState("");
  const [note, setNote] = useState(row.note),
    [saving, setSaving] = useState(false),
    [fail, setFail] = useState(false);
  const save = async (mark: string) => {
    setSaving(true);
    setFail(false);
    try {
      await provider.execute("Item", {
        id: row.id,
        action: "annotate",
        args: { note, mark, version: row.version },
      });
      dirty(!!comment);
      update({ mark, note, version: row.version + 1 });
    } catch {
      setFail(true);
    } finally {
      setSaving(false);
    }
  };
  if (
    error ||
    !detail ||
    (reviewable && (recordError || !record)) ||
    (movement && (transactionError || !transaction))
  )
    return (
      <section className="panel empty wide">
        {error || recordError || transactionError
          ? "Could not load record. Reload the page."
          : "Opening record…"}
      </section>
    );
  // Earlier practice volumes used "subtotal" instead of the extracted "net".
  fields.net ??= fields.subtotal;
  // Keep the published check order even if the API returns linked rows in ID order.
  const order = new Map<string, number>(
    (fields.documents ?? []).map((id: string, i: number) => [String(id), i]),
  );
  const docs = [...(record?.documents ?? [])].sort(
    (a, b) =>
      (order.get(String(a.id)) ?? Infinity) -
      (order.get(String(b.id)) ?? Infinity),
  );
  const checks: { action: string; message: string; documents: string[] }[] =
    fields.checks || [];
  const relevant = checks.filter(
    (c) =>
      !c.documents.length ||
      !docs.length ||
      c.documents.includes(docs[selected]?.code),
  );
  const noteTarget =
    finding && row.code.startsWith("TASK-")
      ? docs[selected]?.code || relevant[0]?.action
      : row.code;
  const payments = new Map<string, Row>();
  for (const t of [
    ...(record?.transactions ?? []),
    ...(transaction?.linked_movements ?? []),
    ...contextRows.filter((r) => fields.linked_movements?.includes(r.code)),
  ])
    payments.set(String(t.id), t);
  const transactions = [...payments.values()].sort((a, b) =>
    a.dated.localeCompare(b.dated),
  );
  const candidates = record?.candidate_transactions ?? [];
  const show: Record<string, string> = {
    merchant: "Supplier",
    customer: "Customer",
    reference: "Reference",
    due_date: "Due date",
    payment_date: "Payment date",
    net: "Subtotal",
    vat: "VAT",
    gross:
      fields.payable != null && fields.payable !== fields.gross
        ? "Invoice total"
        : "Total",
    third_party: "Third-party services",
    third_party_number: "Service reference",
    credit_number: "Credit note",
    credit_amount: "Credit amount",
    payable: "Total payable",
    amount: "Amount",
    paid_eur: "Paid in EUR",
    allocated_eur: "Allocated",
    deducted_fee_eur: "Bank fee deducted",
    transfer_gross_eur: "Gross transfer",
    net_credit_eur: "Net bank credit",
    invoice_check: "Potential duplicate",
    open_eur: "Outstanding",
    account: "Account",
    coda_statement: "CODA statement",
    opening_date: "Opening date",
    closing_date: "Closing date",
    opening_balance: "Opening balance",
    closing_balance: "Closing balance",
    correction: "Correction",
    statement: "Visa statement",
    settlement: "CSV settlement",
    foreign_amount: "Original amount",
    value_date: "Value date",
    communication: "Communication",
    description: "Description",
    document: "Document reference",
    unallocated_eur: "Unallocated",
    row: "Statement row",
    owner: "Owner",
    closure: "Closure",
  };
  return (
    <>
      {finding ? (
        <Evidence
          docs={docs}
          refs={fields.references}
          index={selected}
          setIndex={select}
        />
      ) : (
        <Viewer row={row} detail={detail} />
      )}
      <aside className="panel inspector">
        <div className="bar">
          <h3>
            {row.category === "document"
              ? "Document details"
              : row.category === "finding"
                ? "Finding details"
                : "Report details"}
          </h3>
          <button
            className={row.mark === "flagged" ? "flagged" : ""}
            title={
              row.mark === "flagged" ? "Remove flag" : "Flag for follow-up"
            }
            onClick={() => save(row.mark === "flagged" ? "pending" : "flagged")}
            disabled={saving || !!comment}
          >
            <Flag />
          </button>
        </div>
        {unsupported && (
          <div
            className="tabs bestTabs"
            role="tablist"
            aria-label="Transaction details"
            onKeyDown={(e) => {
              if (!saving && !comment && note === row.note && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
                e.preventDefault();
                setSuggesting(!suggesting);
                e.currentTarget
                  .querySelectorAll("button")
                  [suggesting ? 0 : 1].focus();
              }
            }}
          >
            <button
              id="info-tab"
              role="tab"
              aria-selected={!suggesting}
              tabIndex={suggesting ? -1 : 0}
              className={suggesting ? "" : "active"}
              onClick={() => setSuggesting(false)}
            >
              Details
            </button>
            <button
              id="best-tab"
              disabled={saving || !!comment || note !== row.note}
              role="tab"
              aria-selected={suggesting}
              tabIndex={suggesting ? 0 : -1}
              className={suggesting ? "active" : ""}
              onClick={() => setSuggesting(true)}
            >
              Best match
            </button>
          </div>
        )}
        {unsupported && suggesting ? (
          <BestMatches
            originalAmount={fields.foreign_amount}
            row={row}
            close={() => setSuggesting(false)}
          />
        ) : (
          <div
            className="insides"
            role={unsupported ? "tabpanel" : undefined}
            aria-labelledby={unsupported ? "info-tab" : undefined}
          >
            <div className="identity">
              {finding ? (
                <>
                  <span className="badge">{pretty(row.kind)}</span>
                  <h2>
                    {fields.correction_steps ? row.title : "What to check"}
                  </h2>
                  {fields.correction_steps ? (
                    <>
                      <h3>How to correct it</h3>
                      <p className="tasktext">{fields.correction_steps}</p>
                      <h3>
                        {docs.length ? "For this record" : "Missing evidence"}
                      </h3>
                      {relevant.map((c) => (
                        <p key={c.action} className="tasktext">
                          {c.message}
                          <br />
                          <small>{c.action}</small>
                        </p>
                      ))}
                    </>
                  ) : (
                    <p className="tasktext">{row.title}</p>
                  )}
                  {docs.length > 1 && fields.correction_steps && (
                    <div className="taskrecords">
                      {docs.map((d, i) => (
                        <button
                          type="button"
                          key={d.id}
                          aria-pressed={i === selected}
                          onClick={() => select(i)}
                        >
                          <strong>
                            {i + 1}. {d.title || d.filename}
                          </strong>
                          <small>
                            {pretty(d.kind)} · {dates(d.dated)}{" "}
                            {money(d.cents, d.currency)} ·{" "}
                            {d.number || d.filename}
                          </small>
                        </button>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <>
                  <small>{pretty(row.kind)}</small>
                  <h2>{row.title}</h2>
                </>
              )}
              {!finding && row.state && (
                <span
                  className={
                    "badge " +
                    (row.state === "Settled" ||
                    settledStates.includes(row.state)
                      ? "green"
                      : "")
                  }
                >
                  {pretty(row.state)}
                </span>
              )}
            </div>
            {row.category === "document" && (
              <RecordComments
                clientId={clientId}
                row={row}
                draft={comment}
                change={(value) => {
                  setComment(value);
                  dirty(!!value || note !== row.note);
                }}
              />
            )}
            {fields.payment_references &&
              !["Bank fees", "Social contributions"].includes(row.state) && (
                <section className="relatedPayments">
                  <h3>
                    Document references · {fields.payment_references.length}
                  </h3>
                  {!fields.payment_references.length && (
                    <p>
                      {fields.linked_statement
                        ? "See linked statements below."
                        : "No supporting document linked to this transaction."}
                    </p>
                  )}
                  {(fields.payment_references as PaymentRef[]).map((ref) => {
                    const targets = ref.possible
                      ? transaction?.candidates
                      : transaction?.documents;
                    const doc = targets?.find((r) => r.code === ref.code);
                    return (
                      <button
                        type="button"
                        className="issue"
                        key={[ref.code, ref.basis, ref.possible].join("-")}
                        disabled={!doc}
                        onClick={() => doc && go(doc)}
                      >
                        <span>
                          <b>
                            {ref.possible ? "Possible · " : ""}
                            {doc
                              ? pretty(doc.kind) +
                                " · " +
                                (doc.number || doc.filename)
                              : ref.code}
                          </b>
                          {doc?.title} · {ref.basis}
                          {ref.allocated != null
                            ? " · " + money(ref.allocated, "EUR")
                            : ""}
                        </span>
                        <Forward />
                      </button>
                    );
                  })}
                </section>
              )}
            {fields.direction && <p className="tasktext">{fields.direction}</p>}
            <dl>
              {row.category === "document" && (
                <>
                  <dt>
                    {fields.payment_references
                      ? "Statement reference"
                      : "Number"}
                  </dt>
                  <dd>{row.number || "—"}</dd>
                  <dt>Document date</dt>
                  <dd>{dates(row.dated)}</dd>
                </>
              )}
              {Object.entries(show).map(([k, label]) => {
                if (
                  fields[k] == null ||
                  fields[k] === "" ||
                  fields[k] === row.title ||
                  (k === "reference" && fields[k] === row.number) ||
                  (k === "payable" && fields[k] === fields.gross) ||
                  (!fields.open_eur &&
                    ["allocated_eur", "open_eur"].includes(k))
                )
                  return null;
                const val = k.endsWith("date")
                  ? dates(fields[k])
                  : [
                        "net",
                        "gross",
                        "third_party",
                        "credit_amount",
                        "payable",
                        "vat",
                        "amount",
                        "opening_balance",
                        "closing_balance",
                      ].includes(k)
                    ? money(fields[k], row.currency)
                    : k.endsWith("_eur")
                      ? money(fields[k], "EUR")
                      : String(fields[k]);
                return (
                  <div
                    key={k}
                    className={k === "gross" ? "pair total" : "pair"}
                  >
                    <dt>{label}</dt>
                    <dd>{val}</dd>
                  </div>
                );
              })}
            </dl>
            {lookup && references.isPending && <p role="status">Loading linked records…</p>}
            {lookup && (references.error || (references.total ?? 0) > contextRows.length) && (
              <p role="alert">Could not load all linked records.{" "}
                <button onClick={() => references.refetch()}>Retry</button>
              </p>
            )}
            {contextRows
              .filter(
                (r) =>
                  fields.component_ids?.includes(r.code) &&
                  r.kind !== "invoice_detail",
              )
              .map((r) => (
                <button className="issue" key={r.id} onClick={() => go(r)}>
                  {pretty(r.kind)} · {r.number}
                  <Forward />
                </button>
              ))}
            {!!record?.suppliers?.length && (
              <section className="linked relatedSuppliers">
                <h3>Related suppliers</h3>
                {record.suppliers.map((s) => (
                  <button
                    type="button"
                    className="issue"
                    key={s.id}
                    onClick={() => openSupplier(String(s.id))}
                  >
                    <Accounts />
                    <span>{s.name}</span>
                    <Forward />
                  </button>
                ))}
              </section>
            )}
            {[
              {
                label: "Linked transactions and statements",
                entries: transactions,
              },
              { label: "Possible transactions", entries: candidates },
            ].map(
              ({ label, entries }) =>
                entries.length > 0 && (
                  <details className="relatedPayments" key={label}>
                    <summary>
                      {label} · {entries.length}
                    </summary>
                    {entries.map((t) => (
                      <button
                        type="button"
                        className="issue"
                        key={t.id}
                        onClick={() => go(t)}
                      >
                        <span>
                          <b>
                            {pretty(t.kind)} · {dates(t.dated)} ·{" "}
                            {money(t.cents, t.currency)}
                          </b>
                          {t.title}
                        </span>
                        <Forward />
                      </button>
                    ))}
                  </details>
                ),
            )}
            {!finding && !!row.related && (
              <div className="linked">
                <h3>
                  Findings <span className="count">{row.related}</span>
                </h3>
                {linked.length ? (
                  linked.map((l) => (
                    <button
                      className="issue findings"
                      key={l.id}
                      onClick={() => go(l)}
                    >
                      <Info />
                      <span>
                        <b>{pretty(l.kind)}</b>
                        {l.title}
                      </span>
                      <Forward />
                    </button>
                  ))
                ) : (
                  <small>No linked findings available.</small>
                )}
              </div>
            )}
            <div className="notes">
              <label htmlFor="note">Review note · this run</label>
              <textarea
                id="note"
                maxLength={4000}
                value={note}
                disabled={saving}
                onChange={(e) => {
                  setNote(e.target.value);
                  dirty(!!comment || e.target.value !== row.note);
                }}
                placeholder="Add a note for follow-up…"
              />
              {note !== row.note && (
                <button
                  className="save"
                  disabled={saving}
                  onClick={() => save(row.mark)}
                >
                  Save note
                </button>
              )}
            </div>
            {row.category !== "report" && (
              <ProfileNotes
                key={noteTarget}
                period={String(row.period_id)}
                code={noteTarget}
                initial={note}
              />
            )}
            <small className="code">
              {noteTarget !== row.code
                ? "Profile note for selected record · " + noteTarget
                : row.code}
            </small>
          </div>
        )}
        <div className="action">
          {comment && <small role="status">Post or clear your comment before changing the review status or matching.</small>}
          {unsupported && !comment && note !== row.note &&
            <small role="status">Save or clear your note before opening Best match.</small>}
          {fail && (
            <p role="alert">
              Could not save. Reload to check the latest version.
            </p>
          )}
          <button
            className="primary"
            disabled={saving || !!comment}
            onClick={() =>
              save(row.mark === "reviewed" ? "pending" : "reviewed")
            }
          >
            <Done />
            {saving
              ? "Saving…"
              : row.mark === "reviewed"
                ? "Reopen review"
                : "Mark reviewed"}
          </button>
          <small>
            {finding
              ? checks.length > 1
                ? "Review marks apply to the entire group. Each check stays open until rechecked."
                : "Reviewing leaves the accounting issue open."
              : "Review marks do not change the books."}
          </small>
        </div>
      </aside>
    </>
  );
}

export function Workspace({ schema, dirty }: {
  schema: Schema;
  dirty: { current: boolean };
}) {
  const provider = useDataProvider();
  const { mode } = useRuntime();
  const { data: periods, error } = useGetList<Period>("Period", {
    pagination: { page: 1, perPage: 100 },
    sort: { field: "id", order: "ASC" },
  });
  const [allDates, setAllDates] = useState(false);
  const [txFilters, setTxFilters] = useState(emptyFilters);
  const [slide, setSlide] = useState(-1),
    [format, setFormat] = useState("");
  const [pid, setPid] = useState("");
  const [section, setSection] = useState<Section>(initialSection);
  const [tiles, setTiles] = useState(false);
  const trade = section === "income" || section === "costs";
  // Keep the gallery route for existing bookmarks and its media-specific loader.
  const activeSection = section === "gallery" ? "documents" : section;
  const resource =
    (
      {
        dashboard: "",
        queue: "Queue",
        suppliers: "Supplier",
        income: "Income",
        costs: "Costs",
        transactions: "Transaction",
        findings: "Finding",
        reports: "Item",
        gallery: "Gallery",
      } as Partial<Record<Section, string>>
    )[section] ?? "Document";
  const [checked, check] = useState<Set<string>>(new Set());
  const [supplierId, focusSupplier] = useState("");
  const grid = section === "gallery" || (trade && tiles);
  const [choice, setChoice] = useState(""),
    [q, setQ] = useState(""),
    [filter, setFilter] = useState("all"),
    [kind, setKind] = useState("");
  const [limit, setLimit] = useState(80),
    [mobile, setMobile] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const current = periods?.find((p) => String(p.id) === pid) || periods?.[0];
  const practice = mode === "demo"
    ? periods?.find(p => p.client_id === current?.client_id && p.run === "practice-reconciliation")
    : undefined;
  const dashboard = section === "dashboard";
  const [dashboardFailed, setDashboardFailed] = useState(false);
  const [supplierRefreshFailed, setSupplierRefreshFailed] = useState(false);
  const [invoices, setInvoices] = useState<Pick<Row, "id" | "title" | "number">[]>([]);
  function openPractice() {
    if (!practice || !ok()) return;
    reset();
    setPid(String(practice.id));
    setSection("costs");
    setTiles(false);
    setMobile(true);
  }
  const ok = () =>
    !dirty.current || window.confirm("Discard your unsaved note or comment?");
  // Only an opaque index and section go into browser history. Search text,
  // amounts and source identifiers stay in this tab's React session.
  const snapshot = {
    section,
    pid,
    tiles,
    slide,
    mobile,
    choice,
    supplierId,
    allDates,
    format,
    txFilters,
    checked,
    q,
    filter,
    kind,
    limit,
  };
  type View = typeof snapshot;
  const stack = useRef(new Map<number, View>());
  const index = useRef(0);
  const restoring = useRef(false);
  const keyOf = (v: View) =>
    JSON.stringify([
      v.section,
      v.pid,
      v.tiles,
      v.mobile,
      v.choice,
      v.supplierId,
      v.slide >= 0,
    ]);
  useEffect(() => {
    const previous = stack.current.get(index.current);
    const push =
      previous &&
      !restoring.current &&
      keyOf(previous) !== keyOf(snapshot) &&
      !(
        previous.section === section &&
        ((previous.slide >= 0 && slide < 0 && !mobile) ||
          (previous.mobile && !mobile && !choice))
      );
    if (push) {
      for (const i of stack.current.keys())
        if (i > index.current) stack.current.delete(i);
      index.current++;
    }
    restoring.current = false;
    stack.current.set(index.current, snapshot);
    const url = new URL(location.href);
    if (section === "dashboard") url.searchParams.delete("view");
    else url.searchParams.set("view", section);
    if (
      push ||
      history.state?.folio !== index.current ||
      url.href !== location.href
    ) {
      history[push ? "pushState" : "replaceState"](
        { ...history.state, folio: index.current },
        "",
        url,
      );
    }
  });
  useEffect(() => {
    function back(event: PopStateEvent) {
      const position = event.state?.folio;
      const view = stack.current.get(position);
      if (!view) {
        location.reload();
        return;
      }
      if (!ok()) {
        history.go(index.current - position);
        return;
      }
      dirty.current = false;
      restoring.current = true;
      index.current = position;
      setSection(view.section);
      setPid(view.pid);
      setTiles(view.tiles);
      setSlide(view.slide);
      setMobile(view.mobile);
      setChoice(view.choice);
      focusSupplier(view.supplierId);
      setAllDates(view.allDates);
      setFormat(view.format);
      setTxFilters(view.txFilters);
      check(view.checked);
      setQ(view.q);
      setFilter(view.filter);
      setKind(view.kind);
      setLimit(view.limit);
    }
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);

  const queryClient = useQueryClient();
  async function acceptMatch(id: string, movement: string) {
    const { data: match }: { data: MatchResult } = await provider.execute("Item", {
      id, action: "accept_match", args: { movement },
    });
    // Both entry points can show both records in the same list. Only merge
    // reconciliation fields. The movement may have an unsaved review draft.
    setRows(old => old.map(row => {
      if (String(row.id) === match.movement.id) return { ...row, state: match.movement.state };
      if (String(row.id) !== match.id) return row;
      // Do not advance past a concurrent annotation. It must still conflict.
      return { ...row, bank_status: match.status,
        version: match.version === row.version + 1 ? match.version : row.version };
    }));
    if (resource === "Transaction") {
      // The write also changes supplier linkage. Avoid replacing a review with
      // another user's newer version if a refresh finishes after a local edit.
      void provider.getOne<Row>("Transaction", {
        id: match.movement.id, meta: { include: ["suppliers"] },
      }).then(({ data }) => setRows(old => old.map(row =>
        String(row.id) === match.movement.id ? { ...row, suppliers: data.suppliers } : row
      ))).catch(() => setSupplierRefreshFailed(true));
    }
    await queryClient.invalidateQueries();
  }
  useEffect(() => {
    const before = (e: BeforeUnloadEvent) => {
      if (dirty.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", before);
    return () => window.removeEventListener("beforeunload", before);
  }, []);
  useEffect(() => {
    setDashboardFailed(false);
    setSupplierRefreshFailed(false);
    setInvoices([]);
    if (!dashboard || !current) return;
    const controller = new AbortController();
    const { signal } = controller;
    // Only the outstanding invoice labels need a lookup on this screen.
    const m = JSON.parse(current.metrics);
    const ids = [...(m.incomeOpen || []), ...(m.costsOpen || [])].map(r => r.id);
    if (!ids.length) return;
    provider.getList<Pick<Row, "id" | "title" | "number">>("Document", {
      pagination: {page: 1, perPage: ids.length}, sort: {field: "id", order: "ASC"},
      filter: {id: ids.join(","), period_id: current.id}, meta: {fields: ["title", "number"]},
      signal,
    }).then(({ data }) => {
      if (!signal.aborted) setInvoices(data);
    }).catch(() => { if (!signal.aborted) setDashboardFailed(true); });
    return () => controller.abort();
  }, [current?.id, provider, resource]);
  const period = current?.label || "";
  const limited =
    (grid || trade || section === "documents" || section === "transactions") &&
    period.length === 7;
  function inPeriod(r: Row) {
    if (
      !limited ||
      (section !== "transactions" && allDates) ||
      !r.dated ||
      r.category !== "document"
    )
      return true;
    if (!period.includes("Q")) return r.dated.startsWith(period);
    return (
      r.dated.slice(0, 4) === period.slice(0, 4) &&
      Math.ceil(Number(r.dated.slice(5, 7)) / 3) === Number(period.slice(-1))
    );
  }
  const paged = section === "documents" || section === "queue";
  // These filters involve client-only display/search rules. A filtered result
  // and its count are published together, once all relevant pages are present.
  const scan = !!(q.trim() || format || kind || filter !== "all" || (limited && allDates));
  const review = useReviewRows(resource, String(current?.id ?? ""), limit,
    section === "suppliers" && !mobile ? "" : choice, inPeriod, scan);
  const { rows, complete, updateRows: setRows } = review;
  const loading = !current || review.loading;
  const hidePartial = !complete && (scan || grid || !(paged || trade));
  const summary = limited && allDates ? undefined : review.summary;
  const base = useMemo(
    () =>
      (hidePartial ? [] : rows)
        .filter((r) => section === "transactions" || inPeriod(r))
        .filter((r) => {
          if (
            grid &&
            (!r.media ||
              r.kind === "visa" ||
              (r.kind === "invoice_detail" &&
                ["DIGI", "Google", "Uber"].includes(r.title)))
          )
            return false;
          switch (section) {
            case "income":
            case "costs":
              return r.trade === section;
            case "gallery":
              return true;
            case "queue":
              return r.category === "document" && r.related > 0;
            case "transactions":
            case "suppliers":
              return true;
            case "documents":
              return r.category === "document";
            case "findings":
              return r.category === "finding";
            case "reports":
              return r.category === "report";
          }
        })
        .sort(
          (a, b) =>
            (section === "findings"
              ? Number(b.title.startsWith("Different totals")) -
                Number(a.title.startsWith("Different totals"))
              : 0) ||
            b.dated.localeCompare(a.dated) ||
            b.number.localeCompare(a.number) ||
            a.title.localeCompare(b.title),
        ),
    [rows, section, period, allDates, grid, hidePartial],
  );
  const done = complete ? base.filter((r) => r.mark === "reviewed").length : summary?.reviewed;
  const count = complete ? base.length :
    paged && (!limited || allDates) ? review.total ?? summary?.total : summary?.total;
  const types = complete ? Array.from(new Set(base.map(r => r.kind))) : summary?.kinds;
  function supplier(r: Row) {
    const value = (r.suppliers || [])
      .map((s) => s.name)
      .filter((name) => name !== "Unknown supplier")
      .join(", ");
    if (!value) return "";
    return (
      (["Check match", "Missing support"].includes(r.state)
        ? "Possible · "
        : "") + value
    );
  }
  const searched = base.filter(
    (r) =>
      (!format || format === r.media) &&
      (filter === "all" || r.mark === filter) &&
      (!kind || kind === r.kind) &&
      (section !== "findings" ||
        kind ||
        !["resolved", "not_applicable", "not_due"].includes(r.kind)) &&
      [
        r.title,
        supplier(r),
        r.filename,
        r.code,
        r.number,
        r.note,
        r.state,
        pretty(r.kind),
        r.dated,
      ]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  const visible =
    section === "transactions"
      ? transactionResults(searched, txFilters, inPeriod).visible
      : searched;
  const matches = complete ? visible.length : scan ? undefined : count;
  const more = visible.length > limit || (paged && !complete && !scan && (matches == null || limit < matches));
  function applyFilters(value: typeof emptyFilters) {
    change(() => setTxFilters(value));
  }
  const tx = section === "transactions" || section === "suppliers";
  const selected = visible.find((r) => r.id === choice) || (!choice || complete ? visible[0] : undefined);
  const pos = selected ? visible.indexOf(selected) : -1;
  function reset() {
    setTxFilters(emptyFilters);
    setAllDates(false);
    setSlide(-1);
    setFormat("");
    setFilter("all");
    setQ("");
    setKind("");
    check(new Set());
    setChoice("");
    focusSupplier("");
    setLimit(80);
    dirty.current = false;
    list.current?.scrollTo(0, 0);
  }
  function jump(i: Section) {
    if (ok()) {
      reset();
      setMobile(false);
      setTiles(false);
      setSection(i);
    }
  }
  function switchLayout(showGallery: boolean) {
    if (grid === showGallery) return;
    change(() => {
      setSlide(-1);
      setMobile(false);
      setFormat("");
      if (trade) setTiles(showGallery);
      else setSection(showGallery ? "gallery" : "documents");
    });
  }
  function pick(r: Row) {
    if (selected?.id === r.id || ok()) {
      if (selected?.id !== r.id) dirty.current = false;
      setChoice(r.id);
      setMobile(true);
    }
  }
  function linked(r: Row) {
    if (ok()) {
      reset();
      setTiles(false);
      setAllDates(allDates || !inPeriod(r) || !trade);
      if (["bank", "visa"].includes(r.kind) && period.length === 7)
        setTxFilters({ ...emptyFilters, otherDates: true });
      setSection(
        r.category === "report"
          ? "reports"
          : r.category === "finding"
            ? "findings"
            : ["bank", "visa"].includes(r.kind)
              ? "transactions"
              : trade && r.trade === section
                ? section
                : "documents",
      );
      if (["resolved", "not_applicable", "not_due"].includes(r.kind))
        setKind(r.kind);
      setChoice(r.id);
      setMobile(true);
    }
  }
  function change(fn: () => void) {
    if (ok()) {
      dirty.current = false;
      check(new Set());
      setChoice("");
      setLimit(80);
      fn();
      list.current?.scrollTo(0, 0);
    }
  }
  useEffect(() => {
    if (pos >= limit) {
      setLimit(pos + 40);
      return;
    }
    list.current
      ?.querySelector(".selected")
      ?.scrollIntoView({ block: "nearest" });
  }, [selected?.id, pos >= limit, mobile]);
  if (!error && periods?.length === 0)
    return (
      <section className="workspaceNotice" role="status">
        <h2>No accounting periods</h2>
        {mode === "demo" ? <>
          <p>Only the two sample companies have a ledger. Choose a sample client or ask an administrator for access.</p>
          <p>New clients can still organize reviews in Client work.</p>
        </> : <p>Complete a playbook review and reopen Folio.</p>}
      </section>
    );
  if (error || (dashboard && dashboardFailed))
    return (
      <p className="empty" role="alert">
        Unable to load the review workspace. <button onClick={() => location.reload()}>Retry</button>
      </p>
    );
  return (
    <div className={"app" + (mobile ? " mobileSelected" : "")}>
      <header>
        {mode === "playbook" && (
          <div className="brand">
            <svg width="35" height="35" viewBox="0 0 36 36">
              <rect width="36" height="36" rx="10" fill="#4355cf" />
              <path d="M9 10L27 7V13L15 15V26L9 29Z" fill="white" />
              <path d="M17 17L25 15.5V21L17 23Z" fill="#a5efdc" />
            </svg>
            Folio
          </div>
        )}
        <nav aria-label="Accounting sections">
          {navigation.map((i) => {
            if (i === "review")
              return <ReviewMenu key={i} section={section} jump={jump} />;
            const { label: s, icon: Icon } = sections[i];
            return (
              <button
                key={i}
                className={activeSection === i ? "active" : ""}
                aria-current={activeSection === i ? "page" : undefined}
                onClick={() => jump(i)}
              >
                <Icon />
                {s}
              </button>
            );
          })}
        </nav>
        <div className="account">
          {current && (
            <ProfileNotes key={current.id} period={String(current.id)} />
          )}
          <Shield />
          <span>
            {current
              ? current.private
                ? "Local only"
                : "Synthetic data"
              : "Local only"}
          </span>
          <b>{current?.company.slice(0, 2).toUpperCase()}</b>
        </div>
      </header>
      <MatchContext.Provider value={acceptMatch}>
      <main>
        {supplierRefreshFailed && section === "transactions" &&
          <p role="alert">Match saved. Reopen Transactions to refresh the supplier.</p>}
        <div className="heading">
          <div>
            <div className="company">
              <Accounts />
              {current?.company}
            </div>
            <h1>
              {sections[activeSection].label}{" "}
              {section !== "dashboard" && section !== "suppliers" && (
                <span className="count">
                  {((section === "findings" || section === "transactions")
                    ? matches : count) ?? "…"}
                </span>
              )}
            </h1>
          </div>
          <div className="period">
            {dashboard && practice && current !== practice && (
              <button className="practiceStart" onClick={openPractice}>Practice reconciliation</button>
            )}
            {(trade || activeSection === "documents") && (
              <div
                className="layouts"
                role="group"
                aria-label="Document layout"
              >
                {[List, Grid].map((Icon, index) => (
                  <button
                    key={index}
                    aria-pressed={grid === !!index}
                    title={index ? "Grid view" : "List view"}
                    onClick={() => switchLayout(!!index)}
                  >
                    <Icon />
                    {index ? "Gallery" : "List"}
                  </button>
                ))}
              </div>
            )}
            {section !== "dashboard" && section !== "suppliers" && (
              <div className="progress">
                <span>
                  {done == null || count == null ? "Loading review totals…" : `${done} of ${count} reviewed`}
                </span>
                <progress value={done} max={count || 1} />
              </div>
            )}
            <label className="select">
              <Calendar />
              <select
                aria-label="Period"
                value={current?.id || ""}
                onChange={(e) => {
                  if (ok()) {
                    reset();
                    setPid(e.target.value);
                    setMobile(false);
                  }
                }}
              >
                {periods?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {new Set(periods?.map(p=>p.company)).size > 1 ? p.company + " · " : ""}{p.label.length === 4 ? "Full year " + p.label : p.label}
                  </option>
                ))}
              </select>
              <Down />
            </label>
          </div>
        </div>
        {section === "suppliers" && current && (
          <div className="supplierHome" hidden={mobile}>
            <Suppliers
              key={current.id + "-" + supplierId}
              initialId={supplierId}
              refresh={review.revision}
              period={String(current.id)}
              open={pick}
            />
          </div>
        )}
        {section === "suppliers" && !mobile ? null : section === "dashboard" ? (
          current && current === practice ? (
            <section className="workspaceNotice">
              <h2>Reconciliation practice</h2>
              <p>Compare the Juniper Paper Studio invoice with the €121 debit, accept the match and mark the invoice reviewed.</p>
              <p>This exercise has its own period. It does not change the sample company's published figures.</p>
              <button className="practiceStart" onClick={openPractice}>Open practice invoice</button>
            </section>
          ) : current ? (
            <Dashboard
              key={current.id}
              period={current}
              linked={linked}
              navigate={jump}
              showFees={() => {
                jump("transactions");
                setTxFilters({ ...emptyFilters, reconciliation: "Bank fees" });
              }}
              rows={invoices}
              open={(side, id) => {
                jump(side);
                setAllDates(true);
                setChoice(id);
                setMobile(true);
              }}
            />
          ) : (
            <p className="empty">Loading dashboard…</p>
          )
        ) : (
          <div
            className={grid ? "gallery" : tx ? "board transactions" : "board"}
          >
            <section className={grid ? "panel gallerybar" : "panel queue"}>
              <div className="tools">
                <div className="search">
                  <Search />
                  <input
                    placeholder={
                      "Search " +
                      (section === "queue" || section === "gallery"
                        ? "documents"
                        : sections[section].label.toLowerCase())
                    }
                    value={q}
                    onChange={(e) => change(() => setQ(e.target.value))}
                  />
                  {q && (
                    <button
                      title="Clear search"
                      onClick={() => change(() => setQ(""))}
                    >
                      <Close />
                    </button>
                  )}
                </div>
                {section === "transactions" ? (
                  complete ? <TransactionFilters
                    value={txFilters}
                    apply={applyFilters}
                    rows={searched}
                    inPeriod={inPeriod}
                    limited={limited}
                  /> : <button className="txFilterButton" disabled>Loading filters…</button>
                ) : (
                  <label
                    className={"filter" + (kind ? " on" : "")}
                    title={kind ? pretty(kind) : "Filter by type"}
                  >
                    <Filter />
                    <select
                      aria-label="Filter by type"
                      disabled={!types}
                      value={kind}
                      onChange={(e) => change(() => setKind(e.target.value))}
                    >
                      <option value="">All types</option>
                      {kind && types && !types.includes(kind) && (
                        <option value={kind}>{pretty(kind)}</option>
                      )}
                      {[...(types || [])]
                        .sort()
                        .map((k) => (
                          <option key={k} value={k}>
                            {pretty(k)}
                          </option>
                        ))}
                    </select>
                  </label>
                )}
                {grid && (
                  <select
                    aria-label="File format"
                    value={format}
                    onChange={(e) => change(() => setFormat(e.target.value))}
                  >
                    <option value="">All formats</option>
                    <option value="image">Images</option>
                    <option value="pdf">PDFs</option>
                  </select>
                )}
              </div>
              {section === "transactions" && (
                <>
                  <FilterSummary value={txFilters} apply={applyFilters} />
                  <small className="txNotice">
                    Visa purchases and monthly bank settlements overlap. Only
                    bank rows affect cash flow.
                  </small>
                </>
              )}
              {limited && section !== "transactions" && (
                <label className="scope">
                  <input
                    type="checkbox"
                    checked={allDates}
                    onChange={(e) =>
                      change(() => setAllDates(e.target.checked))
                    }
                  />
                  Include other dates
                </label>
              )}
              {section !== "transactions" && (
                <div className="tabs">
                  {["all", "pending", "flagged", "reviewed"].map((s) => (
                    <button
                      className={filter === s ? "active" : ""}
                      key={s}
                      onClick={() => change(() => setFilter(s))}
                    >
                      {pretty(s)}
                    </button>
                  ))}
                </div>
              )}
              {section === "transactions" && (
                <TransactionExport
                  rows={visible}
                  selected={checked}
                  select={check}
                />
              )}
              {!grid && (
                <>
                  <div
                    className="list"
                    ref={list}
                    onScroll={(e) => {
                      const el = e.currentTarget;
                      if (
                        el.scrollHeight - el.scrollTop - el.clientHeight <
                          170 &&
                        more && !loading && !review.failed
                      )
                        setLimit(limit + 80);
                    }}
                  >
                    {tx && (
                      <div className="txnColumns txnHeader">
                        <span>Date</span>
                        <span>Source</span>
                        <span>Payee or description</span>
                        <span>Supplier</span>
                        <span>Reference</span>
                        <span>Amount</span>
                        <span>Reconciliation</span>
                      </div>
                    )}
                    {visible.slice(0, limit).map((r) => (
                      <Fragment key={r.id}>
                        {section === "transactions" && (
                          <label className="txCheck">
                            <input
                              type="checkbox"
                              aria-label={
                                "Select transaction " + (r.number || r.title)
                              }
                              checked={checked.has(r.id)}
                              onChange={() => {
                                const next = new Set(checked);
                                if (!next.delete(r.id)) next.add(r.id);
                                check(next);
                              }}
                            />
                          </label>
                        )}
                        <button
                          data-record-id={r.id}
                          className={
                            "row" +
                            (tx ? " txnColumns" : "") +
                            (selected?.id === r.id && (!tx || choice)
                              ? " selected"
                              : "")
                          }
                          onClick={() => pick(r)}
                        >
                          {tx ? (
                            <>
                              <span>{dates(r.dated)}</span>
                              <span>{pretty(r.kind)}</span>
                              <b title={r.title}>
                                {r.mark === "flagged" && <Flag />}
                                {r.title}
                              </b>
                              <span
                                className="supplierCell"
                                title={supplier(r)}
                              >
                                {supplier(r) || "—"}
                              </span>
                              <span title={r.number}>{r.number || "—"}</span>
                              <strong
                                className={(r.cents || 0) > 0 ? "credit" : ""}
                              >
                                {money(r.cents, r.currency)}
                              </strong>
                              <span
                                className={
                                  "txnState " +
                                  (r.state === "Owner transfer"
                                    ? "owner"
                                    : needsReview(r)
                                      ? r.state === "Check match"
                                        ? "candidate"
                                        : "open"
                                      : "linked")
                                }
                              >
                                {[
                                  "Invoice matched",
                                  "Receipt matched",
                                ].includes(r.state) && (
                                  <Check aria-label={r.state} />
                                )}
                                {r.state === "Missing support"
                                  ? "Unaccounted"
                                  : r.state || "Unverified"}
                              </span>
                            </>
                          ) : section === "findings" ? (
                            <span className="findingrow">
                              <span>
                                <small>{pretty(r.kind)}</small>
                                {r.mark === "reviewed" ? (
                                  <Check />
                                ) : r.mark === "flagged" ? (
                                  <Flag />
                                ) : null}
                                <small>
                                  <LinkIcon />
                                  {r.related}
                                </small>
                              </span>
                              <b>{r.title}</b>
                              <span>{r.filename || r.number}</span>
                            </span>
                          ) : (
                            <>
                              {icon(r)}
                              <span className="rowtext">
                                <b>{r.title}</b>
                                <small>
                                  {pretty(r.kind)}
                                  {r.number ? " · " + r.number : ""}
                                </small>
                              </span>
                              <span className="amount">
                                <b>{documentAmount(r)}</b>
                                <small>
                                  {r.mark === "reviewed" ? (
                                    <Check />
                                  ) : r.mark === "flagged" ? (
                                    <Flag />
                                  ) : null}
                                  {r.dated ? dates(r.dated, true) : ""}
                                </small>
                              </span>
                            </>
                          )}
                        </button>
                      </Fragment>
                    ))}
                    {!visible.length && (
                      <p className="empty">
                        {review.failed ? "Could not load records." : loading
                          ? "Loading records…"
                          : section === "income" && !base.length
                            ? "No identified customer invoices. Check the company VAT number and review invoice direction in Documents."
                            : "No matching records"}
                      </p>
                    )}
                  </div>
                  {(review.failed || review.summaryFailed) && (
                    <p className="listFailure" role="alert">
                      {review.failed ? "Could not load all records." : "Review totals unavailable."}{" "}
                      <button className="save" onClick={review.retry}>Retry</button>
                    </p>
                  )}
                  <div className="queuefooter">
                    <span>
                      <span role="status">
                        {matches == null
                          ? review.failed ? "Incomplete" : `Loading… ${review.loaded} read`
                          : `${matches} ${matches === 1 ? "record" : "records"}`}
                      </span>
                      <small>As of {dates(current?.cutoff || "")}</small>
                    </span>
                    {more && !review.failed && visible.length > 0 && (
                      <button type="button" className="save"
                        disabled={loading} onClick={() => setLimit(limit + 80)}>
                        {loading ? "Loading records…" : "Load more"}
                      </button>
                    )}
                  </div>
                </>
              )}
            </section>
            {grid ? (
              <>
                <div className="grid" ref={list}>
                  {review.failed && (
                    <p role="alert">Could not load documents.{" "}
                      <button className="save" onClick={review.retry}>Retry</button>
                    </p>
                  )}
                  {visible.slice(0, limit).map((r, i) => (
                    <Tile key={r.id} row={r} open={() => setSlide(i)} />
                  ))}
                  {!review.failed && !visible.length && (
                    <p className="empty">
                      {loading ? "Loading documents…" : "No matching documents"}
                    </p>
                  )}
                  {visible.length > limit && (
                    <button
                      className="more save"
                      onClick={() => setLimit(limit + 80)}
                    >
                      Show more · {visible.length - limit} remaining
                    </button>
                  )}
                </div>
                {slide >= 0 && visible[slide] && (
                  <Lightbox
                    rows={visible}
                    index={slide}
                    select={setSlide}
                    go={linked}
                  />
                )}
              </>
            ) : (
              <>
                <div className="mobilebar">
                  <button
                    onClick={() => {
                      if (ok()) {
                        dirty.current = false;
                        setMobile(false);
                      }
                    }}
                  >
                    <Back />
                    Back to list
                  </button>
                </div>
                {tx && !mobile ? null : selected ? (
                  <Inspect
                    clientId={current!.client_id}
                    key={selected.id}
                    row={selected}
                    go={linked}
                    schema={schema}
                    openSupplier={(id) => {
                      if (ok()) {
                        reset();
                        focusSupplier(id);
                        setMobile(false);
                        setTiles(false);
                        setSection("suppliers");
                      }
                    }}
                    dirty={(v) => (dirty.current = v)}
                    update={(updated) =>
                      setRows((old) =>
                        old.map((r) => (selected.id === r.id ? { ...r, ...updated } : r)),
                      )
                    }
                  />
                ) : (
                  <div className="panel wide empty">
                    {review.failed && mobile ? (
                      <p role="alert">Could not load this review.{" "}
                        <button className="save" onClick={review.retry}>Retry</button>
                      </p>
                    ) : loading ? "Loading review…" : "No record selected"}
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </main>
      </MatchContext.Provider>
    </div>
  );
}
