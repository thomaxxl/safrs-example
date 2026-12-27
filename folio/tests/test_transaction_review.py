import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from folio.transaction_review import payment_status


class Payments(unittest.TestCase):
    def test_distinct_transaction_links(self):
        from folio.transaction_review import transaction_edges

        docs = {
            k: dict(id=i, kind=k)
            for i, k in enumerate(
                ["bank", "visa", "card_statement", "receipt", "purchase_invoice"]
            )
        }
        refs = {
            "bank": [
                dict(code="receipt", possible=True),
                dict(code="receipt", support=True),
                dict(code="receipt", allocated=450),
                dict(code="purchase_invoice", possible=True),
                dict(code="missing"),
            ]
        }
        matched, possible, linked = transaction_edges(
            docs, refs, {"bank": ["visa", "card_statement", "missing", "visa"]}
        )
        self.assertEqual(matched, [dict(transaction_id=0, target_id=3)])
        self.assertEqual(possible, [dict(transaction_id=0, target_id=4)])
        self.assertEqual(linked, [dict(transaction_id=0, target_id=i) for i in [1, 2]])

    def test_withholding_evidence(self):
        import sqlite3
        from folio.transaction_review import references

        with sqlite3.connect(":memory:") as db:
            links = references(
                db,
                "test",
                {
                    "notice": {
                        "withholding": {
                            "bank_id": "debit",
                            "reconciliation": "Exact payment details",
                        }
                    }
                },
                [],
            )["debit"]
        self.assertEqual(links[0]["code"], "notice")
        self.assertEqual(
            payment_status({}, links, {}, "Missing support"),
            "Withholding tax settlement",
        )
        self.assertNotIn("allocated", links[0])

    def test_only_complete_invoice_allocations_get_a_tick(self):
        def status(links):
            return payment_status(dict(amount=-5000), links, {}, "Missing support")

        invoice = dict(kind="purchase_invoice", allocated=2500)
        self.assertEqual(status([invoice]), "Partly matched")
        self.assertEqual(status([invoice, invoice]), "Invoice matched")
        self.assertEqual(
            status([dict(kind="receipt", allocated=5000)]), "Receipt matched"
        )
        self.assertEqual(
            status([dict(kind="purchase_invoice", possible=True)]), "Check match"
        )
        self.assertEqual(status([]), "Missing support")
        self.assertEqual(status([dict(kind="vat_return")]), "VAT settlement")

    def test_linked_evidence_is_separate_from_allocation(self):
        from folio.transaction_review import references
        import sqlite3

        with sqlite3.connect(":memory:") as db:
            links = references(
                db,
                "test",
                {
                    "doc": {
                        "bank_review": {
                            "status": "Document matched",
                            "matches": [{"id": "txn", "basis": "Exact reference"}],
                        }
                    }
                },
                [({"id": "doc"}, {"kind": "purchase_invoice"})],
            )["txn"]
        fields = {}
        self.assertEqual(
            payment_status({"amount": -1234}, links, fields, "Document matched"),
            "Invoice matched",
        )
        self.assertTrue(links[0]["support"])
        self.assertNotIn("allocated", links[0])
        self.assertIn("Evidence only", links[0]["basis"])


class Suggestions(unittest.TestCase):
    def test_foreign_visa_offers_nearby_photos_and_original_amount(self):
        from suggestions import candidates

        tx = dict(
            id=1,
            kind="visa",
            dated="2026-03-20",
            currency="EUR",
            cents=-1600,
            state="Missing support",
        )
        raw = dict(
            payee="Example Station", original_currency="KRW", original_amount=-2400000
        )
        photo = dict(
            id=2,
            kind="other",
            media="image",
            dated="2026-03-19",
            currency="",
            cents=None,
            title="Camera",
            code="a",
            bank_status="No match",
            trade="",
            payable=None,
            number="",
            state="",
        )
        docs = dict(
            tx=tx,
            a=photo,
            b=dict(photo, id=3, code="b", kind="receipt", dated="2026-03-12"),
            c=dict(
                photo,
                id=4,
                code="c",
                kind="purchase_invoice",
                media="pdf",
                title="Software",
                currency="EUR",
                cents=1599,
            ),
            d=dict(photo, id=5, code="d", kind="receipt"),
            e=dict(photo, id=6, code="e", kind="receipt", dated="2026-03-17"),
        )
        result = list(candidates(docs, {"tx": raw}, {5}, texts={3: "합계 24,000원"}))
        self.assertEqual([r["document_id"] for r in result], [3, 2, 6])
        self.assertIn("Original Visa amount", result[0]["basis"])
        self.assertIn("Total unreadable", result[1]["basis"])
        self.assertTrue(result[2]["basis"].startswith("Weak match"))
        self.assertEqual(tx["state"], "Missing support")

    def test_suggestion_rules(self):
        from suggestions import candidates

        tx = dict(
            id=1,
            cents=-2000,
            dated="2026-03-10",
            currency="EUR",
            kind="visa",
            state="Missing support",
        )
        doc = dict(
            id=2,
            cents=2550,
            dated="2026-03-09",
            currency="CAD",
            kind="receipt",
            state="",
            bank_status="",
            title="Métrópolis",
            number="ABC-11111",
            trade="costs",
            payable=None,
        )
        raw = dict(payee="Metropols", original_amount=-2550, original_currency="CAD")

        def rank(overrides, matched=()):
            return list(
                candidates(
                    {"tx": tx, "r": dict(doc, code="r", **overrides)},
                    {"tx": raw},
                    matched,
                )
            )

        (result,) = rank({})
        self.assertIn("Similar name", result["basis"])
        self.assertIn("Same amount", result["basis"])
        self.assertFalse(rank({}, {2}))
        self.assertFalse(rank(dict(kind="sales_invoice")))
        self.assertFalse(rank(dict(state="Duplicate copy")))
        self.assertFalse(rank(dict(state="Settled")))
        self.assertFalse(rank(dict(currency="USD", title="Other")))
        self.assertFalse(rank(dict(dated="2025-01-01")))
        raw["communication"] = "INV ABC11111"
        self.assertIn("reference", rank(dict(dated="2025-01-01"))[0]["basis"])
        tx["state"] = "Bank fees"
        self.assertFalse(rank({}))


class UsagePayment(unittest.TestCase):
    def test_annex_is_support_only(self):
        fields = {}
        annex = dict(kind="usage_annex", support=True)
        invoice = dict(kind="purchase_invoice", support=True)
        state = "Missing DIGI main invoice"
        self.assertEqual(payment_status({}, [annex], fields, state), state)
        self.assertEqual(
            payment_status({}, [annex, invoice], fields, state), "Invoice matched"
        )
        self.assertEqual(fields["payment_references"], [annex, invoice])
