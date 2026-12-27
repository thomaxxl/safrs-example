import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from dashboard import summarize, allocate_tax

REPORT = """#### Ledger profit and loss before income tax
| Month | Sales | Other income | Expenses | Pre-tax result |
|---|---:|---:|---:|---:|
| 2026-03 | €300.00 | €2.00 | €102.00 | €200.00 |
| Period | €300.00 | €2.00 | €102.00 | €200.00 |
"""


class Metrics(unittest.TestCase):
    def test_period(self):
        def invoice(day, kind="purchase_invoice", **extra):
            return dict(
                date=day,
                kind=kind,
                currency="EUR",
                net=5000,
                due=6050,
                paid=1050,
                **extra
            )

        events = [
            (1, invoice("2026-01-02", due_date="2026-02-01")),
            (2, invoice("2026-03-10", period_open=3700)),
            (3, invoice("2026-04-04")),
            (4, invoice("2026-03-02", "receipt")),
        ]
        ledger = [
            dict(category="vat", date="2026-03-31", amount=-4000, currency="EUR"),
            dict(category="vat", date="2026-04-01", amount=1500, currency="EUR"),
        ]

        def compute(p, advice=REPORT):
            return summarize(
                dict(period=p, cutoff="2026-12-31"),
                {},
                events,
                ledger,
                advice,
                {
                    "corporate_cents": {
                        "Profit before tax": 20000,
                        "Estimated corporate tax": 4500,
                    }
                },
            )

        m = compute("2026-03")
        self.assertEqual(m["costs"], 10000)
        self.assertEqual(m["profit"], 20000)
        self.assertEqual(m["vat"], 4000)
        self.assertEqual([r["amount"] for r in m["costsOpen"]], [5000, 3700])
        self.assertTrue(m["costsOpen"][0]["overdue"])
        annual = compute("2026")
        self.assertEqual(annual["tax"], 4500)
        self.assertIsNone(m["tax"])
        allocate_tax(m, annual)
        self.assertTrue(m["allocated"])
        self.assertEqual(m["tax"], 4500)
        for key in ["profit", "vat", "tax"]:
            self.assertIsNone(compute("2026", "Result withheld")[key])

    def test_loss_sign_in_playbook_report(self):
        loss = REPORT.replace("€102.00 | €200.00", "€502.00 | −€200.00")
        self.assertEqual(
            summarize(dict(period="2026", cutoff="2026-12-31"), {}, [], [], loss, {})[
                "profit"
            ],
            -20000,
        )
