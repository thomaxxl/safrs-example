"""Local projection of latest complete runs, isolated by workspace."""

import hashlib, json, os, re, sqlite3, zipfile, sys
from pathlib import Path
from threading import Lock
from safrs.errors import JsonapiError
from sqlalchemy import insert, text
from db import engine, app_file, Session
from models import (
    Base,
    Comment,
    Period,
    Item,
    Detail,
    links,
    Supplier,
    supplier_items,
    MatchSuggestion,
    matched_documents,
    candidate_documents,
    movement_links,
)
import yaml
from dashboard import summarize, allocate_tax

from folio_paths import accounting_root

sys.path.append(str(accounting_root() / "scripts"))
from supplier_identity import resolve as resolve_supplier, clean as clean_supplier
from invoice_review import (
    classify_invoices,
    invoice_duplicates,
    CHECK,
    CONFLICT,
    CROSS_CHECK,
)

workspace = Path(os.environ["REVIEW_WORKSPACE"]).absolute()
private = workspace.name == ".private"
output = workspace.parent if private else workspace / "output"
source = output.parent if private else workspace / "input"
database = workspace / "state/accounting.sqlite"
marks = workspace / "state/web-review.sqlite"
assets, identities = {}, {}
lock = Lock()
editable = {}


def checked(path, root):
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("Unsafe workspace path")
    return path


MARKS_DDL = "CREATE TABLE IF NOT EXISTS marks (identity text primary key,mark text,note text,version integer)"


def add_comment(item, body):
    code = item.code
    from datetime import datetime, timezone
    from uuid import uuid4

    record = dict(
        id=uuid4().hex,
        code=code,
        created=datetime.now(timezone.utc).isoformat(),
        body=body,
    )
    if not private:
        with lock, sqlite3.connect(checked(marks, workspace)) as db:
            db.execute(MARKS_DDL)
            db.execute(
                "CREATE TABLE IF NOT EXISTS comments (id TEXT PRIMARY KEY, code TEXT, created TEXT, body TEXT)"
            )
            db.execute("INSERT INTO comments VALUES (:id,:code,:created,:body)", record)
    Session.execute(insert(Comment.__table__), record)
    return dict(id=record["id"])


def save(item, mark, note, version):
    if private:
        # Keep the durable annotation and the visible Item in the same RPC transaction.
        row = Session.execute(
            text("""INSERT INTO marks VALUES (:key,:mark,:note,1)
             ON CONFLICT(identity) DO UPDATE SET mark=excluded.mark,note=excluded.note,version=version+1
             WHERE version=:version RETURNING version"""),
            dict(key=identities[item], mark=mark, note=note, version=version),
        ).fetchone()
        if not row:
            raise ReviewConflict("Changed in another window. Reload first.")
        return row[0]

    with lock, sqlite3.connect(
        checked(marks, workspace), isolation_level="IMMEDIATE"
    ) as db:
        db.execute(MARKS_DDL)
        row = db.execute(
            """INSERT INTO marks VALUES (?,?,?,1)
             ON CONFLICT(identity) DO UPDATE SET mark=excluded.mark,note=excluded.note,version=version+1
             WHERE version=? RETURNING version""",
            (identities[item], mark, note, version),
        ).fetchone()
        if not row:
            raise ReviewConflict("Changed in another window. Reload first.")
        return row[0]


def original(item):
    path, digest, _ = assets[item]
    checked(path, source)
    if path.is_relative_to(output):
        raise ValueError("Output cannot be evidence")
    if path.is_file():
        data = path.read_bytes()
    else:
        archive = next(
            a
            for a in path.parents
            if a.suffix.lower() == ".zip" and a.is_file() and a.is_relative_to(source)
        )
        with zipfile.ZipFile(archive) as z:
            member = z.getinfo(path.relative_to(archive).as_posix())
            if member.file_size > 50 * 1024**2:
                raise ValueError("Oversized member")
            data = z.read(member)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Source changed")
    return data


def load():
    checked(database, workspace)
    checked(marks, workspace)
    saved = {}
    comments = []
    if marks.exists():
        with sqlite3.connect(marks.as_uri() + "?mode=ro", uri=True) as db:
            if (
                not private
                and db.execute(
                    "select 1 from sqlite_master where name='comments'"
                ).fetchone()
            ):
                comments = db.execute(
                    "SELECT id,code,created,body FROM comments"
                ).fetchall()
            saved = {
                key: (m, n, v) for key, m, n, v in db.execute("select * from marks")
            }
    profile = yaml.safe_load(
        checked(workspace / "company/profile.yaml", workspace).read_text()
    )
    company = profile["company"].get("name") or (
        "Private workspace" if private else "Accounting"
    )
    Base.metadata.create_all(engine)
    db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA cache_size=-160000")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("BEGIN")
    try:
        with engine.begin() as writer:
            if comments:
                writer.exec_driver_sql(
                    "INSERT OR IGNORE INTO Comment VALUES (?,?,?,?)", comments
                )
            if app_file:
                # Upgrade existing derived databases without dropping review marks.
                columns = {
                    row[1] for row in writer.exec_driver_sql("PRAGMA table_info(Item)")
                }
                if "payable" not in columns:
                    writer.exec_driver_sql(
                        "ALTER TABLE Item ADD COLUMN payable INTEGER"
                    )
                if "paid_eur" not in columns:
                    writer.exec_driver_sql(
                        "ALTER TABLE Item ADD COLUMN paid_eur INTEGER"
                    )
                if "bank_status" not in columns:
                    writer.exec_driver_sql(
                        "ALTER TABLE Item ADD COLUMN bank_status TEXT"
                    )
                writer.exec_driver_sql(MARKS_DDL)
                if saved:
                    writer.exec_driver_sql(
                        "INSERT OR IGNORE INTO marks VALUES (?,?,?,?)",
                        [(k, *v) for k, v in saved.items()],
                    )
                saved = {
                    k: (m, n, v)
                    for k, m, n, v in writer.exec_driver_sql("SELECT * FROM marks")
                }
                # Refresh only derived data. Failure rolls back to the last complete projection.
                for table in (
                    MatchSuggestion.__table__,
                    matched_documents,
                    candidate_documents,
                    movement_links,
                    supplier_items,
                    Supplier.__table__,
                    links,
                    Detail.__table__,
                    Item.__table__,
                    Period.__table__,
                ):
                    writer.execute(table.delete())
            from supplier_profiles import load_profiles

            profiles = load_profiles(workspace)
            seen = set()
            annual = {}
            for run in db.execute(
                "select * from runs where status='complete' order by period,created desc"
            ):
                period = run["period"]
                if period in seen or not re.fullmatch(
                    r"\d{4}(?:-(?:Q[1-4]|\d{2}))?", period
                ):
                    continue
                seen.add(period)
                pid = len(seen)
                metrics = project(db, writer, pid, run, saved, profile, profiles)
                if len(period) == 4:
                    annual[period] = metrics
                else:
                    allocate_tax(metrics, annual.get(period[:4]))
                writer.execute(
                    insert(Period.__table__),
                    dict(
                        id=pid,
                        label=period,
                        metrics=json.dumps(metrics),
                        cutoff=run["cutoff"],
                        company=company,
                        private=private,
                        run=run["id"],
                    ),
                )
            from accepted import apply
            from profile_notes import accepted_matches

            for doc, movement in accepted_matches(workspace).items():
                apply(writer, doc, movement)
            if not seen:
                raise ValueError("No complete reviews")
    finally:
        db.close()


def trade_section(document):
    """Classify trade evidence by transaction type, independent of payment status."""
    kind = document.get("kind")
    if kind == "sales_invoice":
        return "income"
    if kind in ("purchase_invoice", "receipt", "refund"):
        return "costs"
    if kind == "credit_note":
        if document.get("issued_by_company") is True:
            return "income"
        if document.get("issued_by_company") is False:
            return "costs"
    return ""


def project(db, writer, pid, run, saved, profile, profiles):
    accounting = profile.get("accounting", {})
    events, ledger = [], []
    rid = run["id"]
    if not re.fullmatch("[a-f0-9]{16}", rid):
        raise ValueError("Invalid run")
    reviewed = {}
    index = checked(workspace / "state" / (rid + ".review.json"), workspace)
    if index.is_file():
        reviewed = json.loads(index.read_text())
    items, details, edges = [], [], []
    docs = {}

    def add(
        code,
        cat,
        kind,
        title,
        number="",
        dated="",
        cents=None,
        currency="",
        state="",
        body="",
        fields=None,
        filename="",
        preview=False,
        page=1,
    ):
        uid = int(hashlib.sha256((rid + ":" + code).encode()).hexdigest()[:13], 16)
        identities[uid] = rid + ":" + code
        mark, note, version = saved.get(identities[uid], ("pending", "", 0))
        items.append(
            dict(
                id=uid,
                period_id=pid,
                code=code,
                category=cat,
                trade="",
                kind=kind,
                title=title or kind,
                number=number or "",
                dated=dated or "",
                cents=cents,
                currency=currency or "",
                state=state,
                mark=mark,
                note=note,
                version=version,
                related=0,
                filename=filename,
                media=(
                    ("pdf" if filename.lower().endswith(".pdf") else "image")
                    if preview
                    else ""
                ),
            )
        )
        details.append(
            dict(
                id=uid,
                body=body or "",
                fields=json.dumps(fields or {}, ensure_ascii=False),
                filename=filename,
                preview=preview,
                page=page or 1,
            )
        )
        return uid

    # Replay only the correction history retained by this run.
    columns = {r[1] for r in db.execute("pragma table_info(run_sources)")}
    decisions = {}
    if "decision_id" in columns:
        for record in db.execute(
            """SELECT x.target,x.field,x.value FROM decisions x JOIN run_sources s
            ON s.doc=x.target AND x.id<=s.decision_id WHERE s.run=? ORDER BY x.id""",
            (rid,),
        ):
            overrides = decisions.setdefault(record["target"], {})
            value = json.loads(record["value"])
            if value is None:
                overrides.pop(record["field"], None)
            else:
                overrides[record["field"]] = value
    records = []
    for row in db.execute(
        """SELECT d.id,d.hash,d.data,d.page,s.paths,s.settings,e.data AS event FROM run_sources s
        JOIN documents d ON d.id=s.doc AND d.settings=s.settings
        LEFT JOIN events e ON e.id=s.doc AND e.run=s.run WHERE s.run=?""",
        (rid,),
    ):
        d = json.loads(row["data"])
        overrides = decisions.get(row["id"], {})
        d.update(overrides)
        d.update(id=row["id"], overrides=overrides)
        if row["id"] in reviewed:
            fields = reviewed[row["id"]]
            d.update(fields.get("supplier_fields", {}))
            if fields.get("rail_text"):
                d["text"] = (
                    fields["rail_text"] + "\n\nOriginal OCR\n" + (d.get("text") or "")
                )
                if (
                    fields.get("bank_review", {}).get("status") == "Document matched"
                    and "merchant" not in overrides
                ):
                    d["merchant"] = "NMBS"
            if fields.get("korean_text"):
                d["text"] = (
                    fields["korean_text"] + "\n\nOriginal OCR\n" + (d.get("text") or "")
                )
            d.update(fields.get("web_edit", {}).get("values", {}))
            d["date"] = fields["date"]
            if fields.get("duplicate_of"):
                d["duplicate_of"] = fields["duplicate_of"]
            # The issuer check below also builds the duplicate groups.
            if fields["kind"] != "sales_invoice":
                d["kind"] = fields["kind"]
            # The same source can be valid in one run and superseded by a
            # duplicate statement or overlapping CSV in another.
            for key in ("coda_withheld", "coda_duplicate_of", "conflict", "coda"):
                if key in fields:
                    d[key] = fields[key]
        if d.get("coda_withheld") or (d["kind"] == "bank" and d.get("conflict")):
            d["kind"] = "blocked"
        elif d.get("coda_duplicate_of") or (d.get("coda") or {}).get("count") == 0:
            d["kind"] = "bank_statement"
        records.append((row, d))
    from supplier_profiles import normalize_subscriptions

    normalize_subscriptions(
        [
            d
            for _, d in records
            if not reviewed.get(d["id"], {}).get("web_edit", {}).get("values")
        ],
        profiles,
    )
    for _, d in records:
        if d["kind"] == "payment_receipt" and d.get("bank_review"):
            reviewed[d["id"]]["bank_review"] = d["bank_review"]
    from digi import project as digi_project

    digi_project(records, reviewed)
    # Offer non-posting comparisons for receipts in older saved runs too.
    # Preserve the report's dates for records outside the displayed period.
    from priority_pass import (
        normalize as lounge_visits,
        suggestion as lounge_suggestion,
    )

    visits = [
        d
        for _, d in records
        if d["kind"] == "receipt"
        and reviewed.get(d["id"], {}).get("bank_review", {}).get("status") == "No match"
        and not reviewed[d["id"]].get("web_edit", {}).get("values")
    ]
    open_visa = [
        d
        for _, d in records
        if d["kind"] == "visa"
        and reviewed.get(d["id"], {}).get("support_status")
        in ("Missing support", "Check match")
    ]
    lounge_visits(visits)
    for d in visits:
        if not d.get("priority_charge"):
            continue
        meta = reviewed[d["id"]]
        if d.get("duplicate_of"):
            meta["bank_review"] = dict(
                status="Duplicate copy",
                reason="The same visit is included in another Priority Pass export.",
                matches=[],
            )
        elif suggestion := lounge_suggestion(d, open_visa):
            meta["bank_review"] = suggestion
        else:
            d["date"] = meta["date"]
    possible, groups = classify_invoices(
        (d for _, d in records), profile.get("company", {})
    )
    # Apply explicit version choices only to the exact pair in this saved run.
    retired = set()
    if app_file:
        writer.exec_driver_sql("""CREATE TABLE IF NOT EXISTS invoice_versions
            (run TEXT, rejected TEXT, accepted TEXT, PRIMARY KEY(run,rejected))""")
        choices = dict(
            writer.exec_driver_sql(
                "SELECT rejected,accepted FROM invoice_versions WHERE run=?", (rid,)
            ).fetchall()
        )
        hashes = {row["id"]: row["hash"] for row, _ in records}
        for group in groups.values():
            present = {hashes[d["id"]] for d in group}
            for d in group:
                digest = hashes[d["id"]]
                if (
                    choices.get(digest) in present - {digest}
                    and choices[digest] not in choices
                ):
                    retired.add(d["id"])
            group[:] = [d for d in group if d["id"] not in retired]
        records = [(row, d) for row, d in records if row["id"] not in retired]
    for row, d in records:
        if row["id"] in possible:
            d["issuer_uncertain"] = True
    invoice_duplicates((d for _, d in records), profile.get("company", {}))
    excluded = set()
    warnings = {}
    for row, d in records:
        code = row["id"]
        pinned = reviewed.get(code, {}).get("invoice_resolution")
        if pinned is not None:
            for k in ("duplicate_review", "duplicate_of", "invoice_copies"):
                d.pop(k, None)
            d.update(pinned)
        if d.get("duplicate_of") or d.get("duplicate_review"):
            excluded.add(code)
        if d.get("invoice_layout_verified"):
            warnings[code] = CROSS_CHECK
    movements = {d["id"]: d for _, d in records if d["kind"] in ("bank", "visa")}
    from folio.transaction_review import references, payment_status

    # Keep both the receipt view and reverse payment links consistent when an
    # old review refers to a subsequently withheld statement.
    for info in reviewed.values():
        comparison = info.get("bank_review")
        if comparison:
            valid = [m for m in comparison["matches"] if m["id"] in movements]
            if len(valid) != len(comparison["matches"]):
                info["bank_review"] = dict(
                    status="Possible match" if valid else "No match",
                    reason="An excluded movement was removed. Check the original statement.",
                    matches=valid,
                )
    payments = references(db, rid, reviewed, records)
    related_movements = {}
    for code, meta in reviewed.items():
        transfer = meta.get("bank_fee", {}).get("transfer")
        if transfer in movements:
            related_movements.setdefault(code, []).append(transfer)
            related_movements.setdefault(transfer, []).append(code)
        for key in ("settlement", "linked_statement"):
            target = meta.get(key)
            if target and target in reviewed:
                related_movements.setdefault(code, []).append(target)
                related_movements.setdefault(target, []).append(code)
    for row, d in records:
        tentative = row["id"] in possible
        ev = json.loads(row["event"] or "{}")
        paths = json.loads(row["paths"])
        path = Path(paths[0]) if paths else Path("")
        kind = "possible_income" if tentative else d["kind"]
        if trade_section(d) == "costs" or kind == "service_detail":
            company = profile.get("company", {}).get("name")
            info = reviewed.get(row["id"], {})
            trusted = (
                "merchant" in d["overrides"]
                or "merchant" in info.get("supplier_fields", {})
                or "merchant" in info.get("web_edit", {}).get("values", {})
            )
            d["merchant"] = (
                clean_supplier(d.get("merchant"), company)
                if trusted
                else resolve_supplier(d, company)
            )
        buyer = d.get("customer")
        if kind == "sales_invoice" and not buyer:
            match = re.search(
                r"(?im)^BILL TO[ \t]*\nInvoice date \d\d/\d\d/\d{4}[ \t]+([^\n]+)",
                d.get("text") or "",
            )
            if match:
                buyer = match[1]
        title = (
            (buyer if kind == "sales_invoice" else None)
            or d.get("merchant")
            or d.get("description")
            or d.get("category")
            or path.name
        )
        fields = {
            k: d[k]
            for k in (
                "merchant",
                "customer",
                "reference",
                "due_date",
                "payment_date",
                "net",
                "vat",
                "gross",
                "payable",
                "third_party",
                "third_party_number",
                "credit_amount",
                "credit_number",
                "component_ids",
                "account",
                "amount",
                "category",
                "row",
                "value_date",
                "payee",
                "communication",
                "confidence",
                "issues",
            )
            if d.get(k) not in (None, "", [])
        }
        if (paid := reviewed.get(row["id"], {}).get("paid_eur")) is not None:
            fields["paid_eur"] = paid
        comparison = reviewed.get(row["id"], {}).get("bank_review")
        if comparison:
            fields["bank_review"] = comparison
            for match in comparison["matches"]:
                movement = movements[match["id"]]
                match.update(
                    {
                        k: movement.get(k)
                        for k in (
                            "kind",
                            "date",
                            "value_date",
                            "amount",
                            "currency",
                            "payee",
                            "communication",
                            "reference",
                            "description",
                            "row",
                            "account",
                        )
                    }
                )
        info = reviewed.get(row["id"], {})
        state = info.get("support_status") or info.get("visa_status") or ""
        if kind in (
            "purchase_invoice",
            "sales_invoice",
            "receipt",
            "card_slip",
            "credit_note",
            "refund",
        ) and not d.get("duplicate_of"):
            fields["can_correct"] = True
            if info.get("web_edit", {}).get("values"):
                fields["correction"] = "Applied from profile"
        if kind in ("visa", "card_statement", "bank"):
            if row["id"] in related_movements:
                fields["linked_movements"] = list(
                    dict.fromkeys(related_movements[row["id"]])
                )
            if info.get("settlement"):
                fields["settlement"] = info["settlement"]
            if info.get("linked_statement"):
                fields["statement"] = info["linked_statement"]
            if kind == "visa":
                fields["direction"] = (
                    "Visa card movement · monthly settlement counted separately in bank cash flow."
                )
                if d.get("original_currency"):
                    fields["foreign_amount"] = (
                        f'{d["original_currency"]} {d["original_amount"]/100:,.2f}'
                    )
            if state == "Visa settlement":
                fields["direction"] = (
                    "Monthly Visa payment. Included once in cash flow, excluded from purchase totals."
                )
        if kind in ("bank", "visa"):
            state = payment_status(d, payments[row["id"]], fields, state)
            if d.get("payee"):
                title = d["payee"]
            if deduction := info.get("credit_fee"):
                fields.update(
                    transfer_gross_eur=deduction["gross"],
                    deducted_fee_eur=deduction["expense"],
                )
            if fee := info.get("bank_fee"):
                title = fee["category"] + " · Bank fees"
                fields["direction"] = " · ".join(
                    filter(None, ["Bank statement supports this fee", fee.get("basis")])
                )
                fields["category"] = fee["category"]
            if social := info.get("social_contribution"):
                fields["direction"] = (
                    "Social contributions · "
                    + social
                    + ". Verify against the fund statement before posting."
                )

            if d.get("description"):
                fields["description"] = d["description"]
            if d.get("document"):
                fields["document"] = d["document"]
        if reviewed.get(row["id"], {}).get("owner_transfer"):
            state = "Owner transfer"
            fields["direction"] = (
                "Transfer with the owner’s personal account. Check the accounting classification."
            )
        wht = info.get("withholding")
        if wht:
            label = (
                "Withholding reminder"
                if wht["kind"] == "WHT_REMINDER"
                else "Bedrijfsvoorheffing"
            )
            title = label + " · " + wht["period"]
            state = wht["status"] or "Review"
            fields.update(
                amount=wht["amount"],
                direction=" · ".join(filter(None, [state, wht["reconciliation"]])),
            )
            d.update(gross=wht["amount"], currency="EUR", number=wht["period"])
            if wht.get("bank_id") in movements:
                fields["linked_movements"] = [wht["bank_id"]]
        vat_return = reviewed.get(row["id"], {}).get("vat_return")
        if vat_return:
            title = "VAT return · " + vat_return["period"]
            state = vat_return["status"] or "Review"
            fields["direction"] = " · ".join(
                filter(
                    None, [vat_return["direction"], state, vat_return["reconciliation"]]
                )
            )
            fields["amount"] = vat_return["amount"]
            d.update(
                gross=vat_return["amount"], currency="EUR", number=vat_return["period"]
            )
        if row["id"] in warnings:
            fields["direction"] = CROSS_CHECK
            state = "Invoice verified · payment unknown"
        if d.get("duplicate_of"):
            state = "Duplicate copy"
            fields["direction"] = (
                "Excluded copy. Retained document " + d["duplicate_of"]
            )
            ev = {}
        elif d.get("duplicate_review"):
            state = (
                "Disputed total"
                if d["duplicate_review"] == CONFLICT
                else "Possible duplicate"
            )
            fields["direction"] = d["duplicate_review"]
            ev = {}
        elif d.get("invoice_copies"):
            fields["direction"] = " ".join(
                filter(
                    None,
                    [
                        fields.get("direction"),
                        "Ignored matching copies · " + ", ".join(d["invoice_copies"]),
                    ],
                )
            )
        if tentative:
            state = "Confirm direction"
            fields["direction"] = CHECK
            ev = {}
        if ev:
            balance = ev.get("period_open", ev["due"] - ev["paid"])
            fields.update(allocated_eur=ev["paid"], open_eur=balance)
            if ev.get("deducted_fee"):
                fields.update(
                    deducted_fee_eur=ev["deducted_fee"],
                    net_credit_eur=ev["paid"] - ev["deducted_fee"],
                )
            if ev.get("reissue_check"):
                fields["invoice_check"] = ev["reissue_check"]
            state = (
                "Settled" if not balance else "Partially paid" if ev["paid"] else "Open"
            )
        if statement := d.get("coda"):
            fields["coda_statement"] = statement.get("number") or statement.get("index")
            for key in (
                "opening_date",
                "closing_date",
                "opening_balance",
                "closing_balance",
            ):
                fields[key] = statement.get(key)
        if d.get("coda_withheld") or (kind == "blocked" and d.get("conflict")):
            state = "Excluded movement"
            fields["direction"] = d.get("coda_withheld") or "Conflicting bank reference."
        elif d.get("coda_duplicate_of"):
            state = "Duplicate statement"
            fields["direction"] = (
                "Excluded from bank totals. Original record " + d["coda_duplicate_of"]
            )
        elif kind == "bank_statement" and statement:
            state = "No movements"
            fields["direction"] = (
                "Empty CODA statement. The account balance stayed unchanged."
            )
        preview = path.suffix.lower() in (
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tif",
            ".tiff",
            ".webp",
        )
        uid = add(
            row["id"],
            "document",
            kind,
            title,
            d.get("number") or d.get("reference"),
            d.get("date"),
            d.get("gross") if d.get("gross") is not None else d.get("amount"),
            d.get("currency"),
            state,
            d.get("text"),
            fields,
            path.name,
            preview,
            row["page"],
        )
        if fields.get("can_correct"):
            editable[uid] = (
                row["id"],
                str(row["settings"]),
                info.get("web_edit", {}).get("version", 0),
            )
        if ev:
            events.append((uid, ev))
        if kind == "ledger":
            ledger.append(d)
        items[-1]["trade"] = (
            ""
            if d.get("duplicate_of")
            else "income" if tentative else trade_section(ev or d)
        )
        docs[row["id"]] = items[-1]
        if paths and (
            preview or path.suffix.lower() in {".xml", ".ubl", ".csv", ".xlsx"}
        ):
            assets[uid] = (source / path, row["hash"], row["page"] or 1)
    from review_tasks import CLOSED, codes

    history = {
        row["action"]: dict(json.loads(row["detail"]), status=row["status"])
        for row in db.execute(
            "select action,status,detail from history where run=? order by action",
            (rid,),
        )
    }
    queue_file = checked(workspace / "state" / (rid + ".tasks.json"), workspace)
    if queue_file.is_file():
        queue = json.loads(queue_file.read_text())
        expected = {i for i, a in history.items() if a["status"] not in CLOSED}
        seen = [i for group in queue for i in group["members"]]
        if len(seen) != len(expected) or set(seen) != expected:
            raise ValueError("Incomplete task index")
    else:
        queue = [
            dict(code=i, members=[i], title=a["message"], fix="")
            for i, a in history.items()
            if a["status"] not in CLOSED
        ]
    for group in queue:
        checks = [history[i] for i in group["members"]]
        d = dict(checks[0], message=group["title"])
        refs = list(dict.fromkeys(code for a in checks for code in codes(a)))
        steps = [
            dict(action=i, message=history[i]["message"], documents=codes(history[i]))
            for i in group["members"]
        ]
        if refs and all(code in retired for code in refs):
            continue
        evidence = [docs[code] for code in refs if code in docs]
        if (
            any(e["kind"] == "possible_income" for e in evidence)
            and CHECK not in d["message"]
        ):
            d["message"] = CHECK + " " + d["message"]
        caption = (
            " · ".join(filter(None, [evidence[0]["title"], evidence[0]["number"]]))
            if evidence
            else ""
        )
        uid = add(
            group["code"],
            "finding",
            d["status"],
            d["message"],
            d.get("owner"),
            d.get("due"),
            state=d["status"],
            body=d["message"],
            filename=(f"{len(checks)} checks" if len(checks) > 1 else caption),
            fields={
                "owner": d.get("owner"),
                "due_date": d.get("due"),
                "closure": d.get("closure"),
                "references": " ".join(refs) or d.get("refs"),
                "correction_steps": group["fix"],
                "checks": steps,
                "documents": [str(e["id"]) for e in evidence],
            },
        )
        for code in refs:
            if code in docs:
                edges.append(dict(finding=uid, document=docs[code]["id"]))
                docs[code]["related"] += 1
                items[-1]["related"] += 1
    folder = checked(output / run["period"] / rid, output)
    advice = ""
    for name in (
        "advice.md",
        "missing-documents.md",
        "invoice-aging.md",
        "tax-drafts/README.md",
        "tax-drafts/schedule.csv",
    ):
        path = checked(folder / name, output)
        if path.is_file():
            body = path.read_text()
            if name == "advice.md":
                advice = body
            add(
                name,
                "report",
                "report",
                name.replace("tax-drafts/README.md", "Tax drafts")
                .split(".")[0]
                .replace("-", " ")
                .capitalize(),
                body=body,
                filename=name,
            )
    for sub in ("assessments", "calculated", "tax-drafts"):
        for path in sorted(checked(folder / sub, output).rglob("*.pdf")):
            checked(path, output)
            name = str(path.relative_to(folder))
            uid = add(name, "report", "pdf", path.stem, filename=name, preview=True)
            assets[uid] = (path, None, 1)
    from folio.transaction_review import transaction_edges

    matches, candidates, movements_by_item = transaction_edges(
        docs, payments, related_movements
    )
    from suggestions import candidates as suggest_documents

    matched_ids = {m["target_id"] for m in matches}
    for item, detail in zip(items, details, strict=True):
        fields = json.loads(detail["fields"])
        item["payable"] = fields.get("payable")
        item["paid_eur"] = fields.get("paid_eur")
        item["bank_status"] = (fields.get("bank_review") or {}).get("status")
        if item["id"] in matched_ids and not item["bank_status"]:
            item["bank_status"] = "Document matched"
    suggestions = list(
        suggest_documents(
            docs,
            movements,
            matched_ids,
            candidates,
            texts={d["id"]: d["body"] for d in details},
        )
    )
    for table, rows in [
        (Item, items),
        (MatchSuggestion, suggestions),
        (Detail, details),
        (links, edges),
        (matched_documents, matches),
        (candidate_documents, candidates),
        (movement_links, movements_by_item),
    ]:
        if rows:
            writer.execute(insert(getattr(table, "__table__", table)), rows)

    calc = checked(folder / "calculated/calculations.json", output)
    calculated = json.loads(calc.read_text()) if calc.is_file() else {}
    result = summarize(run, accounting, events, ledger, advice, calculated)
    from suppliers import publish

    publish(writer, pid, run["period"], result, items, details, profiles)
    scoped = [
        r
        for r in docs.values()
        if not r["dated"] or result["start"] <= r["dated"] <= result["end"]
    ]
    fee_rows = [r for r in scoped if r["kind"] == "bank" and r["state"] == "Bank fees"]
    deductions = [
        reviewed[r["code"]]["credit_fee"]["expense"]
        for r in scoped
        if r["kind"] == "bank" and reviewed.get(r["code"], {}).get("credit_fee")
    ]
    result["bankFees"] = dict(
        count=len(fee_rows),
        amount=sum(deductions) - sum(r["cents"] for r in fee_rows),
        deducted=sum(deductions),
        deductedCount=len(deductions),
    )
    recognized = [
        r for r in scoped if r["code"] in warnings and r["code"] not in excluded
    ]
    if (
        recognized
        and result["profit"] is None
        and not any("invoice_resolution" in v for v in reviewed.values())
    ):
        # Historical runs may predate issuer recognition. Never invent payments.
        existing = {uid for uid, ev in events if ev["kind"] == "sales_invoice"}
        extra = [r for r in recognized if r["id"] not in existing]
        if extra and (result["income"] is not None or not existing):
            result["income"] = (result["income"] or 0) + sum(r["cents"] for r in extra)
    result["coverage"] = dict(
        recognized=len(recognized),
        disputed=len({r["number"] for r in scoped if r["state"] == "Disputed total"}),
        potential_duplicates=sum(r["state"] == "Possible duplicate" for r in scoped),
        copies=sum(
            r["state"] == "Duplicate copy"
            and r["kind"] in ("purchase_invoice", "sales_invoice")
            for r in scoped
        ),
        documents=len(scoped),
        findings=sum(
            r["category"] == "finding"
            and r["kind"] not in ("resolved", "not_applicable")
            for r in items
        ),
        bank=sum(r["kind"] == "bank" for r in scoped),
        visa=sum(r["kind"] == "visa" for r in scoped),
        possible=sum(r["kind"] == "possible_income" for r in scoped),
    )
    for side in ("income", "costs"):
        group = [r for r in scoped if r["trade"] == side]
        amounts = [
            r["cents"]
            for r in group
            if r["dated"]
            and r["code"] not in excluded
            and r["currency"] == "EUR"
            and r["cents"] is not None
            and r["kind"] not in ("credit_note", "refund")
        ]
        result["coverage"][side] = dict(
            count=len(group),
            readable=len(amounts),
            gross=sum(amounts) if amounts else None,
        )
    if not result["coverage"]["bank"] and not ledger:
        for side in ("income", "costs"):
            result[side + "Open"] = None
    return result


class ReviewConflict(JsonapiError):
    status_code = 409
