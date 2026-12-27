"""Resolve authorized fictional originals, including text from the practice period."""
import hashlib
from pathlib import Path
from sqlalchemy import select
from folio.ubl import build_export


def export(period, ids, statements=False):
    from db import Session
    from models import Item, Detail, Period
    from policy import predicate
    from actions import original
    from snapshot import audit

    def evidence(row):
        if period.run == "practice-reconciliation":
            body = Session.scalar(select(Detail.body).where(Detail.id == row.id))
            if not body:
                raise ValueError("Missing practice evidence")
            data = body.encode("utf-8")
            name = "practice-statement.txt" if row.kind == "bank" else "practice-invoice.txt"
            return Path(name), hashlib.sha256(data).hexdigest(), lambda: data
        entry, data = original(row.id)
        return Path(entry["file"]), entry["sha256"], lambda: data

    result = build_export(
        period, ids, statements,
        scope=Item.period_id.in_(select(Period.id).where(predicate(Period))),
        evidence=evidence, prefix="FICTIONAL DEMO · ",
    )
    audit(period.client_id, "ubl.export", period.id)
    return result
