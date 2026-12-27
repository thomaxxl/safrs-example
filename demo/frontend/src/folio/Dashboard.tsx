import Income from "@mui/icons-material/TrendingUpRounded";
import Costs from "@mui/icons-material/ShoppingBagOutlined";
import Profit from "@mui/icons-material/AccountBalanceWalletOutlined";
import VAT from "@mui/icons-material/ReceiptLongOutlined";
import Tax from "@mui/icons-material/AccountBalanceOutlined";
import Next from "@mui/icons-material/ChevronRightRounded";
import { useRuntime } from "./runtime";
import type { Row } from "./resources";

type Amount = number | null;
type Open = { id: string; amount: number; due: string; overdue: boolean };
type Coverage = { count: number; readable: number; gross: Amount };
type Metrics = {
  bankFees?: {
    count: number;
    amount: number;
    deducted?: number;
    deductedCount?: number;
  };
  coverage?: {
    documents: number;
    bank: number;
    findings: number;
    possible: number;
    recognized: number;
    disputed: number;
    copies: number;
    income: Coverage;
    costs: Coverage;
  };
  income: Amount;
  costs: Amount;
  profit: Amount;
  expenses: Amount;
  other: Amount;
  vat: Amount;
  tax: Amount;
  allocated: boolean;
  start: string;
  end: string;
  months: Record<string, number[]>;
  incomeOpen: Open[] | null;
  costsOpen: Open[] | null;
};
const euro = (value: Amount) =>
  value === null
    ? "Unavailable"
    : new Intl.NumberFormat("en-IE", {
        style: "currency",
        currency: "EUR",
      }).format(value / 100);
const date = (day: string) =>
  day
    ? new Date(day + "T12:00:00").toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "No due date";
type Side = "income" | "costs";
export function Dashboard({
  period,
  linked,
  navigate,
  showFees,
  rows,
  open,
}: {
  period: { id: string; run: string; metrics: string };
  linked: (row: Row) => void;
  showFees: () => void;
  navigate: (side: Side | "findings" | "documents") => void;
  rows: Pick<Row, "id" | "title" | "number">[];
  open: (side: Side, id: string) => void;
}) {
  const runtime = useRuntime();
  const m: Metrics = JSON.parse(period.metrics);
  const c = m.coverage;
  const entries = new Map(rows.map((r) => [String(r.id), r]));
  const cards = [
    {
      label: "Income",
      value: m.income,
      Icon: Income,
      hint: "Customer sales excl. VAT",
    },
    {
      label: "Costs",
      value: m.costs,
      Icon: Costs,
      hint: "Supplier bills & receipts excl. VAT",
    },
    {
      label: "Pre-tax profit",
      value: m.profit,
      Icon: Profit,
      hint: "After all ledger expenses",
    },
    {
      label: "Net VAT",
      value: m.vat,
      Icon: VAT,
      hint:
        (m.vat ?? 0) < 0
          ? "Credit before settlements"
          : "Due before settlements",
    },
    {
      label: "Est. corporate tax",
      value: m.tax,
      Icon: Tax,
      hint: m.allocated
        ? "Share of annual estimate"
        : "Before advance payments",
    },
  ];
  const months = Object.entries(m.months);
  const max = Math.max(
    1,
    ...months.flatMap(([, v]) => [Math.abs(v[0]), Math.abs(v[2])]),
  );
  function invoices(side: Side) {
    const data = side === "income" ? m.incomeOpen : m.costsOpen;
    const overdue = data?.filter((i) => i.overdue) ?? [];
    const total = (a: Open[]) => a.reduce((s, r) => s + r.amount, 0);
    return (
      <section className="panel balances">
        <div className="balancehead">
          <h3>
            Outstanding {side === "income" ? "customer" : "supplier"} invoices{" "}
            {data && <span className="count">{data.length}</span>}
          </h3>
          <b>{euro(data ? total(data) : null)}</b>
        </div>
        {data?.length ? (
          <>
            <div className="duebar">
              <span>
                {overdue.length
                  ? euro(total(overdue)) + " overdue"
                  : "None overdue"}
              </span>
              <small>Due date</small>
              <small>Open balance</small>
            </div>
            {data.map((i) => {
              const row = entries.get(i.id);
              return (
                <button
                  key={i.id}
                  disabled={!row}
                  onClick={() => open(side, i.id)}
                >
                  <span>
                    <b>{row?.title || "Invoice"}</b>
                    <small>{row?.number}</small>
                  </span>
                  <span className={i.overdue ? "late" : ""}>{date(i.due)}</span>
                  <b>{euro(i.amount)}</b>
                  <Next />
                </button>
              );
            })}
          </>
        ) : (
          <p className="empty">
            {data
              ? "All matched invoices are settled."
              : c && !c.bank
                ? "Payment status unknown. Import mapped bank transactions to match invoices."
                : "No eligible invoices in this run."}
          </p>
        )}
      </section>
    );
  }
  return (
    <div className="overview">
      {c && (!months.length || c.possible > 0) && (
        <section className="panel coverage">
          <div>
            <h3>Evidence to review</h3>
            <button onClick={() => navigate("findings")}>
              {c.findings} findings <Next />
            </button>
          </div>
          <p>
            {c.documents} source records.{" "}
            {c.recognized > 0 && (
              <>{c.recognized} customer invoices included. </>
            )}
            {c.copies > 0 && <>{c.copies} duplicate copies excluded. </>}
            {c.disputed > 0 && (
              <>
                {c.disputed} disputed invoice reference(s) excluded pending
                review.{" "}
              </>
            )}
            {c.possible > 0 && (
              <>
                {c.possible} possible customer invoices need issuer
                confirmation.{" "}
              </>
            )}{" "}
            {!months.length &&
              "Profit requires a balanced, mapped ledger. VAT requires mapped tax entries and corporate tax needs a supported annual estimate."}
          </p>
          <div className="evidenceTotals">
            {(["income", "costs"] as const).map((side) => (
              <button key={side} onClick={() => navigate(side)}>
                <span>
                  <b>
                    {side === "income" ? "Income" : "Costs"} · {c[side].count}{" "}
                    records
                  </b>
                  <small>{c[side].readable} dated EUR amounts · gross</small>
                </span>
                <strong>
                  {c[side].gross === null ? "Review" : euro(c[side].gross)}
                </strong>
                <Next />
              </button>
            ))}
          </div>
          <small>
            Unverified readings may include duplicates and disputed amounts.
            Unreadable amounts, credits and refunds are excluded. Check the
            original documents before using these figures.
          </small>
        </section>
      )}
      {m.bankFees && m.bankFees.amount > 0 && (
        <section className="panel coverage">
          <div>
            <h3>Bank fee expenses · {euro(m.bankFees.amount)}</h3>
            {m.bankFees.count > 0 && (
              <button onClick={showFees}>
                View {m.bankFees.count} charges <Next />
              </button>
            )}
          </div>
          <small>
            {!!m.bankFees.deducted && (
              <>
                {euro(m.bankFees.deducted)} deducted from{" "}
                {m.bankFees.deductedCount} incoming transfers.{" "}
              </>
            )}
            Statement charges are separate from supplier invoices. Ledger
            expenses include posted charges once.
          </small>
        </section>
      )}
      <div className="stats">
        {cards.map(({ label, value, Icon, hint }) => (
          <section className="panel metric" key={label}>
            <h3>
              <Icon />
              {label}
            </h3>
            <strong>{euro(value)}</strong>
            <small>
              {value === null
                ? label === "Income"
                  ? "Confirm customer invoices"
                  : label === "Costs"
                    ? "Net amounts incomplete"
                    : label === "Pre-tax profit"
                      ? "Ledger result missing"
                      : label === "Net VAT"
                        ? "VAT journal missing"
                        : "Annual estimate missing"
                : hint}
            </small>
          </section>
        ))}
      </div>
      {runtime.mode === "playbook" && (
        <runtime.Comparison period={period} linked={linked} euro={euro} />
      )}
      {months.length > 0 && (
        <div className="analysis">
          <section className="panel graph">
            <div>
              <h3>Income and total expenses</h3>
              <small>
                <i />
                Income <i />
                Expenses
              </small>
            </div>
            <div className="plot">
              {months.map(([k, v]) => (
                <div
                  key={k}
                  className="month"
                  title={
                    k + " · Income " + euro(v[0]) + " · Expenses " + euro(v[2])
                  }
                >
                  <div>
                    <i style={{ height: (Math.abs(v[0]) * 100) / max + "%" }} />
                    <i style={{ height: (Math.abs(v[2]) * 100) / max + "%" }} />
                  </div>
                  <small>
                    {new Date(k + "-01T12:00:00").toLocaleDateString("en-GB", {
                      month: "short",
                    })}
                  </small>
                </div>
              ))}
            </div>
          </section>
          <section className="panel bridge">
            <h3>Profit calculation</h3>
            {(
              [
                ["Income", m.income],
                ["Other income", m.other],
                ["Total expenses", m.expenses === null ? null : -m.expenses],
                ["Pre-tax profit", m.profit],
              ] as [string, Amount][]
            ).map(([k, v]) => (
              <div key={k}>
                {k}
                <b>{euro(v)}</b>
              </div>
            ))}
            <small>
              Total expenses include payroll, fees and other posted costs.
            </small>
          </section>
        </div>
      )}
      <div className="balancesgrid">
        {invoices("income")}
        {invoices("costs")}
      </div>
      <small>
        Draft figures in EUR · {date(m.start)} – {date(m.end)}. Open balances
        include VAT and earlier unpaid invoices through the period end.{" "}
        {m.allocated &&
          "Corporate tax is allocated using the full-year estimate divided by annual pre-tax profit. It is not a separate tax assessment."}
      </small>
    </div>
  );
}
