from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace
import os
import safrs
from sqlalchemy import create_engine, event
from sqlalchemy.orm import scoped_session, sessionmaker, Session as SqlSession, with_loader_criteria
from models import Base, EXPOSED
from policy import principal, predicate, write_guard

state = Path(os.environ.get("DEMO_STATE", "/state"))
state.mkdir(mode=0o700, parents=True, exist_ok=True)
os.chmod(state, 0o700)
engine = create_engine("sqlite:///" + str(state / "folio.sqlite"), connect_args={"check_same_thread": False, "timeout": 30})
@event.listens_for(engine, "connect")
def configure(c, _):
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=30000")

class DemoSession(SqlSession): pass
scope = ContextVar("demo_request_scope", default=None)
Session = scoped_session(sessionmaker(engine, class_=DemoSession, expire_on_commit=False), scopefunc=scope.get)
safrs.DB = SimpleNamespace(session=Session, Model=Base)

@event.listens_for(DemoSession, "do_orm_execute")
def scope_reads(execute):
    if execute.is_select and principal.get() is not None:
        statement = execute.statement
        for model in EXPOSED:
            statement = statement.options(with_loader_criteria(model, predicate(model), include_aliases=True))
        execute.statement = statement

event.listen(DemoSession, "before_flush", write_guard)
