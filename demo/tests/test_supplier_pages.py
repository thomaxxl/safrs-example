"""Supplier directory and selected profile on the configured demo adapter."""
from urllib.parse import quote

from sqlalchemy import select

from test_access import client, engine, login
from models import Item, Period, Supplier, supplier_items


DIRECTORY = "name,aliases,rules,document_count"
FIELDS = ("period_id,category,trade,code,kind,dated,title,number,filename,media,cents,"
          "currency,bank_status,payable,paid_eur,state,mark,note,version,related")


def assert_page(client, path, params, expected, fields, resource):
    response = client.get(path, params=params)
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["count"] == body["meta"]["total"] == len(expected)
    assert not body.get("included")
    offset, limit = params["page[offset]"], params["page[limit]"]
    page = expected[offset:offset + limit]
    assert [r["id"] for r in body["data"]] == [str(r["id"]) for r in page]
    for record, row in zip(body["data"], page):
        assert record["type"] == resource
        assert record["attributes"] == {field: row[field] for field in fields.split(",")}


def test_supplier_directory_and_profile_pages(client):
    login(client)
    directory = select(Supplier.__table__).join(Period, Period.id == Supplier.period_id)
    with engine.connect() as db:
        suppliers = db.execute(directory.where(
            Period.client_id == "acme", Period.id == 1
        ).order_by(Supplier.id)).mappings().all()
        foreign = db.execute(directory.where(
            Period.client_id == "sandbox", Period.id == 1000001
        ).limit(1)).mappings().one()
    assert_page(client, "/api/Supplier", {
        "filter[period_id]": 1, "sort": "id", "fields[Supplier]": DIRECTORY,
        "page[offset]": 0, "page[limit]": 100,
    }, suppliers, DIRECTORY, "Supplier")

    supplier = max(suppliers, key=lambda row: row["document_count"])
    movement = Item.kind.in_(["bank", "visa"])
    for relation, resource, subset in (
        ("documents", "Document", ~movement), ("transactions", "Transaction", movement)
    ):
        query = select(Item.__table__).join(supplier_items, supplier_items.c.item_id == Item.id)
        with engine.connect() as db:
            expected = db.execute(query.where(
                supplier_items.c.supplier_id == supplier["id"], Item.period_id == 1,
                Item.category == "document", subset,
            ).order_by(Item.id)).mappings().all()
        assert len(expected) > 5  # Split the synthetic supplier across multiple pages.
        path = f"/api/Supplier/{quote(supplier['id'], safe='')}/{relation}"
        params = {"filter[period_id]": 1, "sort": "id", f"fields[{resource}]": FIELDS}
        full = {**params, "page[offset]": 0, "page[limit]": 100}
        assert_page(client, path, full, expected, FIELDS, resource)
        for offset in range(0, len(expected), 5):
            page = {**params, "page[offset]": offset, "page[limit]": 5}
            assert_page(client, path, page, expected, FIELDS, resource)
        other = {**full, "filter[period_id]": foreign["period_id"]}
        assert_page(client, path, other, [], FIELDS, resource)
        denied = f"/api/Supplier/{quote(foreign['id'], safe='')}/{relation}"
        assert client.get(denied, params=other).status_code in (403, 404)
