"""HTTP contracts for typed attributes and ordering by the JSON:API id."""
from enum import Enum
import os
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.pool import StaticPool

import safrs
from safrs import SAFRSBase, SafrsApi


BACKEND = os.getenv("SAFRS_BACKEND", "flask").strip().lower()
MEDIA = "application/vnd.api+json"
db = SQLAlchemy()


class Color(Enum):
    RED = "r"
    BLUE = "b"


class Level(Enum):
    LOW = 1
    HIGH = 3


class TypedRow(SAFRSBase, db.Model):
    __tablename__ = "typed_rows"
    row_no = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String)
    enabled = db.Column(db.Boolean)
    color = db.Column(db.Enum(Color))
    level = db.Column(db.Enum(Level))


@pytest.fixture
def rows(monkeypatch):
    # Keep the suite's session-wide app and compatibility handle intact.
    monkeypatch.setattr(safrs, "DB", safrs.DB)
    if BACKEND == "flask":
        app = Flask(__name__)
        app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
        db.init_app(app)
        with app.app_context():
            engine = db.engine
            api = SafrsApi(app, app_db=db, swaggerui_blueprint=False)
            api.expose_object(TypedRow)
        client = app.test_client()
    elif BACKEND == "fastapi":
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from safrs.fastapi import SafrsFastAPI

        app = FastAPI()
        engine = sa.create_engine("sqlite://", poolclass=StaticPool,
                                  connect_args={"check_same_thread": False})
        session = scoped_session(sessionmaker(bind=engine))
        api = SafrsFastAPI(app, app_db=SimpleNamespace(session=session, Model=db.Model))
        api.expose_object(TypedRow)
        client = TestClient(app)
    else:
        pytest.fail(f"Unknown SAFRS_BACKEND {BACKEND!r}")

    def request(method="GET", row_id=None, *, status=200, query="", **attributes):
        path = f"/{TypedRow._s_collection_name}/"
        data = {"type": TypedRow._s_type, "attributes": attributes}
        if row_id is not None:
            data["id"] = str(row_id)
            path += f"{row_id}/"
        kwargs = {"json": {"data": data}} if method != "GET" else {}
        response = getattr(client, method.lower())(
            path + query, headers={"Accept": MEDIA, "Content-Type": MEDIA}, **kwargs
        )
        document = response.get_json() if BACKEND == "flask" else response.json()
        assert response.status_code == status, document
        return document["errors"] if status >= 400 else document["data"]

    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(TypedRow.__table__.insert(), [
                dict(row_no=n, label=f"row-{n}", enabled=True, color=Color.RED, level=Level.HIGH)
                for n in (3, 1, 2)
            ])
        yield request
    finally:
        if BACKEND == "fastapi":
            client.close()
            session.remove()
        engine.dispose()


@pytest.mark.parametrize("value", ["false", "0", "off", False])
def test_false_values_survive_post_and_patch(rows, value):
    created = rows("POST", status=201, enabled=value)
    assert created["attributes"]["enabled"] is False
    assert rows(row_id=created["id"])["attributes"]["enabled"] is False
    assert rows("PATCH", 1, enabled=value)["attributes"]["enabled"] is False
    assert rows(row_id=1)["attributes"]["enabled"] is False
    assert rows("PATCH", 1, enabled=True)["attributes"]["enabled"] is True


def test_invalid_boolean_rolls_back_other_changes(rows):
    before = rows(row_id=1)["attributes"]
    assert rows("PATCH", 1, status=400, label="rejected", enabled="maybe")
    assert rows(row_id=1)["attributes"] == before


def test_enum_values_round_trip_as_json_scalars(rows):
    created = rows("POST", status=201, color="r", level=3)
    for record in (created, rows(row_id=created["id"])):
        assert record["attributes"]["color"] == "r"
        assert record["attributes"]["level"] == 3
    updated = rows("PATCH", 1, color="b", level=1)
    for record in (updated, rows(row_id=1)):
        assert record["attributes"]["color"] == "b"
        assert type(record["attributes"]["level"]) is int
        assert record["attributes"]["level"] == 1


def test_descending_id_sort_precedes_pagination_for_custom_primary_key(rows):
    assert [r["id"] for r in rows(query="?sort=id")] == ["1", "2", "3"]
    assert [r["id"] for r in rows(query="?sort=-id")] == ["3", "2", "1"]
    page = rows(query="?sort=-id&page[limit]=2")
    assert [r["id"] for r in page] == ["3", "2"]
