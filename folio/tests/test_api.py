import json, os, sys, unittest, tempfile, base64, sqlite3
from pathlib import Path
from fastapi.testclient import TestClient
import pymupdf
from fixture import seed, seed_comparison

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        seed(root)
        w = root / "output/.private"
        w.mkdir()
        for name in ("state", "company"):
            (root / name).rename(w / name)
        for f in (root / "input").iterdir():
            f.rename(root / f.name)
        cls.root = root
        cls.books = w / "state/accounting.sqlite"
        run = "a" * 16
        with sqlite3.connect(cls.books) as db:
            db.execute(
                "insert into documents values('notice','stub',1,1,?)",
                (json.dumps(dict(kind="purchase_invoice", date="2026-02-01")),),
            )
            db.execute("insert into run_sources values(?,'notice',1,'[]')", (run,))
            db.execute(
                "insert into documents values('copy','new-hash',1,1,?)",
                (
                    json.dumps(
                        dict(
                            kind="sales_invoice",
                            date="2026-03-02",
                            gross=43000,
                            currency="EUR",
                        )
                    ),
                ),
            )
            db.execute("insert into run_sources values(?,'copy',1,'[]')", (run,))
        review = w / "state" / (run + ".review.json")
        review.write_text(
            json.dumps(
                {
                    **json.loads(review.read_text()),
                    "copy": dict(
                        kind="sales_invoice",
                        date="2026-03-02",
                        invoice_resolution={"duplicate_of": "sale"},
                    ),
                    "notice": dict(kind="tax_notice", date="2026-04-15"),
                }
            )
        )
        cls.before = cls.books.read_bytes()
        key = "x" * 40
        os.environ.update(REVIEW_WORKSPACE=str(w), REVIEW_PORT="5174", REVIEW_TOKEN=key)
        from app import app

        cls.client = TestClient(
            app,
            base_url="http://127.0.0.1:5174",
            headers={"X-Folio-Client": "review", "X-Folio-Key": key},
        )
        cls.addClassCleanup(cls.client.close)
        cls.items = {
            r["attributes"]["media"]: r["id"]
            for r in cls.client.get("/api/Item").json()["data"]
            if r["attributes"]["media"]
        }

    def test_komptine(self):
        import shutil

        url = "/api/Period/1/komptine"
        args = {"expected_run": "a" * 16}
        missing = self.client.get(url, params=args)
        self.assertEqual(missing.status_code, 200, missing.text[:200])
        self.assertEqual(missing.json()["meta"]["result"], {"available": False})
        directory, summary = seed_comparison(self.books.parent)
        self.addCleanup(shutil.rmtree, directory)
        manifest = directory / "summary.json"
        draft = summary["artifacts"][0]
        path = directory / draft["name"]
        params = dict(args, slot=0, digest=draft["sha256"])

        def download(**changes):
            return self.client.get(url + "_draft", params=params | changes)

        response = self.client.get(url, params=args)
        self.assertEqual(response.status_code, 200, response.text[:200])
        projected = response.json()["meta"]["result"]
        self.assertTrue(projected["available"])
        self.assertEqual(projected["vat"], summary["vat"])
        self.assertNotIn("internal", response.text)
        self.assertEqual(
            self.client.get(url, params=args, headers={"X-Folio-Key": ""}).status_code,
            401,
        )
        self.assertEqual(self.client.post(url).status_code, 405)
        result = download()
        self.assertEqual(result.status_code, 200, result.text[:200])
        content = result.json()["meta"]["result"]["content"]
        self.assertEqual(base64.b64decode(content), path.read_bytes())
        self.assertEqual(download(expected_run="b" * 16).status_code, 409)
        self.assertEqual(download(slot=1).status_code, 422)
        self.assertEqual(download(slot=-1).status_code, 422)
        self.assertEqual(download(digest="0" * 64).status_code, 422)
        for change in (
            {"period": "2025"},
            {"cutoff": "2026-12-30"},
            {"run_id": "../other"},
            {"schema": "unknown"},
            {"metrics": [{"label": "Untrusted", "value": {}}]},
            {"artifacts": [draft | {"name": "../vat-draft.xml"}]},
            {"artifacts": [draft | {"name": "summary.json"}]},
            {"artifacts": [draft | {"name": "audit.json"}]},
            {"artifacts": [draft, draft]},
            {"artifacts": [draft | {"name": "script.js"}]},
        ):
            manifest.write_text(json.dumps(summary | change))
            self.assertEqual(self.client.get(url, params=args).status_code, 422)
            self.assertEqual(download().status_code, 422)
        manifest.write_text(json.dumps(summary))
        original = path.read_bytes()
        path.write_bytes(b"x" * len(original))
        self.assertEqual(download().status_code, 422)
        path.write_bytes(original + b"!")
        self.assertEqual(download().status_code, 422)
        path.unlink()
        outside = self.root / "other.xml"
        outside.write_bytes(original)
        path.symlink_to(outside)
        self.assertEqual(download().status_code, 422)
        path.unlink()
        os.link(outside, path)
        self.assertEqual(download().status_code, 422)
        moved = self.root / "other.json"
        manifest.rename(moved)
        manifest.symlink_to(moved)
        self.assertEqual(self.client.get(url, params=args).status_code, 422)
        manifest.unlink()
        moved.rename(manifest)
        relocated = directory.rename(self.root / "moved")
        # Restore the fixture even when the assertion fails.
        self.addCleanup(relocated.rename, directory)
        directory.symlink_to(relocated)
        self.addCleanup(directory.unlink)
        self.assertEqual(self.client.get(url, params=args).status_code, 422)
        self.assertEqual(self.before, self.books.read_bytes())

    def test_coda_run_projection(self):
        import snapshot

        review = self.books.parent / ("a" * 16 + ".review.json")
        raw = review.read_bytes()
        self.addCleanup(snapshot.load)
        self.addCleanup(review.write_bytes, raw)
        metadata = json.loads(raw)
        statement = dict(
            number="007",
            index=1,
            count=1,
            opening_date="2026-03-01",
            closing_date="2026-03-31",
            opening_balance=5000,
            closing_balance=2440,
        )
        metadata["near"].update(coda=statement)
        metadata["bank"] = dict(
            kind="blocked", date="2026-03-10", conflict=True, coda_withheld="Overlap"
        )
        metadata["notice"] = dict(
            kind="bank_statement",
            date="2026-03-31",
            coda=statement | {"count": 0, "closing_balance": 5000},
        )

        def replay():
            review.write_text(json.dumps(metadata))
            snapshot.load()
            return {
                row["attributes"]["code"]: row
                for row in self.client.get("/api/Document").json()["data"]
            }

        def detail(row):
            res = self.client.get("/api/Detail/" + row["id"])
            return json.loads(res.json()["data"]["attributes"]["fields"])

        docs = replay()
        self.assertEqual(detail(docs["bank"])["direction"], "Overlap")
        self.assertEqual(detail(docs["near"])["coda_statement"], "007")
        self.assertEqual(detail(docs["near"])["closing_balance"], 2440)
        self.assertEqual(docs["notice"]["attributes"]["state"], "No movements")
        metadata["near"].update(coda_duplicate_of="original")
        metadata["DOC-" + "1" * 16]["bank_review"]["matches"][0]["id"] = "near"
        docs = replay()
        self.assertEqual(docs["near"]["attributes"]["state"], "Duplicate statement")
        self.assertEqual(detail(docs["DOC-" + "1" * 16])["bank_review"]["matches"], [])
        transactions = self.client.get("/api/Transaction").json()["data"]
        self.assertEqual([r["attributes"]["code"] for r in transactions], ["visa"])
        period = self.client.get("/api/Period/1").json()["data"]["attributes"]
        self.assertEqual(json.loads(period["metrics"])["coverage"]["bank"], 0)
        self.assertEqual(self.before, self.books.read_bytes())

    def test_supplier_identity(self):
        from supplier_identity import resolve
        from suppliers import directory
        from types import SimpleNamespace

        for heading in (
            "Invoice",
            "VAT Invoice",
            "Factuur Nr 1",
            "Opgelet: deze pdf werd gegenereerd door Billit als voorbeeld van de inhoud van het UBL-bestand. Deze weergave is geen officieel document.",
        ):
            d = dict(merchant=heading, text=heading + "\nCustomer\nBuyer BV")
            self.assertIsNone(resolve(d))
            d["text"] = heading + "\nSupplier: Example GmbH\nCustomer: Buyer BV"
            self.assertEqual(resolve(d), "Example GmbH")
        self.assertIsNone(
            resolve(dict(merchant="Invoice", text="Invoice\nBuyer BV"), "Buyer BV")
        )
        rows = [
            (
                SimpleNamespace(
                    kind="receipt", trade="costs", code=str(i), id=i, dated="", state=""
                ),
                json.dumps(dict(merchant=name)),
            )
            for i, name in enumerate(["VAT Invoice", "Example GmbH"])
        ]
        rows.append(
            (
                SimpleNamespace(kind="bank", id=2, dated="", cents=-50),
                json.dumps(dict(payment_references=[dict(code="1", possible=True)])),
            )
        )
        groups = directory(rows, "", "")
        self.assertEqual(
            [(g["name"], g["payments"]) for g in groups], [("Example GmbH", [])]
        )

    def test_comments(self):
        import snapshot

        tx = self.client.get("/api/Transaction").json()["data"][0]["id"]
        for uid in (tx, self.items["pdf"]):
            url = "/api/Item/" + uid
            r = self.client.post(
                url + "/add_comment",
                json={"meta": {"args": {"body": "Private " + uid}}},
            )
            self.assertEqual(r.status_code, 200, r.text[:200])
        snapshot.load()
        for uid in (tx, self.items["pdf"]):
            rows = self.client.get("/api/Item/" + uid + "/comments").json()["data"]
            self.assertEqual(
                [r["attributes"]["body"] for r in rows], ["Private " + uid]
            )

    def test_ubl(self):
        import io, zipfile, xml.etree.ElementTree as ET

        ids = {
            r["attributes"]["code"]: int(r["id"])
            for r in self.client.get("/api/Transaction").json()["data"]
        }

        def export(selection):
            return self.client.post(
                "/api/Period/1/export_ubl",
                json={"meta": {"args": dict(ids=selection, statements=False)}},
            )

        self.assertEqual(export([int(self.items["pdf"])]).status_code, 422)
        res = export([ids["bank"], ids["visa"], ids["bank"]])
        self.assertEqual(res.status_code, 200, res.text[:200])
        data = base64.b64decode(res.json()["meta"]["result"]["content"])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            bank, visa = json.loads(z.read("manifest.json"))
            self.assertEqual(z.read(bank["matched"][0]["path"]), b"<Invoice/>")
            self.assertFalse(visa["matched"])
            self.assertTrue(
                z.read(visa["possible_unconfirmed"][0]["path"]).startswith(b"\x89PNG")
            )
            for entry, tag, amount in [
                (bank, "CreditLineAmount", "200.00"),
                (visa, "DebitLineAmount", "25.50"),
            ]:
                root = ET.fromstring(z.read(entry["ubl"]))
                self.assertEqual(root.findtext(".//{*}" + tag), amount)
                self.assertEqual(
                    len(root.findall("{*}AdditionalDocumentReference")),
                    len(entry["matched"]),
                )
                self.assertIsNone(entry["statement"])
            self.assertNotIn(b"Private", data)

    def test_supplier_credit_evidence(self):
        from suppliers import directory
        from types import SimpleNamespace

        def row(code, trade="", kind="credit_note", **fields):
            return SimpleNamespace(
                code=code,
                id=code,
                kind=kind,
                trade=trade,
                dated="2026-03-01",
                state="Review",
            ), json.dumps(fields)

        rows = [
            row("credit"),
            row("other"),
            row("sale", "income"),
            row(
                "bill",
                "costs",
                "purchase_invoice",
                merchant="Supplier",
                component_ids=["credit", "sale"],
            ),
        ]
        (profile,) = directory(rows, "2026-01-01", "2026-12-31")
        self.assertEqual([d["id"] for d in profile["documents"]], ["bill", "credit"])

    def test_supplier_directory(self):
        path = "/api/Supplier"
        res = self.client.get(
            path
            + "?filter[period_id]=1&include=documents,transactions,costs,period&sort=name"
        )
        self.assertEqual(res.headers["content-type"], "application/vnd.api+json")
        rows = res.json()["data"]
        self.assertEqual([r["attributes"]["name"] for r in rows], ["Shop", "Supplier"])
        self.assertEqual(
            {r["type"] for r in res.json()["included"]},
            {"Document", "Transaction", "Costs", "Period"},
        )
        self.assertEqual(
            self.client.get(path + "?filter[period_id]=999").json()["data"], []
        )
        self.assertEqual(
            self.client.get(path + "?sort=name&page[limit]=1&page[offset]=1").json()[
                "data"
            ][0]["id"],
            rows[1]["id"],
        )
        self.assertEqual(
            {
                r["id"]
                for r in self.client.get("/api/Period/1/suppliers").json()["data"]
            },
            {r["id"] for r in rows},
        )
        for row in rows:
            self.assertEqual(row["type"], "Supplier")
            url = path + "/" + row["id"]
            self.assertEqual(
                self.client.get(url).json()["data"]["attributes"], row["attributes"]
            )
            self.assertEqual(self.client.get(url + "/period").json()["data"]["id"], "1")
            self.assertEqual(self.client.patch(url).status_code, 405)
            for rel in ["documents", "transactions", "costs"]:
                related = self.client.get(url + "/" + rel).json()["data"]
                self.assertEqual(
                    len(related), int(rel != "transactions" or row == rows[0])
                )
                self.assertEqual(
                    [r["id"] for r in related],
                    [r["id"] for r in row["relationships"][rel]["data"]],
                )
                for r in related:
                    inverse = self.client.get(
                        "/api/" + r["type"] + "/" + r["id"] + "/suppliers"
                    ).json()["data"]
                    self.assertEqual([x["id"] for x in inverse], [row["id"]])
        for old in ["/api/suppliers", "/api/profile-notes", "/api/corrections/1"]:
            self.assertEqual(self.client.get(old).status_code, 404)

    def test_documents_and_findings(self):
        def read(path):
            result = self.client.get("/api/" + path)
            self.assertEqual(result.status_code, 200, path)
            self.assertEqual(result.headers["content-type"], "application/vnd.api+json")
            return result.json()["data"]

        for resource, category in [("Document", "document"), ("Finding", "finding")]:
            rows = read(resource + "?filter[period_id]=1&sort=id")
            self.assertTrue(rows)
            self.assertEqual({r["attributes"]["category"] for r in rows}, {category})
            self.assertEqual({r["type"] for r in rows}, {resource})
            self.assertEqual(
                {r["id"] for r in rows},
                {r["id"] for r in read("Period/1/" + category + "s")},
            )
            self.assertEqual(read(resource + "?filter[period_id]=999"), [])
            self.assertEqual(
                read(resource + "?page[limit]=1&sort=id")[0]["id"], rows[0]["id"]
            )
            url = resource + "/" + rows[0]["id"]
            self.assertEqual(read(url + "/item")["id"], rows[0]["id"])
            self.assertEqual(read(url + "/period")["id"], "1")
            self.assertEqual(self.client.patch("/api/" + url).status_code, 405)
        self.assertEqual(
            self.client.get("/api/Finding/" + self.items["pdf"]).status_code, 404
        )
        for finding in read(
            "Finding?include=documents,suppliers,transactions,candidate_transactions"
        ):
            url = "Finding/" + finding["id"]
            self.assertEqual(read(url + "/transactions"), [])
            for name, kind, count, reverse in [
                ("documents", "Document", 2, "findings"),
                ("suppliers", "Supplier", 2, "findings"),
                ("candidate_transactions", "Transaction", 1, "candidate_findings"),
            ]:
                targets = read(url + "/" + name)
                self.assertEqual(len(targets), count)
                self.assertEqual(
                    {r["id"] for r in targets},
                    {r["id"] for r in finding["relationships"][name]["data"]},
                )
                for t in targets:
                    self.assertEqual(t["type"], kind)
                    self.assertIn(
                        finding["id"],
                        [r["id"] for r in read(kind + "/" + t["id"] + "/" + reverse)],
                    )
        self.assertEqual(
            read("Document/" + self.items["image"] + "/candidate_transactions")[0][
                "attributes"
            ]["kind"],
            "visa",
        )

    def test_shared_queue_and_totals(self):
        # Exercise the same grouped filter, sparse fields and summary as Folio.
        docs = self.client.get("/api/Document?filter[period_id]=1&sort=id").json()["data"]
        queue = [r for r in docs if r["attributes"]["related"] > 0]
        self.assertTrue(queue)
        path = "/api/Period/1/document_summary"
        self.assertEqual(self.client.get(path, headers={"X-Folio-Key": ""}).status_code, 401)
        self.assertEqual(self.client.post(path).status_code, 405)
        counts = self.client.get(path).json()["meta"]["result"]
        for name, records in (("documents", docs), ("queue", queue)):
            self.assertEqual(counts[name], {
                "total": len(records),
                "reviewed": sum(r["attributes"]["mark"] == "reviewed" for r in records),
                "kinds": sorted({r["attributes"]["kind"] for r in records}),
            })
        filters = {"and": [
            {"name": "period_id", "op": "eq", "val": 1},
            {"name": "related", "op": "gt", "val": 0},
        ]}
        expected = sorted(queue, key=lambda r: r["attributes"]["dated"], reverse=True)
        for offset, row in enumerate(expected):
            page = self.client.get("/api/Document", params={
                "filter": json.dumps(filters), "sort": "-dated",
                "fields[Document]": "period_id,dated,related",
                "page[offset]": offset, "page[limit]": 1,
            }).json()
            self.assertEqual(page["meta"]["total"], len(queue))
            self.assertEqual([r["id"] for r in page["data"]], [row["id"]])
            self.assertEqual(set(page["data"][0]["attributes"]), {"period_id", "dated", "related"})

    def test_local_ledger_has_no_demo_accounts(self):
        from models import Base, EXPOSED
        self.assertTrue({"Client", "Task", "UserProfile", "_account"}.isdisjoint(Base.metadata.tables))
        self.assertTrue(all(model.http_methods == ["GET"] for model in EXPOSED))
        self.assertNotIn("client_id", Base.metadata.tables["Period"].c)
        self.assertNotIn("client_id", Base.metadata.tables["Comment"].c)
        self.assertEqual(self.client.post("/auth/login").status_code, 405)

    def test_match_suggestions(self):
        (tx,) = self.client.get(
            "/api/Transaction?filter[state]=Missing%20support"
        ).json()["data"]
        path = "/api/Transaction/" + tx["id"]
        self.assertEqual(self.client.get(path + "/documents").json()["data"], [])
        self.assertEqual(self.client.get(path + "/candidates").json()["data"], [])
        links = self.client.get(path + "/suggestions").json()["data"]
        result = self.client.get(
            "/api/MatchSuggestion?filter[transaction_id]="
            + tx["id"]
            + "&sort=rank&include=document"
        ).json()
        self.assertEqual([x["id"] for x in links], [x["id"] for x in result["data"]])
        self.assertEqual([x["attributes"]["rank"] for x in links], [1, 2])
        self.assertEqual(
            result["data"][0]["relationships"]["document"]["data"]["id"],
            self.items["image"],
        )
        self.assertIn("0.10 difference", links[0]["attributes"]["basis"])
        self.assertEqual(self.before, self.books.read_bytes())

    def test_transactions(self):
        path = "/api/Transaction"
        res = self.client.get(
            path
            + "?filter[period_id]=1&sort=kind&include=suppliers,documents,candidates,period,item"
        )
        self.assertEqual(res.headers["content-type"], "application/vnd.api+json")
        data = res.json()["data"]
        self.assertEqual(
            [r["attributes"]["kind"] for r in data], ["bank", "bank", "visa"]
        )
        self.assertEqual({r["type"] for r in data}, {"Transaction"})
        self.assertEqual(
            {
                r["id"]
                for r in self.client.get("/api/Period/1/transactions").json()["data"]
            },
            {r["id"] for r in data},
        )
        self.assertEqual(
            self.client.get(path + "?filter[period_id]=999").json()["data"], []
        )
        self.assertEqual(
            self.client.get(path + "?filter[kind]=visa").json()["data"][0]["id"],
            data[-1]["id"],
        )
        self.assertEqual(
            self.client.get(path + "/" + self.items["pdf"]).status_code, 404
        )
        for row in data:
            i = int(row["attributes"]["kind"] == "visa")
            url = path + "/" + row["id"]
            self.assertEqual(self.client.patch(url).status_code, 405)
            self.assertEqual(
                self.client.get(url + "/item").json()["data"]["id"], row["id"]
            )
            self.assertEqual(self.client.get(url + "/period").json()["data"]["id"], "1")
            for rel, expected in [
                ("documents", int(row["attributes"]["code"] == "bank")),
                ("candidates", i),
                ("suppliers", i),
                ("linked_movements", 0),
            ]:
                targets = self.client.get(url + "/" + rel).json()["data"]
                self.assertEqual(len(targets), expected)
                self.assertEqual(
                    [t["id"] for t in targets],
                    [t["id"] for t in row["relationships"][rel]["data"]],
                )
                for target in targets:
                    reverse = (
                        "candidate_transactions"
                        if rel == "candidates"
                        else "transactions"
                    )
                    related = self.client.get(
                        "/api/" + target["type"] + "/" + target["id"] + "/" + reverse
                    ).json()["data"]
                    self.assertEqual(
                        [(t["type"], t["id"]) for t in related],
                        [("Transaction", row["id"])],
                    )

    def test_reviewed_notice(self):
        rows = self.client.get("/api/Item?filter[kind]=tax_notice").json()["data"]
        self.assertEqual([r["attributes"]["dated"] for r in rows], ["2026-04-15"])

    def test_trade_sections(self):
        from snapshot import trade_section

        for issuer, expected in [(True, "income"), (False, "costs"), (None, "")]:
            self.assertEqual(
                trade_section(dict(kind="credit_note", issued_by_company=issuer)),
                expected,
            )
        self.assertEqual(trade_section(dict(kind="refund")), "costs")
        for kind in ("bank", "ledger", "filing"):
            self.assertEqual(trade_section(dict(kind=kind)), "")

    def test_income_costs(self):
        for name, n in [("Income", 1), ("Costs", 2)]:
            data = self.client.get("/api/" + name + "?filter[period_id]=1").json()[
                "data"
            ]
            self.assertEqual(len(data), n)
            rows = self.client.get("/api/Period/1/" + name.lower()).json()["data"]
            self.assertEqual({r["id"] for r in rows}, {r["id"] for r in data})
            for row in rows:
                url = "/api/" + name + "/" + row["id"]
                self.assertEqual(row["type"], name)
                self.assertEqual(
                    self.client.get(url + "/document").json()["data"]["id"], row["id"]
                )
                self.assertEqual(
                    self.client.get(url + "/period").json()["data"]["id"], "1"
                )
                self.assertEqual(self.client.patch(url).status_code, 405)

    def test_profile_notes(self):
        path = "/api/Period/1/store_note"

        def save(path, json, **kwargs):
            return self.client.post(
                path, json={"meta": {"args": {"note": json}}}, **kwargs
            )

        read = "/api/Period/1/profile_notes"
        note = dict(scope="bank", target="Hosting", body="Retrieve invoice")
        self.assertEqual(
            save(path, json=note, headers={"X-Folio-Key": ""}).status_code,
            401,
        )
        self.assertEqual(save(path, json=dict(note, scope="command")).status_code, 422)
        uid = save(path, json=note).json()["meta"]["result"]["id"]
        self.assertEqual(
            self.client.get(read).json()["meta"]["result"][0]["outcome"], None
        )
        index = self.books.parent / ("a" * 16 + ".notes.json")
        index.write_text(json.dumps({uid: dict(version=1, outcome="2 records")}))
        self.assertEqual(
            self.client.get(read).json()["meta"]["result"][0]["outcome"], "2 records"
        )
        updated = dict(note, id=uid, version=1, body="Review amount")
        self.assertEqual(save(path, json=updated).status_code, 200)
        self.assertEqual(save(path, json=updated).status_code, 409)
        self.assertIsNone(self.client.get(read).json()["meta"]["result"][0]["outcome"])
        self.assertEqual(
            save(path, json=dict(updated, version=2, archived=True)).status_code,
            200,
        )
        self.assertEqual(self.client.get(read).json()["meta"]["result"], [])
        self.assertEqual(self.before, self.books.read_bytes())

    def test_corrections(self):
        url = "/api/Item/" + self.items["image"]
        path = url + "/correct"

        def save(path, json, **kwargs):
            return self.client.post(
                path, json={"meta": {"args": {"edit": json}}}, **kwargs
            )

        data = dict(version=0, values=dict(gross=2550))
        self.assertEqual(
            save(path, json=data, headers={"X-Folio-Key": ""}).status_code,
            401,
        )
        self.assertEqual(
            save(path, json=dict(version=0, values=dict(kind="bank"))).status_code,
            422,
        )
        self.assertEqual(save(path, json=data).status_code, 200)
        self.assertEqual(save(path, json=data).status_code, 409)
        self.assertEqual(
            self.client.get(url + "/correction").json()["meta"]["result"]["values"],
            data["values"],
        )
        self.assertEqual(self.before, self.books.read_bytes())

    def test_isolation(self):
        for path in [
            "/api/Item",
            "/ui/admin/admin.yaml",
            "/jsonapi.json",
            f"/api/Item/{self.items['pdf']}/preview",
        ]:
            self.assertEqual(
                self.client.get(path, headers={"X-Folio-Key": ""}).status_code, 401
            )
        self.assertEqual(
            self.client.get(
                "/api/Item", headers={"Origin": "https://example.org"}
            ).status_code,
            403,
        )
        self.assertEqual(self.client.patch("/api/Item/1").status_code, 405)
        self.assertEqual(
            self.client.get("/ui/admin/admin.yaml").text,
            Path("reference/admin.yaml").read_text(),
        )

    def test_review(self):
        url = "/api/Item/" + self.items["pdf"]

        def mark():
            return self.client.post(
                url + "/annotate",
                json={"meta": {"args": dict(mark="flagged", version=0, note="test")}},
                headers={"Content-Type": "application/vnd.api+json"},
            )

        self.assertEqual(mark().status_code, 200)
        self.assertEqual(mark().status_code, 409)
        self.assertEqual(
            self.client.get("/api/Costs/" + self.items["pdf"]).json()["data"][
                "attributes"
            ]["note"],
            "test",
        )
        data = self.client.get(url + "?include=findings").json()
        self.assertEqual(data["data"]["attributes"]["note"], "test")
        self.assertEqual(len(data["included"]), 2)
        with sqlite3.connect(self.root / "state/folio.sqlite") as db:
            self.assertEqual(
                db.execute("select note,mark,version from marks").fetchone(),
                ("test", "flagged", 1),
            )
        self.assertEqual(self.before, self.books.read_bytes())

    def test_previews(self):
        for fmt, count in [("image", 1), ("pdf", 2)]:
            url = f"/api/Item/{self.items[fmt]}/preview"
            data = self.client.get(url + "?thumbnail=true").json()["meta"]["result"]
            self.assertEqual(data["pages"], count)
            pix = pymupdf.Pixmap(base64.b64decode(data["image"]))
            self.assertLessEqual(max(pix.width, pix.height), 420)
            self.assertEqual(self.client.get(url + "?page=3").status_code, 404)
        self.assertNotEqual(
            self.client.get(url + "?page=1").json(),
            self.client.get(url + "?page=2").json(),
        )
        receipt = self.root / "receipt.png"
        self.addCleanup(receipt.write_bytes, receipt.read_bytes())
        receipt.write_bytes(b"changed")
        self.assertEqual(
            self.client.get(f"/api/Item/{self.items['image']}/preview").status_code, 404
        )

    def test_z_accept_evidence(self):
        import snapshot

        uid = self.items["image"]
        url = "/api/Item/" + uid + "/accept_match"

        def accept(code):
            return self.client.post(url, json={"meta": {"args": {"movement": code}}})

        self.assertEqual(accept("bank").status_code, 409)
        self.assertEqual(accept("missing").status_code, 409)
        res = accept("visa")
        self.assertEqual(res.status_code, 200, res.text[:200])
        match = res.json()["meta"]["result"]
        self.assertEqual(match["id"], uid)
        self.assertEqual(match["status"], "Document matched")
        self.assertEqual(match["movement"]["state"], "Receipt matched")
        self.assertEqual(self.client.get(
            "/api/Transaction/" + match["movement"]["id"]
        ).json()["data"]["attributes"]["code"], "visa")
        self.assertNotEqual(accept("near").status_code, 200)
        saved = self.client.post(
            "/api/Item/" + uid + "/annotate",
            json={"meta": {"args": dict(mark="reviewed", note="Checked", version=match["version"])}},
        )
        self.assertEqual(saved.status_code, 200)

        for refresh in (False, True):
            if refresh:
                snapshot.load()
            doc = self.client.get(
                "/api/Document/" + uid + "?include=transactions,candidate_transactions"
            ).json()
            self.assertEqual(doc["data"]["attributes"]["mark"], "reviewed")
            self.assertEqual(
                doc["data"]["attributes"]["bank_status"], "Document matched"
            )
            self.assertEqual(
                [x["attributes"]["code"] for x in doc["included"]], ["visa"]
            )
            self.assertEqual(
                doc["included"][0]["attributes"]["state"], "Receipt matched"
            )
        self.assertEqual(self.books.read_bytes(), self.before)
