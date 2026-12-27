"""Apply reviewer evidence to the live projection without posting a payment."""

from sqlalchemy import text
from safrs.errors import ValidationError
from folio.reconcile import OPEN, apply_matches

def apply(connection, document, movement, required=None, client=None):
    verified=set()
    def execute(sql, **params):
        # Imported association tables are evidence, not an authorization grant.
        # Validate secondary IDs too, so a contaminated link cannot update a
        # different client's detail, supplier or candidate state.
        for name,value in params.items():
            if name in {"i","d","t"} and type(value) is int and value not in verified:
                visible=connection.execute(text("SELECT 1 FROM Item i JOIN Period p ON p.id=i.period_id WHERE i.id=:id AND p.client_id=:client"),{"id":value,"client":client}).first()
                if not visible: raise ValidationError("Evidence crosses a client boundary",403)
                verified.add(value)
        return connection.execute(text(sql), params)

    pairs = execute(
        """SELECT d.id,d.kind,d.bank_status,t.id,t.kind,t.dated,t.cents,t.currency,t.state
       FROM Item d JOIN Item t ON d.period_id=t.period_id JOIN Period p ON p.id=d.period_id
       WHERE p.client_id=:client AND d.code=:d AND t.code=:t AND d.category='document' AND t.kind IN ('visa','bank')""",
        d=document,
        t=movement,
        client=client,
    ).all()
    return apply_matches(
        execute, pairs, document, movement, required,
        "Accepted as supporting evidence. You can now mark the invoice reviewed. This does not post a payment.",
    )


def accept(item, movement):
    from db import Session
    from models import Item, ReviewState
    from snapshot import client_of, audit
    from sqlalchemy import update
    import hashlib
    if not isinstance(movement,str) or not 1<=len(movement)<=100 or item.category!="document":
        raise ValidationError("Choose a bank or Visa movement",422)
    cid=client_of(item)
    target=Session.query(Item).filter_by(period_id=item.period_id,code=movement).first()
    if not target or target.kind not in {"bank","visa"}:
        raise ValidationError("Movement unavailable in this client and period",404)
    if item.bank_status not in OPEN:
        raise ValidationError("This document is no longer open for matching",409)
    # Acquire the SQLite write lock with a CAS before inspecting/changing links.
    result=Session.execute(update(Item).where(Item.id==item.id,Item.version==item.version).values(version=Item.version+1).execution_options(synchronize_session=False))
    if result.rowcount!=1: raise ValidationError("Reload the updated document",409)
    apply(Session,item.code,movement,item.id,client=cid)
    id=hashlib.sha256((cid+"\0reconcile\0"+item.code).encode()).hexdigest()
    state=Session.query(ReviewState).filter_by(id=id,client_id=cid).first()
    if state is None:
        Session.add(ReviewState(id=id,client_id=cid,kind="reconcile",target=item.code,version=1,payload={"movement":movement}))
    else:
        state.version+=1;state.payload={"movement":movement}
    audit(cid,"reconcile.accept",item.id)
    Session.flush();Session.expire_all()
    # Report the two changed rows. A reviewer can be viewing both in the
    # same list, with independent review drafts and versions.
    return {
        "status": item.bank_status, "id": str(item.id), "version": item.version,
        "movement": {"id": str(target.id), "state": target.state},
    }
