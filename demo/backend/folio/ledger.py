"""Read-only projections of complete playbook runs. Review marks are independent."""

from safrs.errors import ValidationError
from safrs import jsonapi_rpc
from folio_adapter import Resource, PeriodFeatures, MULTI_CLIENT, authorize_documents
from sqlalchemy import JSON, Column, ForeignKey, Table, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, foreign
from sqlalchemy.orm import Query, defaultload, lazyload
from safrs.jsonapi_context import maybe_jsonapi_context


class Base(DeclarativeBase):
    pass


class LedgerCollection(Resource):
    """Keep SQL scoping and per-row checks on the normal SAFRS read path."""

    __abstract__ = True

    @classmethod
    def _s_get(cls, **kwargs):
        rows = super()._s_get(**kwargs)
        ctx = maybe_jsonapi_context()
        if not isinstance(rows, Query) or ctx is None:
            return rows
        # Object authorization materializes these queries. Seed a deterministic
        # tie order before the adapters' stable, single-field date sort.
        if ctx.query_params.get("sort") == "-dated" and hasattr(cls, "dated"):
            rows = rows.order_by(cls.dated.desc(), cls.id)
        # A collection scan for authorization should not recursively fetch
        # every candidate's payments, movements, suppliers and costs. Preserve
        # the normal loader strategy for nested and wildcard includes.
        includes = ctx.get_include_csv()
        if not includes:
            return rows.options(lazyload("*"))
        if includes == "suppliers" and hasattr(cls, "suppliers"):
            # Leave the include strategy to SAFRS. Suppress only the
            # supplier's own eager graph and unrequested sibling relations.
            return rows.options(lazyload("*"), defaultload(cls.suppliers).lazyload("*"))
        return rows


def ledger_attributes(table):
    # These read-only projections expose the same fixed set of scalar
    # columns. Only cache descriptors. SAFRS still applies instance permissions,
    # readable-field masks and sparse fieldsets when encoding each record.
    names = (
        "period_id", "code", "category", "trade", "kind", "title", "number",
        "dated", "cents", "currency", "state", "mark", "note", "version",
        "related", "media", "filename", "payable", "paid_eur", "bank_status",
    )
    return {name: table.c[name] for name in names}


links = Table(
    "links",
    Base.metadata,
    Column("finding", ForeignKey("Item.id"), primary_key=True),
    Column("document", ForeignKey("Item.id"), primary_key=True),
)


supplier_items = Table(
    "supplier_items",
    Base.metadata,
    Column("supplier_id", ForeignKey("Supplier.id"), primary_key=True),
    Column("item_id", ForeignKey("Item.id"), primary_key=True, index=True),
)


def transaction_links(name):
    return Table(
        name,
        Base.metadata,
        Column("transaction_id", ForeignKey("Item.id"), primary_key=True),
        Column("target_id", ForeignKey("Item.id"), primary_key=True, index=True),
    )


matched_documents = transaction_links("matched_documents")
candidate_documents = transaction_links("candidate_documents")
movement_links = transaction_links("movement_links")


def payments_for(table, source_id=lambda: Item.id):
    return relationship(
        "Transaction",
        secondary=table,
        primaryjoin=lambda: source_id() == foreign(table.c.target_id),
        secondaryjoin=lambda: Transaction.id == foreign(table.c.transaction_id),
        viewonly=True,
        lazy="selectin",
    )


class Period(PeriodFeatures, Resource, Base):
    __tablename__ = "Period"
    http_methods = ["GET", "POST"] if MULTI_CLIENT else ["GET"]
    id: Mapped[int] = mapped_column(primary_key=True)
    if MULTI_CLIENT:
        client_id: Mapped[str] = mapped_column(ForeignKey("Client.id"), index=True)
        client: Mapped["Client"] = relationship(viewonly=True)
    label: Mapped[str]
    cutoff: Mapped[str]
    metrics: Mapped[str]
    company: Mapped[str]
    private: Mapped[bool]
    run: Mapped[str]
    suppliers: Mapped[list["Supplier"]] = relationship(viewonly=True)
    transactions: Mapped[list["Transaction"]] = relationship(viewonly=True)
    documents: Mapped[list["Document"]] = relationship(viewonly=True)
    findings: Mapped[list["Finding"]] = relationship(viewonly=True)
    income: Mapped[list["Income"]] = relationship(viewonly=True)
    costs: Mapped[list["Costs"]] = relationship(viewonly=True)
    items: Mapped[list["Item"]] = relationship(back_populates="period", viewonly=True)

    @jsonapi_rpc(http_methods=["GET"])
    def document_summary(self):
        """Return full list progress and filters before the next page is loaded."""
        from .summary import document_summary

        return document_summary(self, authorize_documents)

    @jsonapi_rpc(http_methods=["GET"])
    def profile_notes(self):
        """Read current workspace notes with this run's evaluation."""
        from actions import profile_notes

        return profile_notes(self)

    @jsonapi_rpc(http_methods=["POST"])
    def export_ubl(self, ids: list, statements: bool = False):
        """Package selected payments and their verified source files."""
        from ubl import export

        return export(self, ids, statements)

    @jsonapi_rpc(http_methods=["POST"])
    def store_note(self, note: dict):
        """Save or archive a versioned workspace note."""
        from actions import store_note

        return store_note(self, note)


class Comment(Resource, Base):
    """Private discussion of a stable document or transaction across snapshots."""

    __tablename__ = "Comment"
    http_methods = ["GET"]
    id: Mapped[str] = mapped_column(primary_key=True)
    if MULTI_CLIENT:
        client_id: Mapped[str] = mapped_column(ForeignKey("Client.id"), index=True)
    code: Mapped[str] = mapped_column(index=True)
    created: Mapped[str]
    body: Mapped[str]


class Item(LedgerCollection, Base):
    __tablename__ = "Item"
    http_methods = ["GET", "POST"] if MULTI_CLIENT else ["GET"]
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("Period.id"), index=True)
    period: Mapped[Period] = relationship(back_populates="items", viewonly=True)
    code: Mapped[str]
    category: Mapped[str]
    trade: Mapped[str]
    kind: Mapped[str]
    title: Mapped[str]
    number: Mapped[str]
    dated: Mapped[str]
    cents: Mapped[int | None]
    currency: Mapped[str]
    state: Mapped[str]
    comments: Mapped[list[Comment]] = relationship(
        primaryjoin="Item.code == foreign(Comment.code)", viewonly=True
    )
    mark: Mapped[str]
    note: Mapped[str]
    version: Mapped[int]
    related: Mapped[int]
    media: Mapped[str]
    filename: Mapped[str]
    payable: Mapped[int | None]
    paid_eur: Mapped[int | None]
    bank_status: Mapped[str | None]
    suppliers: Mapped[list["Supplier"]] = relationship(
        secondary=supplier_items, viewonly=True, lazy="selectin"
    )
    transactions: Mapped[list["Transaction"]] = payments_for(matched_documents)
    candidate_transactions: Mapped[list["Transaction"]] = payments_for(
        candidate_documents
    )
    documents: Mapped[list["Item"]] = relationship(
        secondary=links,
        primaryjoin=id == links.c.finding,
        secondaryjoin=id == links.c.document,
        viewonly=True,
    )
    findings: Mapped[list["Item"]] = relationship(
        secondary=links,
        primaryjoin=id == links.c.document,
        secondaryjoin=id == links.c.finding,
        viewonly=True,
    )

    @jsonapi_rpc(http_methods=["GET"])
    def correction(self):
        """Read the current correction alongside the applied version."""
        from actions import show_correction

        return show_correction(self.id)

    @jsonapi_rpc(http_methods=["POST"])
    def correct(self, edit: dict):
        """Save a versioned review correction."""
        from actions import correct

        return correct(self.id, edit)

    @jsonapi_rpc(http_methods=["GET"])
    def preview(self, page=None, thumbnail=False):
        """Render a verified page from the local source."""
        from actions import preview

        return preview(self.id, page, thumbnail)

    @jsonapi_rpc(http_methods=["POST"])
    def accept_match(self, movement: str):
        """Accept evidence for an open bank or Visa movement."""
        from accepted import accept

        return accept(self, movement)

    @jsonapi_rpc(http_methods=["POST"])
    def add_comment(self, body: str):
        """Append local context without changing the books or review status."""
        from snapshot import add_comment

        if (
            self.category != "document"
            or not isinstance(body, str)
            or not 1 <= len(body.strip()) <= 4000
            or "\0" in body
        ):
            raise ValidationError("Invalid comment", 422)
        return add_comment(self, body.strip())

    @jsonapi_rpc(http_methods=["POST"])
    def annotate(self, mark: str, note: str, version: int):
        """Save local review state without altering the playbook's decisions."""
        from snapshot import save

        if (
            mark not in ("pending", "reviewed", "flagged")
            or not isinstance(note, str)
            or len(note) > 4000
        ):
            raise ValidationError("Invalid review", 422)
        self.version = save(self.id, mark, note, version)
        self.mark, self.note = mark, note
        return {"version": self.version}


class Detail(Resource, Base):
    __tablename__ = "Detail"
    http_methods = ["GET"]
    id: Mapped[int] = mapped_column(ForeignKey("Item.id"), primary_key=True)
    item: Mapped[Item] = relationship(viewonly=True)
    body: Mapped[str]
    fields: Mapped[str]
    filename: Mapped[str]
    preview: Mapped[bool]
    page: Mapped[int]


# Live projections share the original Item primary key and review status.
def related_to(target, table, source_id, target_id):
    """Connect filtered Item projections through the published evidence keys."""
    return relationship(
        target,
        secondary=table,
        primaryjoin=lambda: source_id() == foreign(table.c[0]),
        secondaryjoin=lambda: target_id() == foreign(table.c[1]),
        viewonly=True,
    )


# A finding can reference the movement directly or cite a matched invoice.
# Keep suggested payments separate even when a group cites several documents.
def finding_payments(table):
    return select(links.c.finding, table.c.transaction_id).join_from(
        links, table, links.c.document == table.c.target_id
    )


finding_transactions = (
    finding_payments(matched_documents)
    .union(
        select(links.c.finding, links.c.document)
        .join_from(links, Item, links.c.document == Item.id)
        .where(Item.kind.in_(["bank", "visa"]))
    )
    .subquery("finding_transactions")
)
finding_candidates = (
    finding_payments(candidate_documents)
    .except_(select(finding_transactions))
    .subquery("finding_candidates")
)
finding_suppliers = (
    select(links.c.finding, supplier_items.c.supplier_id)
    .join_from(links, supplier_items, links.c.document == supplier_items.c.item_id)
    .distinct()
    .subquery("finding_suppliers")
)


def inverse_findings(table, source_id):
    return relationship(
        "Finding",
        secondary=table,
        primaryjoin=lambda: source_id() == foreign(table.c[1]),
        secondaryjoin=lambda: Finding.id == foreign(table.c.finding),
        viewonly=True,
    )


class Document(LedgerCollection, Base):
    """Source records, including the statement rows used as review evidence."""

    __table__ = (
        select(Item.__table__).where(Item.category == "document").subquery("Document")
    )
    __tablename__ = "Document"
    _cached_jsonapi_attrs = ledger_attributes(__table__)
    http_methods = ["GET"]
    period: Mapped[Period] = relationship(viewonly=True)
    item: Mapped[Item] = relationship(
        primaryjoin="foreign(Document.id)==Item.id", viewonly=True
    )
    findings: Mapped[list["Finding"]] = inverse_findings(links, lambda: Document.id)
    suppliers: Mapped[list["Supplier"]] = relationship(
        secondary=supplier_items,
        primaryjoin="Document.id == foreign(supplier_items.c.item_id)",
        secondaryjoin="Supplier.id == foreign(supplier_items.c.supplier_id)",
        viewonly=True,
    )
    transactions: Mapped[list["Transaction"]] = payments_for(
        matched_documents, lambda: Document.id
    )
    candidate_transactions: Mapped[list["Transaction"]] = payments_for(
        candidate_documents, lambda: Document.id
    )


class Finding(LedgerCollection, Base):
    """One published review task, including any grouped checks."""

    __table__ = (
        select(Item.__table__).where(Item.category == "finding").subquery("Finding")
    )
    __tablename__ = "Finding"
    _cached_jsonapi_attrs = ledger_attributes(__table__)
    http_methods = ["GET"]
    period: Mapped[Period] = relationship(viewonly=True)
    item: Mapped[Item] = relationship(
        primaryjoin="foreign(Finding.id)==Item.id", viewonly=True
    )
    documents: Mapped[list[Document]] = related_to(
        Document, links, lambda: Finding.id, lambda: Document.id
    )
    suppliers: Mapped[list["Supplier"]] = related_to(
        "Supplier", finding_suppliers, lambda: Finding.id, lambda: Supplier.id
    )
    transactions: Mapped[list["Transaction"]] = related_to(
        "Transaction", finding_transactions, lambda: Finding.id, lambda: Transaction.id
    )
    candidate_transactions: Mapped[list["Transaction"]] = related_to(
        "Transaction", finding_candidates, lambda: Finding.id, lambda: Transaction.id
    )


class Income(LedgerCollection, Base):
    __table__ = select(Item.__table__).where(Item.trade == "income").subquery("Income")
    __tablename__ = "Income"
    _cached_jsonapi_attrs = ledger_attributes(__table__)
    http_methods = ["GET"]
    period: Mapped[Period] = relationship(viewonly=True)
    document: Mapped[Document] = relationship(
        primaryjoin="foreign(Income.id)==Document.id", viewonly=True
    )


class Costs(LedgerCollection, Base):
    __table__ = select(Item.__table__).where(Item.trade == "costs").subquery("Costs")
    __tablename__ = "Costs"
    _cached_jsonapi_attrs = ledger_attributes(__table__)
    http_methods = ["GET"]
    period: Mapped[Period] = relationship(viewonly=True)
    document: Mapped[Document] = relationship(
        primaryjoin="foreign(Costs.id)==Document.id", viewonly=True
    )

    suppliers: Mapped[list["Supplier"]] = relationship(
        secondary=supplier_items,
        primaryjoin="Costs.id == foreign(supplier_items.c.item_id)",
        secondaryjoin="Supplier.id == foreign(supplier_items.c.supplier_id)",
        viewonly=True,
    )


def transaction_targets(table, target=Document):
    return relationship(
        target,
        secondary=table,
        primaryjoin=lambda: Transaction.id == foreign(table.c.transaction_id),
        secondaryjoin=lambda: target.id == foreign(table.c.target_id),
        viewonly=True,
        lazy="selectin",
    )


class Transaction(LedgerCollection, Base):
    """Bank and Visa movements retain the source Item identity and review state."""

    __table__ = (
        select(Item.__table__)
        .where(Item.category == "document", Item.kind.in_(["bank", "visa"]))
        .subquery("Transaction")
    )
    __tablename__ = "Transaction"
    _cached_jsonapi_attrs = ledger_attributes(__table__)
    http_methods = ["GET"]
    period: Mapped[Period] = relationship(viewonly=True)
    item: Mapped[Item] = relationship(
        primaryjoin="foreign(Transaction.id)==Item.id", viewonly=True
    )
    suppliers: Mapped[list["Supplier"]] = relationship(
        secondary=supplier_items,
        primaryjoin="Transaction.id == foreign(supplier_items.c.item_id)",
        secondaryjoin="Supplier.id == foreign(supplier_items.c.supplier_id)",
        viewonly=True,
        lazy="selectin",
    )
    suggestions: Mapped[list["MatchSuggestion"]] = relationship(
        primaryjoin="Transaction.id == foreign(MatchSuggestion.transaction_id)",
        order_by="MatchSuggestion.rank",
        viewonly=True,
    )
    documents: Mapped[list[Document]] = transaction_targets(matched_documents)
    candidates: Mapped[list[Document]] = transaction_targets(candidate_documents)
    linked_movements: Mapped[list[Item]] = transaction_targets(movement_links, Item)
    findings: Mapped[list[Finding]] = inverse_findings(
        finding_transactions, lambda: Transaction.id
    )
    candidate_findings: Mapped[list[Finding]] = inverse_findings(
        finding_candidates, lambda: Transaction.id
    )


class Supplier(LedgerCollection, Base):
    """One canonical supplier per published period."""

    __tablename__ = "Supplier"

    @classmethod
    def _s_sample_dict(cls):
        return {"name": "Example supplier", "aliases": [], "rules": []}

    http_methods = ["GET"]
    id: Mapped[str] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("Period.id"), index=True)
    period: Mapped[Period] = relationship(viewonly=True)
    name: Mapped[str]
    aliases: Mapped[list[str]] = mapped_column(JSON)
    rules: Mapped[list[str]] = mapped_column(JSON)
    document_count: Mapped[int]
    findings: Mapped[list[Finding]] = inverse_findings(
        finding_suppliers, lambda: Supplier.id
    )
    documents: Mapped[list[Document]] = relationship(
        secondary=supplier_items,
        primaryjoin=id == foreign(supplier_items.c.supplier_id),
        secondaryjoin=(Document.id == foreign(supplier_items.c.item_id))
        & Document.kind.not_in(["bank", "visa"]),
        order_by=(Document.dated.desc(), Document.code),
        viewonly=True,
        lazy="selectin",
    )
    transactions: Mapped[list[Transaction]] = relationship(
        secondary=supplier_items,
        primaryjoin=id == supplier_items.c.supplier_id,
        secondaryjoin="Transaction.id == foreign(supplier_items.c.item_id)",
        order_by=(Transaction.dated.desc(), Transaction.code),
        viewonly=True,
        lazy="selectin",
    )
    costs: Mapped[list[Costs]] = relationship(
        secondary=supplier_items,
        primaryjoin=id == supplier_items.c.supplier_id,
        secondaryjoin="Costs.id == foreign(supplier_items.c.item_id)",
        viewonly=True,
        lazy="selectin",
    )


class MatchSuggestion(Resource, Base):
    """Review-only ranking for an unsupported payment in one snapshot."""

    __tablename__ = "MatchSuggestion"
    http_methods = ["GET"]
    id: Mapped[str] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("Item.id"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("Item.id"))
    rank: Mapped[int]
    basis: Mapped[str]
    transaction: Mapped[Transaction] = relationship(
        primaryjoin="foreign(MatchSuggestion.transaction_id)==Transaction.id",
        viewonly=True,
    )
    document: Mapped[Document] = relationship(
        primaryjoin="foreign(MatchSuggestion.document_id)==Document.id", viewonly=True
    )


EXPOSED = {
    Comment: "body",
    MatchSuggestion: "basis",
    Document: "title",
    Finding: "title",
    Transaction: "title",
    Supplier: "name",
    Income: "title",
    Costs: "title",
    Period: "label",
    Item: "title",
    Detail: "filename",
}
