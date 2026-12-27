"""Transactional review and comments over synthetic demo records."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import update
from db import Session
from models import Item, Period, Comment, AuditEvent
from policy import actor, predicate
from safrs.errors import ValidationError


def owned(item):
    obj=Session.query(Item).filter(Item.id==item,predicate(Item)).first()
    if obj is None: raise ValidationError("Record unavailable",404)
    return obj

def client_of(item):
    return Session.query(Period.client_id).filter_by(id=item.period_id).scalar()

def audit(client,action,subject):
    Session.add(AuditEvent(id=uuid.uuid4().hex,client_id=client,actor=actor().id,created=datetime.now(timezone.utc).isoformat(),action=action,subject=str(subject)))

def save(item,mark,note,version):
    obj=owned(item)
    if type(version) is not int or not 0<=version<2**31: raise ValidationError("Invalid version",422)
    result=Session.execute(update(Item).where(Item.id==obj.id,Item.version==version,predicate(Item)).values(mark=mark,note=note,version=version+1).execution_options(synchronize_session=False))
    if result.rowcount!=1: raise ValidationError("Reload the updated review",409)
    Session.expire(obj)
    audit(client_of(obj),"review."+mark,obj.id)
    return version+1

def add_comment(item,body):
    cid=client_of(item);id=uuid.uuid4().hex
    Session.add(Comment(id=id,client_id=cid,code=item.code,created=datetime.now(timezone.utc).isoformat(),body=body))
    audit(cid,"comment.add",item.id)
    Session.flush()
    return {"id":id}
