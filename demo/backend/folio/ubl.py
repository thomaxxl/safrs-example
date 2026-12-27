"""One UBL 2.1 remittance advice per selected movement, with local evidence."""

import base64
from datetime import date
from decimal import Decimal
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET

BASE = "urn:oasis:names:specification:ubl:schema:xsd:"
LIMIT = 64 * 1024**2


def element(parent, tag, value=None, **attributes):
    child = ET.SubElement(parent, tag, attributes)
    if value is not None:
        child.text = re.sub(
            r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(value)
        )
    return child


def remittance(tx, fields, company, documents, prefix):
    currency = tx.currency
    if not re.fullmatch("[A-Z]{3}", currency or "") or tx.cents is None:
        raise ValueError("Incomplete movement")
    day = date.fromisoformat(tx.dated)
    amount = format(Decimal(abs(tx.cents)) / 100, ".2f")
    root = ET.Element(
        "RemittanceAdvice",
        {
            "xmlns": BASE + "RemittanceAdvice-2",
            "xmlns:cbc": BASE + "CommonBasicComponents-2",
            "xmlns:cac": BASE + "CommonAggregateComponents-2",
        },
    )
    element(root, "cbc:UBLVersionID", "2.1")
    element(root, "cbc:ID", tx.code)
    element(root, "cbc:IssueDate", day.isoformat())
    element(
        root,
        "cbc:Note",
        f"{prefix}{tx.kind} · {tx.state} · {fields.get('description') or fields.get('communication') or ''}",
    )
    element(root, "cbc:DocumentCurrencyCode", currency)
    element(root, "cbc:TotalPaymentAmount", amount, currencyID=currency)
    if tx.number:
        element(root, "cbc:PaymentOrderReference", tx.number)
    for doc in documents:
        ref = element(root, "cac:AdditionalDocumentReference")
        element(ref, "cbc:ID", doc["code"])
        element(ref, "cbc:DocumentType", doc["kind"])
        ext = element(element(ref, "cac:Attachment"), "cac:ExternalReference")
        element(ext, "cbc:URI", doc["path"])
    counterparty = fields.get("payee")
    parties = (company, counterparty) if tx.cents < 0 else (counterparty, company)
    for tag, name in zip(
        ("cac:AccountingCustomerParty", "cac:AccountingSupplierParty"), parties
    ):
        node = element(root, tag)
        if name:
            element(
                element(element(node, "cac:Party"), "cac:PartyName"), "cbc:Name", name
            )
    line = element(root, "cac:RemittanceAdviceLine")
    element(line, "cbc:ID", "1")
    element(
        line,
        "cbc:DebitLineAmount" if tx.cents < 0 else "cbc:CreditLineAmount",
        amount,
        currencyID=currency,
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def build_export(period, ids, statements, *, scope, evidence, prefix):
    from db import Session
    from .ledger import Item, Detail, matched_documents, candidate_documents
    from safrs.errors import ValidationError
    from sqlalchemy import select

    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 1000
        or not all(type(i) is int and 0 <= i < 2**53 for i in ids)
        or type(statements) is not bool
    ):
        raise ValidationError("Select up to 1000 transactions.", 422)
    rows = Session.execute(
        select(Item.__table__, Detail.fields)
        .join(Detail, Detail.id == Item.id)
        .where(Item.period_id == period.id, Item.category == "document", scope)
    ).all()
    records = {r.id: r for r in rows}
    by_code = {r.code: r.id for r in rows}
    if any(i not in records or records[i].kind not in ("bank", "visa") for i in ids):
        raise ValidationError("Invalid selection for this period.", 422)
    links = {i: {"matched": [], "possible": []} for i in ids}
    for table, status in (
        (matched_documents, "matched"),
        (candidate_documents, "possible"),
    ):
        for i, j in Session.execute(
            select(table).where(table.c.transaction_id.in_(ids))
        ):
            links[i][status].append(j)
    output = io.BytesIO()
    files = {}
    size = 0
    manifest = []
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:

        def attach(i):
            nonlocal size
            row = records[i]
            path, digest, read = evidence(row)
            if digest not in files:
                data = read()
                size += len(data)
                if size > LIMIT:
                    raise ValidationError(
                        "Export too large. Select fewer transactions.", 422
                    )
                files[digest] = "documents/" + digest + path.suffix.lower()
                archive.writestr(files[digest], data)
            return dict(
                code=row.code,
                kind=row.kind,
                path=files[digest],
                sha256=digest,
                filename=path.name,
            )

        try:
            for i, groups in links.items():
                tx = records[i]
                fields = json.loads(tx.fields)
                confirmed = set(groups["matched"])
                for j in list(confirmed):
                    for code in json.loads(records[j].fields).get("component_ids", []):
                        confirmed.add(by_code[code])
                docs = [attach(j) for j in sorted(confirmed)]
                possible = [
                    attach(j) for j in sorted(set(groups["possible"]) - confirmed)
                ]
                filename = f"remittance-{i}.xml"
                archive.writestr(filename, remittance(tx, fields, period.company, docs, prefix))
                manifest.append(
                    dict(
                        ubl=filename,
                        code=tx.code,
                        date=tx.dated,
                        reference=tx.number,
                        signed_minor_units=tx.cents,
                        currency=tx.currency,
                        status=tx.state,
                        matched=docs,
                        possible_unconfirmed=possible,
                        statement=attach(i) if statements else None,
                    )
                )
        except (
            KeyError,
            ValueError,
            OSError,
            StopIteration,
            zipfile.BadZipFile,
            RuntimeError,
        ) as exc:
            raise ValidationError(
                "Missing or changed evidence, date or amount. Refresh the review.", 422
            ) from exc
        archive.writestr(
            "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
        )
    return dict(content=base64.b64encode(output.getvalue()).decode("ascii"))
