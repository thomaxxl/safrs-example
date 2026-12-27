"""Apply reviewer evidence to the live projection without posting a payment."""

from sqlalchemy import text
from safrs.errors import ValidationError
from profile_notes import accept_match, Changed
from folio.reconcile import OPEN, apply_matches

def apply(connection, document, movement, required=None):
    def execute(sql, **params):
        return connection.execute(text(sql), params)

    pairs = execute(
        """SELECT d.id,d.kind,d.bank_status,t.id,t.kind,t.dated,t.cents,t.currency,t.state
       FROM Item d JOIN Item t ON d.period_id=t.period_id
       WHERE d.code=:d AND t.code=:t AND d.category='document' AND t.kind IN ('visa','bank')""",
        d=document,
        t=movement,
    ).all()
    return apply_matches(
        execute, pairs, document, movement, required,
        "Accepted as supporting evidence. The playbook will recheck findings on the next run.",
    )


def accept(item, movement):
    import snapshot
    from db import Session

    if not isinstance(movement, str) or not movement or item.bank_status not in OPEN:
        raise ValidationError("Choose an open bank or Visa movement.", 422)
    with snapshot.lock:
        matched = apply(Session, item.code, movement, item.id)
        try:
            accept_match(snapshot.workspace, item.code, movement)
        except Changed:
            raise ValidationError(
                "A match has already been accepted. Reload the review.", 409
            ) from None
    # Matching changes evidence, while marks retain their own optimistic version.
    return dict(status="Document matched", id=str(item.id), version=item.version, movement=matched)
