from contextvars import ContextVar
from types import SimpleNamespace
import os, sqlite3
from pathlib import Path
import safrs
from sqlalchemy import create_engine, event, URL
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.pool import QueuePool
from models import Base

from folio_paths import external_workspace

workspace = external_workspace(Path(os.environ["REVIEW_WORKSPACE"]).absolute())
app_file = None
url = "sqlite:///file:review?mode=memory&cache=shared&uri=true"
if workspace.name == ".private":
    external_workspace(workspace.parents[1])
    app_file = external_workspace(workspace.parents[1] / "state/folio.sqlite")
    if (
        workspace.resolve() != workspace
        or app_file.resolve() != app_file
        or workspace.parent.name != "output"
    ):
        raise RuntimeError("Unsafe Folio workspace")
    app_file.parent.mkdir(mode=0o700, exist_ok=True)
    if app_file.exists():
        with sqlite3.connect(app_file.as_uri() + "?mode=ro", uri=True) as db:
            if db.execute("pragma application_id").fetchone()[0] != 0x464F4C49:
                raise RuntimeError("Existing file is not a Folio database")
    else:
        app_file.touch(mode=0o600, exist_ok=False)
        with sqlite3.connect(app_file) as db:
            db.execute("pragma application_id=0x464F4C49")
    url = URL.create("sqlite", database=str(app_file))

engine = create_engine(
    url, poolclass=QueuePool, connect_args={"check_same_thread": False, "timeout": 30}
)


@event.listens_for(engine, "connect")
def configure(connection, _):
    connection.execute("PRAGMA temp_store=MEMORY")
    connection.execute("PRAGMA cache_size=-64000")


scope = ContextVar("request_scope", default=None)
Session = scoped_session(
    sessionmaker(engine, expire_on_commit=False), scopefunc=scope.get
)
safrs.DB = SimpleNamespace(session=Session, Model=Base)
