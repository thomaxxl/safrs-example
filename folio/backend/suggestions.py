"""Rank nearby evidence for manual inspection. Never create allocations or matches."""

import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher

IGNORE = {
    "the",
    "belgium",
    "belgie",
    "belgique",
    "bank",
    "visa",
    "bancontact",
    "card",
    "betaling",
    "payment",
    "company",
    "ltd",
    "inc",
    "nv",
    "bv",
    "sa",
    "srl",
    "gmbh",
    "bvba",
    "euro",
    "eur",
    "unknown",
    "supplier",
}


def tokens(text):
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", text)


def party(text):
    return {
        t for t in tokens(text) if len(t) >= 3 and not t.isdecimal() and t not in IGNORE
    }


def day(value):
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def won_readings(text):
    """Only currency-labelled amounts, never bare dates or card digits."""
    amounts = set()
    for hit in re.finditer(
        r"(?i)(?:₩|\bKRW)\s*(\d{1,3}(?:[., ]\d{3})+|\d+)(?![\d.,])"
        r"|(?<![\d.,])(\d{1,3}(?:[., ]\d{3})+|\d+)\s*(?:원|KRW\b)",
        text,
    ):
        digits = re.sub(r"\D", "", hit[1] or hit[2])
        if len(digits) <= 12:
            amounts.add(int(digits) * 100)
    return amounts


def candidates(docs, movements, matched, possible=(), texts=None):
    """Compare like currencies, use the actual foreign Visa amount when available."""
    prior = {(x["transaction_id"], x["target_id"]) for x in possible}
    documents = []
    for d in docs.values():
        kind = d["kind"]
        photo = (
            d.get("media") == "image"
            and kind == "other"
            and d.get("bank_status")
            in {
                "No match",
                "Possible match",
                "Multiple candidates",
                "Check currency",
                "Missing date",
                "No statement",
            }
        )
        if not photo and kind not in {
            "receipt",
            "purchase_invoice",
            "sales_invoice",
            "credit_note",
            "refund",
            "card_slip",
            "possible_income",
            "unknown",
            "unclassified",
        }:
            continue
        if d["id"] in matched or d["bank_status"] in {
            "Allocated",
            "Document matched",
            "Included in payment",
            "Duplicate copy",
            "Cash",
        }:
            continue
        if d["state"] in {
            "Duplicate copy",
            "Disputed total",
            "Possible duplicate",
            "Settled",
            "Partially paid",
        }:
            continue
        incoming = kind in {"sales_invoice", "refund", "possible_income"} or (
            kind == "credit_note" and d["trade"] == "costs"
        )
        if kind in {"unknown", "unclassified"} or (
            kind == "credit_note" and not d["trade"]
        ):
            incoming = None
        amount = d["payable"] if d["payable"] is not None else d["cents"]
        number = "".join(tokens(d["number"]))
        readings = won_readings((texts or {}).get(d["id"]) or "")
        documents.append(
            (d, incoming, day(d["dated"]), amount, number, party(d["title"]), readings)
        )

    for code, raw in movements.items():
        tx = docs.get(code)
        if (
            not tx
            or tx["state"] not in {"Missing support", "Check match"}
            or not tx["cents"]
        ):
            continue
        booking = day(tx["dated"])
        value = day(raw.get("value_date"))
        amounts = {tx["currency"]: abs(tx["cents"])}
        if raw.get("original_currency") and raw.get("original_amount"):
            amounts[raw["original_currency"]] = abs(raw["original_amount"])
        foreign = (
            raw.get("original_currency")
            if tx.get("kind") == "visa" and raw.get("original_amount")
            else None
        )
        text = " ".join(
            str(raw.get(k) or "")
            for k in ("payee", "communication", "description", "reference")
        )
        names = party(text)
        refs = "".join(tokens(text))
        ranked = []
        for d, incoming, issued, total, number, issuer, readings in documents:
            if incoming is not None and incoming != (tx["cents"] > 0):
                continue
            reference = (
                len(number) >= 5 and any(c.isdigit() for c in number) and number in refs
            )
            delta = (booking - issued).days if booking and issued else None
            suggested = (tx["id"], d["id"]) in prior
            if (
                not suggested
                and not reference
                and delta is not None
                and not (-14 if tx.get("kind") == "visa" else -7) <= delta <= 90
            ):
                continue
            score = 55 if suggested else 0
            reasons = ["Playbook candidate"] if suggested else []
            if reference:
                score += 65
                reasons.append("Document reference in statement")
            exact_name = issuer & names
            similar = not exact_name and any(
                len(a) >= 5
                and len(b) >= 5
                and abs(len(a) - len(b)) <= 2
                and SequenceMatcher(None, a, b).ratio() >= 0.8
                for a in issuer
                for b in names
            )
            if exact_name or similar:
                score += 30 if exact_name else 21
                reasons.append(
                    "Name includes "
                    + max(exact_name, key=lambda a: (len(a), a)).title()
                    if exact_name
                    else "Similar name"
                )
            payment = amounts.get(d["currency"]) if d["currency"] else None
            identity = bool(suggested or reference or exact_name or similar)
            original = foreign and d["currency"] == foreign
            ocr = (
                foreign == "KRW"
                and amounts["KRW"] in readings
                and not (original and total)
            )
            nearby = delta is not None and abs(delta) <= 14
            browse = (
                nearby
                and (not total or not d["currency"] or payment is not None)
                and (
                    d["kind"] in {"receipt", "card_slip", "other"}
                    or d.get("media") == "image"
                )
            )
            # A converted EUR amount can resemble a completely unrelated bill.
            # Keep the actual foreign price and nearby trip evidence ahead of it.
            if foreign and not identity and not original and not ocr and not browse:
                continue
            if ocr:
                score += 38
                reasons.append("Original Visa amount in text · verify total")
            if (
                payment
                and total
                and not ocr
                and not (foreign and not original and not identity)
            ):
                gap = abs(abs(total) - payment)
                relative = gap / max(abs(total), payment)
                if gap == 0:
                    score += 45
                    reasons.append(
                        "Same payable amount"
                        if d["payable"] is not None
                        else "Same amount"
                    )
                elif relative <= 0.15 or gap <= 50:
                    score += max(8, round(35 - 170 * relative))
                    reasons.append(f'{d["currency"]} {gap/100:.2f} difference')
            amount_signal = bool(reasons) and not identity
            if issued and issued == value and delta != 0:
                score += 20
                reasons.append("Same value date")
            elif delta is not None and abs(delta) <= 62:
                score += (
                    20
                    if not delta
                    else 16 if abs(delta) <= 3 else 10 if abs(delta) <= 14 else 4
                )
                reasons.append(
                    "Same date"
                    if not delta
                    else f'{abs(delta)} day{"s" if abs(delta)!=1 else ""} apart'
                )
            weak = not suggested and not reference and (len(reasons) < 2 or score < 30)
            if weak:
                # Single clues are useful for browsing, never for auto-linking.
                if not (
                    browse
                    or ocr
                    or exact_name
                    or similar
                    or (payment and total and abs(total) == payment)
                    or (payment and delta is not None and abs(delta) <= 3)
                ):
                    continue
                reasons.insert(0, "Weak match")
            if browse and not identity and not amount_signal:
                if not total:
                    reasons.append("Total unreadable")
                elif foreign and not original:
                    reasons.append("Original currency not verified")
                elif payment:
                    reasons.append("Different amount")
            if total and not payment:
                reasons.append("Currency not comparable")
            ranked.append(
                (
                    weak,
                    -score,
                    abs(delta) if delta is not None else 999,
                    d["code"],
                    d["id"],
                    " · ".join(reasons),
                )
            )
        for rank, (_, _, _, _, target, basis) in enumerate(sorted(ranked)[:5], 1):
            yield dict(
                id=f'{tx["id"]}-{target}',
                transaction_id=tx["id"],
                document_id=target,
                rank=rank,
                basis=basis,
            )
