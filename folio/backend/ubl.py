"""Use only verified originals in this launcher-selected workspace."""
from folio.ubl import build_export


def export(period, ids, statements=False):
    import snapshot
    from models import Item

    def evidence(row):
        path, digest, _ = snapshot.assets[row.id]
        return path, digest, lambda: snapshot.original(row.id)

    return build_export(
        period, ids, statements,
        scope=Item.period_id == period.id, evidence=evidence, prefix="",
    )
