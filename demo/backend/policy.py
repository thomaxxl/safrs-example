"""Application-owned SQL scopes, object checks and transaction write guards."""
from contextvars import ContextVar
from dataclasses import dataclass
from safrs import SAFRSBase
from safrs.errors import ValidationError
from sqlalchemy import false, select, inspect, text

@dataclass(frozen=True)
class Principal:
    id: str
    role: str
    clients: tuple[str, ...]
    client: str | None = None

principal = ContextVar("demo_principal", default=None)

def actor():
    p = principal.get()
    if p is None:
        raise ValidationError("Sign in required", 401)
    return p

def admin():
    if actor().role != "admin":
        raise ValidationError("Administrator access required", 403)

def clients():
    p = actor()
    return (p.client,) if p.client else p.clients

def predicate(model):
    from models import Period, Item, Client
    p = actor()
    name = model.__name__
    if name == "Role":
        return True
    if name == "UserProfile":
        return True if p.role == "admin" else (model.id == p.id) | model.id.in_(select(Client.owner_id).where(Client.id.in_(clients())))
    if name == "AccountantAssignment":
        return (model.client_id == p.client if p.client else True) if p.role == "admin" else false()
    if p.role == "admin" and p.client is None:
        return True
    ids = clients()
    if name == "Client": return model.id.in_(ids)
    if hasattr(model, "client_id"): return model.client_id.in_(ids)
    if hasattr(model, "period_id"):
        return model.period_id.in_(select(Period.id).where(Period.client_id.in_(ids)))
    if name == "Detail":
        return model.id.in_(select(Item.id).where(Item.period_id.in_(select(Period.id).where(Period.client_id.in_(ids)))))
    if name == "MatchSuggestion":
        return model.transaction_id.in_(select(Item.id).where(Item.period_id.in_(select(Period.id).where(Period.client_id.in_(ids)))))
    return false()

class ProtectedResource(SAFRSBase):
    __abstract__ = True
    allow_client_generated_ids = False

    @classmethod
    def _s_query_scope(cls, query):
        if hasattr(query,"filter"):
            return query.filter(predicate(cls))
        # SAFRS also calls the hook with already-loaded relationship lists.
        # Apply the same row contract before relationship counts/pagination.
        if isinstance(query,(list,tuple,set)):
            return [row for row in query if isinstance(row,cls) and row._s_check_instance_access("read")]
        raise ValidationError("Unsupported scoped collection",403)

    @classmethod
    def _s_post(cls, *args, **kwargs):
        if cls.__name__ in {"Item","Period","UserProfile"}:
            raise ValidationError("Use a documented action for this read-only resource",405)
        return super()._s_post(*args,**kwargs)

    def _s_check_instance_access(self, action="read"):
        from db import Session
        from models import Period, Client, Item
        p=actor();name=type(self).__name__
        if p.role == "admin" and p.client is None: return True
        if name == "Role": return True
        if name == "UserProfile":
            if p.role == "admin" or self.id == p.id: return True
            owners=Session.info.get("demo_visible_owners")
            if owners is None:
                owners={v for (v,) in Session.query(Client.owner_id).filter(Client.id.in_(clients()))}
                Session.info["demo_visible_owners"]=owners
            return self.id in owners
        if name == "AccountantAssignment":
            return p.role == "admin" and (not p.client or self.client_id == p.client)
        if name == "Client": return self.id in clients()
        if hasattr(self,"client_id"): return self.client_id in clients()
        periods=Session.info.get("demo_visible_periods")
        if periods is None:
            periods={v for (v,) in Session.query(Period.id).filter(Period.client_id.in_(clients()))}
            Session.info["demo_visible_periods"]=periods
        if hasattr(self,"period_id"): return self.period_id in periods
        if name in {"Detail","MatchSuggestion"}:
            id=self.id if name == "Detail" else self.transaction_id
            return Session.query(Item.id).filter(Item.id==id,Item.period_id.in_(periods)).first() is not None
        return False


def write_guard(session, flush_context, instances):
    from models import (Account, UserProfile, Client, AccountantAssignment, Task,
                        Period, Item, Comment, AuditEvent, ReviewState)
    p = principal.get()
    if p is None: return # seed/bootstrap has no HTTP request context
    touched = set(session.new) | set(session.dirty) | set(session.deleted)
    for obj in touched:
        if isinstance(obj, (Account, UserProfile, Client, AccountantAssignment)):
            admin()
        if isinstance(obj, UserProfile):
            if inspect(obj).attrs.role.history.has_changes() and obj.role is not None: obj.role_id = obj.role.id
            if obj.role_id not in {"admin", "accountant", "user"}:
                raise ValidationError("Invalid role", 422)
            if inspect(obj).attrs.role_id.history.has_changes() and obj not in session.new:
                if "admin" in inspect(obj).attrs.role_id.history.deleted and obj.role_id != "admin":
                    session.execute(text("UPDATE _demo_meta SET version=version WHERE id=1"))
                    others = session.query(UserProfile).filter(UserProfile.role_id == "admin", UserProfile.id != obj.id).count()
                    if not others: raise ValidationError("Keep at least one administrator",422)
                account = session.query(Account).filter_by(user_id=obj.id).first()
                if account: account.version += 1
        if isinstance(obj, Client):
            if not isinstance(obj.name,str) or not 1<=len(obj.name.strip())<=200: raise ValidationError("Client name required",422)
            if inspect(obj).attrs.owner.history.has_changes() and obj.owner is not None: obj.owner_id = obj.owner.id
            owner = session.query(UserProfile).filter_by(id=obj.owner_id).first()
            if not owner or owner.role_id != "user":
                raise ValidationError("Client owner must be a regular user", 422)
        if isinstance(obj, AccountantAssignment):
            if inspect(obj).attrs.accountant.history.has_changes() and obj.accountant is not None: obj.accountant_id = obj.accountant.id
            if inspect(obj).attrs.client.history.has_changes() and obj.client is not None: obj.client_id = obj.client.id
            if p.client is not None and obj.client_id != p.client: raise ValidationError("Switch to the target client first",403)
            target = session.query(UserProfile).filter_by(id=obj.accountant_id).first()
            if not target or target.role_id != "accountant":
                raise ValidationError("Assignment requires an accountant", 422)
        if isinstance(obj, Task) and obj in session.new and obj.client_id is None and obj.client is not None:
            obj.client_id = obj.client.id
        if hasattr(obj, "client_id") and not isinstance(obj, AccountantAssignment):
            client_id = obj.client_id
            if (p.client is not None and client_id != p.client) or (p.role != "admin" and client_id not in clients()):
                raise ValidationError("Client access denied", 403)
            if obj not in session.new and inspect(obj).attrs.client_id.history.has_changes():
                raise ValidationError("Client ownership is immutable", 403)
        if isinstance(obj, Task):
            if obj in session.new:
                if obj.status is None: obj.status="open"
                if obj.version is None: obj.version=0
                if obj.version != 0: raise ValidationError("New task version must be zero",422)
            if obj.client is not None and obj.client.id != obj.client_id:
                raise ValidationError("Client ownership is immutable", 403)
            if not isinstance(obj.title, str) or not 1 <= len(obj.title.strip()) <= 200:
                raise ValidationError("Task title required (1 to 200 characters)", 422)
            if obj.status not in {"open", "in_progress", "done"}:
                raise ValidationError("Invalid task status", 422)
            parent = obj.parent if inspect(obj).attrs.parent.history.has_changes() else (session.query(Task).filter_by(id=obj.parent_id).first() if obj.parent_id else None)
            if obj.parent_id and parent is None and not inspect(obj).attrs.parent.history.has_changes():
                raise ValidationError("Parent unavailable", 404)
            if parent and (parent.client_id != obj.client_id or parent is obj):
                raise ValidationError("Parent must be another task of the same client", 403)
            seen={obj.id}
            cursor=parent
            while cursor is not None:
                if cursor.id in seen: raise ValidationError("Task hierarchy must be acyclic",422)
                seen.add(cursor.id)
                cursor=cursor.parent if inspect(cursor).attrs.parent.history.has_changes() else (session.query(Task).filter_by(id=cursor.parent_id).first() if cursor.parent_id else None)
            if obj in session.dirty and inspect(obj).attrs.version.history.has_changes():
                # Normal PATCH cannot forge the optimistic RPC version.
                if not session.info.get("demo_rpc_version"):
                    raise ValidationError("Use complete to update task version", 422)
        if isinstance(obj, Item):
            # Ledger columns can only change through validated domain actions.
            allowed = session.info.get("demo_item_fields", set())
            changed = {a.key for a in inspect(obj).attrs if a.history.has_changes()}
            if changed - allowed:
                raise ValidationError("Use a documented accounting action", 403)
