"""Regression coverage for the full HTTP list, incremental reads and progress."""
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import event, select

from test_access import client, engine, login, rpc
from models import Document, Item, Period


def documents(period=1):
    with engine.connect() as db:
        return db.execute(select(Item.__table__).where(
            Item.category == "document", Item.period_id == period
        ).order_by(Item.id)).mappings().all()


def test_large_pages_do_not_expand_relationships(client):
    login(client)
    expected = documents()
    assert len(expected) > 500
    statements = []

    def capture(conn, cursor, statement, params, context, many):
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", capture)
    try:
        for offset in range(0, len(expected), 500):
            response = client.get("/api/Document", params={
                "page[offset]": offset, "page[limit]": 500, "filter[period_id]": 1, "sort": "id",
            })
            assert response.status_code == 200
            body = response.json()
            assert body["meta"]["count"] == body["meta"]["total"] == len(expected)
            window = expected[offset:offset + 500]
            assert [r["id"] for r in body["data"]] == [str(r["id"]) for r in window]
            for rec, row in zip(body["data"], window):
                assert rec["attributes"] == {k: v for k, v in row.items() if k != "id"}
            if offset + 500 < len(expected):
                params = parse_qs(urlsplit(body["links"]["next"]).query)
                assert params["page[offset]"] == [str(offset + 500)]
                assert params["filter[period_id]"] == ["1"]
                assert params["sort"] == ["id"]
            else:
                assert not body["links"].get("next")
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert statements
    for sql in statements:
        assert "supplier_items" not in sql and "matched_documents" not in sql


def summary(rows):
    return dict(total=len(rows), reviewed=sum(row["mark"] == "reviewed" for row in rows),
                kinds=sorted({row["kind"] for row in rows}))


def test_summary_checks_object_access_before_counting(client, monkeypatch):
    login(client)
    rows = documents()
    denied = rows[520]["id"]
    check = Document._s_check_instance_access

    def restrict(self, action="read"):
        return self.id != denied and check(self, action)

    monkeypatch.setattr(Document, "_s_check_instance_access", restrict)
    # A denial outside the requested page must reject the entire document
    # before SAFRS discloses even a count. The RPC must enforce this too.
    page = client.get("/api/Document", params={
        "page[offset]": 0, "page[limit]": 10, "filter[period_id]": 1, "sort": "id",
    })
    for response in [page, rpc(client, "Period", 1, "document_summary", method="GET")]:
        assert response.status_code == 403
        assert "data" not in response.json()
        assert "meta" not in response.json()


def test_summary_scope_and_dates(client):
    assert rpc(client, "Period", 1, "document_summary", method="GET").status_code == 401
    login(client)
    assert rpc(client, "Period", 1000001, "document_summary", method="GET").status_code in (403, 404)
    with engine.connect() as db:
        periods = db.execute(select(Period.id, Period.label).where(Period.client_id == "acme")).all()
    for pid, label in periods:
        if len(label) != 7:
            continue
        rows = documents(pid)
        if "Q" in label:
            start = int(label[-1]) * 3 - 2
            months = {f"{label[:4]}-{m:02}" for m in range(start, start + 3)}
        else:
            months = {label}
        filtered = [r for r in rows if not r["dated"] or r["dated"][:7] in months]
        result = rpc(client, "Period", pid, "document_summary", method="GET").json()["meta"]["result"]
        assert result["documents"] == summary(filtered)
        assert result["queue"] == summary([r for r in rows if r["related"] > 0])


def test_transaction_supplier_include(client):
    login(client)
    response = client.get("/api/Transaction", params={
        "page[limit]": 500, "sort": "id", "filter[period_id]": 1,
        "include": "suppliers", "fields[Supplier]": "name",
        "fields[Transaction]": "period_id,code,suppliers",
    })
    assert response.status_code == 200
    body = response.json()
    ids = {s["id"] for r in body["data"] for s in r["relationships"]["suppliers"]["data"]}
    assert ids and ids == {s["id"] for s in body["included"]}
    assert all(s["type"] == "Supplier" and set(s["attributes"]) == {"name"}
               for s in body["included"])


@pytest.mark.parametrize("queue", [True, False])
def test_incremental_document_order_and_filter(client, queue):
    login(client)
    # Stable ID order within each day, including ties across page boundaries.
    rows = sorted(documents(), key=lambda r: r["dated"], reverse=True)
    filters = {"filter[period_id]": 1}
    if queue:
        rows = [r for r in rows if r["related"] > 0]
        filters = {"filter": json.dumps({"and": [
            {"name": "period_id", "op": "eq", "val": 1},
            {"name": "related", "op": "gt", "val": 0},
        ]})}
    offset = 0
    while offset < len(rows):
        limit = min(500, max(125, offset))
        result = client.get("/api/Document", params={
            **filters, "sort": "-dated", "fields[Document]": "period_id,dated,related",
            "page[offset]": offset, "page[limit]": limit,
        })
        assert result.status_code == 200
        body = result.json()
        assert body["meta"]["count"] == body["meta"]["total"] == len(rows)
        page = rows[offset:offset + limit]
        assert [r["id"] for r in body["data"]] == [str(r["id"]) for r in page]
        assert all(set(r["attributes"]) == {"period_id", "dated", "related"} for r in body["data"])
        offset += limit
