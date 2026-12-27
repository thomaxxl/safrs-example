"""Reconstruct payment evidence from a single published review."""

from collections import defaultdict


def references(db, rid, reviewed, records):
    result = defaultdict(list)
    kinds = {row["id"]: d["kind"] for row, d in records}
    if db.execute("pragma table_info(allocations)").fetchone():
        for bank, event, amount, basis in db.execute(
            "select bank,event,amount,rationale from allocations where run=? order by bank,event",
            (rid,),
        ):
            result[bank].append(
                dict(code=event, kind=kinds.get(event), basis=basis, allocated=amount)
            )
    for code, info in reviewed.items():
        wht = info.get("withholding", {})
        if wht.get("bank_id"):
            result[wht["bank_id"]].append(
                dict(code=code, kind="withholding", basis=wht["reconciliation"])
            )
        vat = info.get("vat_return", {})
        if vat.get("bank_id"):
            result[vat["bank_id"]].append(
                dict(code=code, kind="vat_return", basis="VAT settlement")
            )
        review = info.get("bank_review", {})
        if review.get("status") in ("Document matched", "Usage linked", "Ride linked"):
            for m in review["matches"]:
                result[m["id"]].append(
                    dict(
                        code=code,
                        kind=kinds.get(code),
                        basis=m["basis"] + " · Evidence only, no accounting allocation",
                        support=True,
                    )
                )
        if review.get("status") in ("Possible match", "Multiple candidates"):
            for m in review["matches"]:
                result[m["id"]].append(
                    dict(
                        code=code, kind=kinds.get(code), basis=m["basis"], possible=True
                    )
                )
    return result


def payment_status(d, links, fields, state):
    fields["payment_references"] = links
    # An annex explains usage. Only the invoice substantiates the debit.
    links = [
        x for x in links if x.get("kind") not in ("usage_annex", "payment_receipt")
    ]
    allocated = [x for x in links if "allocated" in x]
    if allocated:
        remainder = abs(d["amount"]) - sum(abs(x["allocated"]) for x in allocated)
        fields["unallocated_eur"] = remainder
        if remainder:
            return "Partly matched" if remainder > 0 else "Check allocation"
        if any(x["allocated"] < 0 for x in allocated):
            return "Refund linked"
        if all(x["kind"] in ("sales_invoice", "purchase_invoice") for x in allocated):
            return "Invoice matched"
        if all(x["kind"] == "receipt" for x in allocated):
            return "Receipt matched"
        return "Documents linked"
    if any(x["kind"] == "withholding" for x in links):
        return "Withholding tax settlement"
    if any(x["kind"] == "vat_return" for x in links):
        return "VAT settlement"
    if state in ("Visa settlement", "Statement needed"):
        return state
    if len(links) == 1 and links[0].get("support"):
        return (
            "Invoice matched"
            if links[0]["kind"] in ("purchase_invoice", "sales_invoice")
            else "Receipt matched"
        )
    if links:
        return "Check match"
    return state if state and state != "Allocated" else "Unverified"


def transaction_edges(docs, payments, related):
    """Resolve references within this run only. A candidate is never proof of payment."""
    matched, candidates, movements = set(), set(), set()
    for code, item in docs.items():
        if item["kind"] not in ("bank", "visa"):
            continue
        for ref in payments.get(code, ()):
            target = docs.get(ref["code"])
            if target and target["kind"] not in ("bank", "visa"):
                bucket = candidates if ref.get("possible") else matched
                bucket.add((item["id"], target["id"]))
        for other in related.get(code, ()):
            if other in docs and other != code:
                movements.add((item["id"], docs[other]["id"]))

    def rows(edges):
        return [dict(transaction_id=src, target_id=dst) for src, dst in sorted(edges)]

    return rows(matched), rows(candidates - matched), rows(movements)
