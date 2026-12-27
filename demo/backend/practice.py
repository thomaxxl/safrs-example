"""An isolated, fictional pair for the otherwise fully matched sample books."""

import json
from sqlalchemy import select
from models import Period, Item, Detail, MatchSuggestion, candidate_documents


def add_practice_periods(connection):
    # This runs inside the seed transaction once. Reserved IDs do not replace
    # existing records. In particular this never reopens an accepted match.
    for index, client in enumerate(("acme", "sandbox")):
        company = connection.scalar(
            select(Period.company).where(Period.client_id == client).order_by(Period.id).limit(1)
        )
        if not company:
            continue
        period = 101 + index * 1_000_000
        invoice = 8_800_000_000_000_000 + index * 1_000_000
        payment = invoice + 1
        doc = f"DOC-{invoice:016x}"
        bank = f"BANK-{payment:016x}"
        supplier = "Juniper Paper Studio"
        reference = "PRACTICE-42"
        basis = "Same supplier, reference and amount"
        connection.execute(Period.__table__.insert().values(
            id=period, client_id=client, company=company, label="Reconciliation practice",
            run="practice-reconciliation", private=False, cutoff="2026-03-31",
            metrics=json.dumps({"practice": True, "incomeOpen": [], "costsOpen": []}),
        ))
        common = dict(
            period_id=period, category="document", title=supplier, number=reference,
            currency="EUR", mark="pending", note="", version=0, related=0, media="",
            payable=None, paid_eur=None, filename="",
        )
        connection.execute(Item.__table__.insert(), [
            dict(common, id=invoice, code=doc, kind="purchase_invoice", trade="costs",
                 dated="2026-03-15", cents=12100, state="Open", bank_status="Possible match"),
            dict(common, id=payment, code=bank, kind="bank", trade="",
                 dated="2026-03-17", cents=-12100, state="Check match", bank_status=None),
        ])
        candidate = dict(id=bank, kind="bank", date="2026-03-17", amount=-12100,
                         currency="EUR", payee=supplier, reference=reference, basis=basis)
        review = dict(status="Possible match", matches=[candidate],
                      reason="Compare the invoice with the bank debit. Select the transaction, accept the match, then mark the invoice reviewed.")
        bill = dict(number=reference, merchant=supplier, net=10000, vat=2100,
                    gross=12100, bank_review=review)
        movement = dict(description="Office stationery", payee=supplier, reference=reference,
                        payment_references=[dict(code=doc, kind="purchase_invoice", basis=basis, possible=True)])
        connection.execute(Detail.__table__.insert(), [
            dict(id=invoice, preview=False, page=1, filename="Practice invoice",
                 body="Juniper Paper Studio\nInvoice PRACTICE-42 · 15 March 2026\n\nStationery  €100.00\nVAT          €21.00\nTotal       €121.00\n\nSynthetic exercise only.",
                 fields=json.dumps(bill)),
            dict(id=payment, preview=False, page=1, filename="Practice statement",
                 body="17 March 2026 · Juniper Paper Studio · PRACTICE-42 · Debit €121.00",
                 fields=json.dumps(movement)),
        ])
        connection.execute(candidate_documents.insert().values(transaction_id=payment, target_id=invoice))
        connection.execute(MatchSuggestion.__table__.insert().values(
            id=client + "-practice", transaction_id=payment, document_id=invoice, rank=1, basis=basis,
        ))
