"""Supplier directory for one published period. Never merge by fuzzy name."""

import json
from supplier_profiles import PROFILE
from digi import PROFILE as DIGI
from supplier_identity import clean


def directory(rows, start, end, profiles=None):
    settings_by_name = {
        PROFILE["name"].casefold(): PROFILE,
        "digi": DIGI,
        **(profiles or {}),
    }
    groups = {}
    owners = {}
    payments = []
    # An unclassified credit can be evidence for a bill without becoming a cost.
    credits = {}
    components = {}
    for item, raw in rows:
        if item.dated and not start <= item.dated <= end and item.kind != "usage_annex":
            continue
        if item.kind in ("bank", "visa"):
            payments.append((item, json.loads(raw)))
            continue
        if item.trade != "costs" and item.kind not in {
            "service_detail",
            "usage_annex",
            "payment_receipt",
        }:
            if item.kind == "credit_note" and not item.trade:
                credits[item.code] = item
            continue
        data = json.loads(raw)
        name = clean(data.get("merchant"))
        if not name:
            continue
        key = " ".join(name.casefold().split())
        settings = settings_by_name.get(key, {})
        profile = groups.setdefault(
            key,
            dict(
                name=name,
                aliases=settings.get("aliases", []),
                rules=settings.get("rules", []),
                documents=[],
                payments=[],
            ),
        )
        owners[item.code] = key
        for code in data.get("component_ids", []):
            components.setdefault(code, set()).add(key)
        profile["documents"].append(
            dict(
                id=str(item.id),
                payable=data.get("payable"),
                status=data.get("bank_review", {}).get("status") or item.state,
                third_party=data.get("third_party"),
                credit=data.get("credit_amount"),
            )
        )
    for code, credit in credits.items():
        keys = components.get(code, set())
        if len(keys) == 1:
            key = next(iter(keys))
            groups[key]["documents"].append(
                dict(
                    id=str(credit.id),
                    payable=None,
                    status=credit.state,
                    third_party=None,
                    credit=None,
                )
            )
    for item, data in payments:
        keys = {
            owners[x["code"]]
            for x in data.get("payment_references", [])
            if not x.get("possible") and x["code"] in owners
        }
        name = " ".join((data.get("payee") or "").casefold().split())
        if not keys and name in groups and (item.cents or 0) < 0:
            keys.add(name)
        for key in keys:
            groups[key]["payments"].append(str(item.id))
    return sorted(
        groups.values(), key=lambda g: (-len(g["documents"]), g["name"].casefold())
    )


def publish(writer, pid, period, metrics, items, details, profiles=None):
    """Publish links in the same transaction as the retained items."""
    import hashlib
    from types import SimpleNamespace
    from sqlalchemy import insert
    from models import Supplier, supplier_items

    rows = [
        (SimpleNamespace(**item), detail["fields"])
        for item, detail in zip(items, details, strict=True)
        if item["category"] == "document"
        and (
            item["trade"] == "costs"
            or item["kind"]
            in {
                "service_detail",
                "usage_annex",
                "payment_receipt",
                "credit_note",
                "bank",
                "visa",
            }
        )
    ]
    rows.sort(key=lambda pair: pair[0].code)
    rows.sort(key=lambda pair: pair[0].dated, reverse=True)
    settings = profiles
    profiles, edges = [], []
    for group in directory(rows, metrics["start"], metrics["end"], settings):
        key = " ".join(group["name"].casefold().split())
        sid = hashlib.sha256(f"{period}\0{key}".encode()).hexdigest()
        documents = group.pop("documents")
        payments = group.pop("payments")
        profiles.append(
            dict(id=sid, period_id=pid, document_count=len(documents), **group)
        )
        for item_id in [d["id"] for d in documents] + payments:
            edges.append(dict(supplier_id=sid, item_id=int(item_id)))
    if profiles:
        writer.execute(insert(Supplier.__table__), profiles)
        writer.execute(insert(supplier_items), edges)
