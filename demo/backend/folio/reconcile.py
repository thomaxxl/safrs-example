"""Reconcile evidence links without posting a payment."""
import json
from safrs.errors import ValidationError
from .transaction_review import payment_status

OPEN = {
    "Possible match",
    "Multiple candidates",
    "No match",
    "Check currency",
    "Missing date",
    "No statement",
}
BASIS = "Accepted by reviewer"


def apply_matches(execute, pairs, document, movement, required, reason):
    """Update only the pairs admitted by the host, using its scoped executor."""
    def fields(i):
        return json.loads(
            execute("SELECT fields FROM Detail WHERE id=:i", i=i).scalar_one()
        )

    def update(i, data):
        execute(
            "UPDATE Detail SET fields=:data WHERE id=:i",
            i=i,
            data=json.dumps(data, ensure_ascii=False),
        )

    result = None
    for doc, kind, status, tx, source, day, amount, currency, state in pairs:
        if status not in OPEN or state not in {"Missing support", "Check match"}:
            continue
        if execute(
            "SELECT 1 FROM matched_documents WHERE target_id=:d OR transaction_id=:t",
            d=doc,
            t=tx,
        ).first():
            continue
        bill = fields(doc)
        bank = fields(tx)
        if bill.get("bank_review", {}).get("status") not in OPEN:
            continue
        if any(not x.get("possible") for x in bank.get("payment_references", [])):
            continue
        # A candidate may have other movements and vice versa. Remove only
        # displaced suggestions and keep both detail panels consistent.
        for other_tx, other_doc in execute(
            "SELECT transaction_id,target_id FROM candidate_documents WHERE transaction_id=:t OR target_id=:d",
            t=tx,
            d=doc,
        ).all():
            if other_tx != tx:
                other = fields(other_tx)
                refs = [
                    ref
                    for ref in other["payment_references"]
                    if ref["code"] != document
                ]
                other["payment_references"] = refs
                if not refs:
                    execute(
                        "UPDATE Item SET state='Missing support' WHERE id=:i AND state='Check match'",
                        i=other_tx,
                    )
                update(other_tx, other)
            if other_doc != doc:
                other = fields(other_doc)
                review = other["bank_review"]
                matches = [m for m in review["matches"] if m["id"] != movement]
                new_status = (
                    "Multiple candidates"
                    if len(matches) > 1
                    else "Possible match" if matches else "No match"
                )
                review.update(
                    matches=matches,
                    status=new_status,
                    reason="A reviewer linked the other movement to a different document.",
                )
                execute(
                    "UPDATE Item SET bank_status=:s WHERE id=:i",
                    s=new_status,
                    i=other_doc,
                )
                update(other_doc, other)
        execute(
            "DELETE FROM candidate_documents WHERE transaction_id=:t OR target_id=:d",
            t=tx,
            d=doc,
        )
        execute(
            "DELETE FROM MatchSuggestion WHERE transaction_id=:t OR document_id=:d",
            t=tx,
            d=doc,
        )
        execute("INSERT INTO matched_documents VALUES (:t,:d)", t=tx, d=doc)
        if execute("SELECT 1 FROM supplier_items WHERE item_id=:d", d=doc).first():
            execute("DELETE FROM supplier_items WHERE item_id=:t", t=tx)
            execute(
                "INSERT INTO supplier_items SELECT supplier_id,:t FROM supplier_items WHERE item_id=:d",
                t=tx,
                d=doc,
            )
        match = {
            k: bank.get(k)
            for k in (
                "account",
                "description",
                "payee",
                "communication",
                "reference",
                "row",
                "value_date",
            )
        }
        match.update(
            id=movement,
            kind=source,
            date=day,
            amount=amount,
            currency=currency,
            basis=BASIS,
        )
        bill["bank_review"] = dict(
            status="Document matched",
            reason=reason,
            matches=[match],
        )
        new_state = payment_status(
            {}, [dict(code=document, kind=kind, support=True, basis=BASIS)], bank, state
        )
        execute("UPDATE Item SET bank_status='Document matched' WHERE id=:d", d=doc)
        execute("UPDATE Item SET state=:s WHERE id=:t", s=new_state, t=tx)
        update(doc, bill)
        update(tx, bank)
        if required == doc:
            result = {"id": str(tx), "state": new_state}
    if required is not None and result is None:
        raise ValidationError(
            "This match is no longer available. Reload the review.", 409
        )
    return result
