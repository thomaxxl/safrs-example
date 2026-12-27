"""Read-only period metrics. Amounts are integer EUR cents throughout."""

import calendar
import re
from datetime import date
from decimal import Decimal


def bounds(label, cutoff, accounting):
    year = int(label[:4])
    if len(label) == 4:
        start = (accounting.get("fiscal_year_start") or "01-01")[-5:]
        first = date.fromisoformat(f"{year}-{start}")
        stop = accounting.get("fiscal_year_end")
        if stop:
            last = date.fromisoformat(f"{year+int(stop[-5:]<start)}-{stop[-5:]}")
        else:
            last = date.fromordinal(
                date(year + 1, first.month, first.day).toordinal() - 1
            )
    else:
        span = 3 if "-Q" in label else 1
        m = int(label[-1]) * 3 if span == 3 else int(label[-2:])
        first = date(year, m - span + 1, 1)
        last = date(year, m, calendar.monthrange(year, m)[1])
    return str(first), min(str(last), cutoff)


def cents(value):
    return int(Decimal(value.replace("−", "-").replace("€", "").replace(",", "")) * 100)


def ledger_result(advice):
    """Only accept the close review's balanced, mapped ledger table."""
    block = advice.partition("#### Ledger profit and loss before income tax")[2]
    table = block.partition(
        "| Month | Sales | Other income | Expenses | Pre-tax result |\n|---|---:|---:|---:|---:|\n"
    )[2]
    months = {}
    for line in table.splitlines():
        parts = [x.strip() for x in line.strip("|").split("|")]
        if len(parts) != 5 or not all(
            re.fullmatch(r"(?:−€|€-?)\d+\.\d{2}", s) for s in parts[1:]
        ):
            break
        values = list(map(cents, parts[1:]))
        if values[0] + values[1] - values[2] != values[3]:
            break
        if parts[0] == "Period":
            if months and values == list(map(sum, zip(*months.values()))):
                return values, months
            break
        if not re.fullmatch(r"\d{4}-\d{2}", parts[0]) or parts[0] in months:
            break
        months[parts[0]] = values
    return None, {}


def summarize(run, accounting, events, ledger, advice, calculated):
    start, end = bounds(run["period"], run["cutoff"], accounting)
    totals, months = ledger_result(advice)
    result = dict(
        start=start,
        end=end,
        profit=totals[3] if totals else None,
        expenses=totals[2] if totals else None,
        other=totals[1] if totals else None,
        tax=None,
        allocated=False,
        vat=None,
        months=months,
    )
    vat = [
        d
        for d in ledger
        if d.get("category") == "vat" and start <= (d.get("date") or "") <= end
    ]
    if (
        vat
        and totals
        and all(
            d.get("currency") == "EUR" and type(d.get("amount")) is int for d in vat
        )
    ):
        result["vat"] = -sum(d["amount"] for d in vat)
    if len(run["period"]) == 4:
        corporate = calculated.get("corporate_cents", {})
        tax = corporate.get("Estimated corporate tax")
        scenario = re.search(
            r"^- Corporate tax scenario from confirmed profile facts .*?Estimated tax before advances ([\d,]+\.\d{2}) EUR\.",
            advice,
            re.M,
        )
        if scenario:
            result["tax"] = cents(scenario[1])
        if (
            totals
            and corporate.get("Profit before tax") == totals[3]
            and type(tax) is int
        ):
            result["tax"] = tax
    for side, kind in [("income", "sales_invoice"), ("costs", "purchase_invoice")]:
        trade = []
        invoices = []
        for uid, d in events:
            day = d.get("date") or ""
            if not day or day > end:
                continue
            k = d["kind"]
            if k == kind:
                invoices.append((uid, d))
            if day < start:
                continue
            if k == kind or (side == "costs" and k == "receipt"):
                trade.append((1, d))
            elif (k == "refund" and side == "costs") or (
                k == "credit_note"
                and bool(d.get("issued_by_company")) == (side == "income")
            ):
                trade.append((-1, d))
        amount = None
        if trade and all(
            d.get("currency") == "EUR" and type(d.get("net")) is int for _, d in trade
        ):
            amount = sum(sign * abs(d["net"]) for sign, d in trade)
        if side == "income" and totals:
            amount = totals[0]
        result[side] = amount
        opened = []
        for uid, d in invoices:
            balance = d.get("period_open", d["due"] - d["paid"])
            if balance <= 0:
                continue
            due = d.get("due_date") or ""
            opened.append(
                dict(
                    id=str(uid),
                    due=due,
                    amount=balance,
                    overdue=bool(due and due < end),
                )
            )
        result[side + "Open"] = (
            sorted(opened, key=lambda r: r["due"] or "9999") if invoices else None
        )
    return result


def allocate_tax(period, annual):
    """Allocate the full-year estimate only to matching closed ledger months."""
    if (
        not annual
        or annual["tax"] is None
        or (annual["profit"] or 0) <= 0
        or not period["months"]
    ):
        return
    if not annual["start"] <= period["start"] <= period["end"] <= annual["end"]:
        return
    if not annual["start"].endswith("-01-01") or not annual["end"].endswith("-12-31"):
        return
    subset = {
        k: v
        for k, v in annual["months"].items()
        if period["start"][:7] <= k <= period["end"][:7]
    }
    if subset != period["months"]:
        return
    period["tax"] = int(
        (Decimal(annual["tax"]) * period["profit"] / annual["profit"]).quantize(
            Decimal(1), rounding="ROUND_HALF_UP"
        )
    )
    period["allocated"] = True
