"""Small disposable playbook run. No dependency on real books or ACME exports."""

import hashlib, sqlite3, json, zipfile
from pathlib import Path
import pymupdf


def seed(root):
    for folder in ("company", "input", "state"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    (root / "company/profile.yaml").write_text("company: {name: Example BV}")
    rid = "a" * 16
    folder = root / "output/2026" / rid
    folder.mkdir(parents=True)
    (folder / "advice.md").write_text("Example advice")
    doc = pymupdf.open()
    for i in [1, 2]:
        page = doc.new_page()
        page.insert_text((55, 60), f"Invoice {i}")
    png = page.get_pixmap().tobytes("png")
    pdf = doc.tobytes()
    with zipfile.ZipFile(root / "input/sample.zip", "w") as z:
        z.writestr("incoming/file.pdf", pdf)
    (root / "input/receipt.png").write_bytes(png)
    sale_data = b"<Invoice/>"
    (root / "input/sale.xml").write_bytes(sale_data)
    with sqlite3.connect(root / "state/accounting.sqlite") as db:
        db.executescript("""
        create table runs(id,period,cutoff,status,created);
        create table run_sources(run,doc,settings,paths);
        create table documents(id,hash,settings,page,data);
        create table events(run,id,data);
        create table allocations(run,bank,event,amount,rationale);
        insert into allocations values('aaaaaaaaaaaaaaaa','bank','sale',20000,'reference');
        create table history(run,action,status,detail);
        """)
        db.execute(
            "insert into runs values(?, '2026','2026-12-31','complete',1)", (rid,)
        )
        db.execute(
            "insert into documents values('bank','bank',1,1,?)",
            (
                json.dumps(
                    dict(kind="bank", date="2026-03-10", amount=20000, currency="EUR")
                ),
            ),
        )
        db.execute(
            "insert into run_sources values(?,'bank',1,?)",
            (rid, json.dumps(["bank.csv"])),
        )
        near = dict(
            kind="bank",
            amount=-2560,
            date="2026-03-03",
            currency="EUR",
            payee="Shop City",
        )
        db.execute(
            "insert into documents values('near','near',1,1,?)", (json.dumps(near),)
        )
        db.execute("insert into run_sources values(?,'near',1,'[]')", (rid,))
        visa = dict(
            kind="visa",
            amount=-2550,
            date="2026-03-01",
            currency="EUR",
            payee="Shop",
            description="Shop",
            reference="TEST-3",
        )
        db.execute(
            "insert into documents values('visa','card',1,1,?)", (json.dumps(visa),)
        )
        db.execute("insert into run_sources values(?,'visa',1,'[]')", (rid,))
        (root / "state" / (rid + ".review.json")).write_text(
            json.dumps(
                {
                    "DOC-"
                    + "1"
                    * 16: dict(
                        kind="receipt",
                        date="2026-03-01",
                        bank_review=dict(
                            status="Possible match",
                            reason="Compare the receipt",
                            matches=[
                                dict(
                                    id="visa",
                                    basis="Document total · Same booking date",
                                )
                            ],
                        ),
                    ),
                    "near": dict(
                        kind="bank", date="2026-03-03", support_status="Missing support"
                    ),
                    "visa": dict(
                        kind="visa", date="2026-03-01", support_status="Check match"
                    ),
                }
            )
        )
        sale = dict(
            kind="sales_invoice",
            customer="Client BV",
            date="2026-03-02",
            gross=43000,
            currency="EUR",
        )
        db.execute(
            "insert into documents values('sale',?,1,1,?)",
            (hashlib.sha256(sale_data).hexdigest(), json.dumps(sale)),
        )
        db.execute(
            "insert into run_sources values(?,'sale',1,?)",
            (rid, json.dumps(["sale.xml"])),
        )
        db.execute(
            "insert into events values(?,'sale',?)",
            (
                rid,
                json.dumps(
                    dict(sale, net=40000, due=43000, paid=20000, due_date="2026-03-31")
                ),
            ),
        )
        for i, (path, data) in enumerate(
            [("sample.zip/incoming/file.pdf", pdf), ("receipt.png", png)]
        ):
            code = "DOC-" + str(i) * 16
            fields = dict(
                kind="receipt" if i else "purchase_invoice",
                merchant="Shop" if i else "Supplier",
                date="2026-03-01",
                gross=2550,
                currency="EUR",
                text="Extracted",
            )
            db.execute(
                "insert into documents values(?,?,1,1,?)",
                (code, hashlib.sha256(data).hexdigest(), json.dumps(fields)),
            )
            db.execute(
                "insert into run_sources values(?,?,1,?)",
                (rid, code, json.dumps([path])),
            )
            db.execute(
                "insert into history values(?,?,?,?)",
                (
                    rid,
                    "action" + str(i),
                    "needs_review",
                    json.dumps(
                        dict(
                            message="Compare amount",
                            refs=code + " DOC-" + str(1 - i) * 16,
                        )
                    ),
                ),
            )


def seed_comparison(state):
    rid = "a" * 16
    directory = state / (rid + ".komptine")
    directory.mkdir()
    draft = b"<example>Draft only</example>"
    (directory / "vat-draft.xml").write_bytes(draft)
    summary = {
        "schema": "accounting.komptine/1",
        "period": "2026",
        "cutoff": "2026-12-31",
        "run_id": rid,
        "revision": "b" * 40,
        "internal": "local comparison metadata",
        "metrics": [{"label": "Komptine pre-tax result", "value": "€359.75"}],
        "issues": [
            {"severity": "blocked", "code": "vat", "message": "Confirm the VAT basis."}
        ],
        "matches": [
            {"document": "DOC-" + "1" * 16, "movement": "near", "basis": "Similar total"}
        ],
        "vat": [
            {"grid": "03", "accounting_cents": 40000, "komptine_cents": 39500},
            {"grid": "59", "accounting_cents": None, "komptine_cents": 0},
        ],
        "artifacts": [
            {
                "name": "vat-draft.xml",
                "label": "VAT draft",
                "sha256": hashlib.sha256(draft).hexdigest(),
                "size": len(draft),
                "internal": "local draft metadata",
            }
        ],
    }
    (directory / "summary.json").write_text(json.dumps(summary))
    return directory, summary


if __name__ == "__main__":
    import sys

    root = Path(sys.argv[1])
    seed(root)
    seed_comparison(root / "state")
    rid = "a" * 16
    with sqlite3.connect(root / "state/accounting.sqlite") as db:
        db.execute(
            "insert into runs values(?, '2026-Q1','2026-03-31','complete',2)",
            ("c" * 16,),
        )
        for i in range(2):
            db.execute(
                "update history set detail=? where action=?",
                (
                    json.dumps(
                        dict(
                            message=("Compare amount", "Confirm date")[i],
                            refs="DOC-" + str(i) * 16,
                        )
                    ),
                    "action" + str(i),
                ),
            )
    (root / "state" / (rid + ".tasks.json")).write_text(
        json.dumps(
            [
                dict(
                    code="TASK-test",
                    members=["action0", "action1"],
                    title="Review originals",
                    fix="Compare each original with the extracted values.",
                )
            ]
        )
    )
