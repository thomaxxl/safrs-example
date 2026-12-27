"""Summarize the same authorized documents as the paginated Folio lists."""
from sqlalchemy.orm import lazyload, load_only
from db import Session
from .ledger import Document


def document_summary(period, authorize_documents):
    """Count authorized records, using the same date and review rules as the lists."""
    rows = Session.query(Document).filter_by(period_id=period.id).options(
        lazyload("*"),
        load_only(Document.period_id, Document.dated, Document.mark, Document.kind, Document.related),
    )
    # The Period RPC has already checked its parent. Apply the Document scope
    # and object checks too, before deriving any counts or available filters.
    rows = list(authorize_documents(Document, rows))
    label = period.label

    def in_period(date):
        if not date or len(label) != 7:
            return True
        if "Q" not in label:
            return date.startswith(label)
        month = date[5:7]
        return (date[:4] == label[:4] and month.isdigit()
                and str((int(month) + 2) // 3) == label[-1])

    def summarize(items):
        return {
            "total": len(items),
            "reviewed": sum(row.mark == "reviewed" for row in items),
            "kinds": sorted({row.kind for row in items}),
        }

    return {
        "documents": summarize([row for row in rows if in_period(row.dated)]),
        "queue": summarize([row for row in rows if row.related > 0]),
    }
