"""Authenticated Folio ledger plus client, task and account models."""
from safrs import jsonapi_attr, jsonapi_rpc
from sqlalchemy import ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from policy import ProtectedResource
from folio.ledger import (
    Base, Comment, Costs, Detail, Document, EXPOSED, Finding, Income, Item,
    MatchSuggestion, Period, Supplier, Transaction, candidate_documents,
    links, matched_documents, movement_links, supplier_items,
)


class Role(ProtectedResource, Base):
    __tablename__ = "Role"
    http_methods = ["GET"]
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]


class UserProfile(ProtectedResource, Base):
    """Public profile. Authentication secrets live in a separate private table."""
    __tablename__ = "UserProfile"
    http_methods = ["GET", "POST", "PATCH"]
    id: Mapped[str] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    role_id: Mapped[str] = mapped_column(ForeignKey("Role.id"))
    role: Mapped[Role] = relationship()

    @classmethod
    @jsonapi_rpc(http_methods=["POST"])
    def provision(cls, username: str, name: str, password: str, role: str = "user"):
        """Admin creates a demo account with an Argon2 password hash."""
        from auth import provision
        return provision(username, name, password, role)

    @jsonapi_rpc(http_methods=["POST"])
    def password(self, password: str):
        """Admin resets a password and revokes existing sessions."""
        from auth import reset_password
        return reset_password(self, password)


class Client(ProtectedResource, Base):
    __tablename__ = "Client"
    http_methods = ["GET", "POST", "PATCH", "DELETE"]
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    owner_id: Mapped[str] = mapped_column(ForeignKey("UserProfile.id"))
    owner: Mapped[UserProfile] = relationship()
    periods: Mapped[list[Period]] = relationship(viewonly=True)
    assignments: Mapped[list["AccountantAssignment"]] = relationship(back_populates="client")
    tasks: Mapped[list["Task"]] = relationship(back_populates="client", viewonly=True)


class AccountantAssignment(ProtectedResource, Base):
    __tablename__ = "AccountantAssignment"
    __table_args__ = (UniqueConstraint("accountant_id", "client_id"),)
    http_methods = ["GET", "POST", "PATCH", "DELETE"]
    id: Mapped[str] = mapped_column(primary_key=True)
    accountant_id: Mapped[str] = mapped_column(ForeignKey("UserProfile.id"), index=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("Client.id"), index=True)
    accountant: Mapped[UserProfile] = relationship()
    client: Mapped[Client] = relationship(back_populates="assignments")


class Task(ProtectedResource, Base):
    """Editable client work with self relationships and a computed JSON:API field."""
    __tablename__ = "Task"
    http_methods = ["GET", "POST", "PATCH", "DELETE"]
    id: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("Client.id"), index=True)
    client: Mapped[Client] = relationship(back_populates="tasks")
    title: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    version: Mapped[int] = mapped_column(default=0)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("Task.id"), nullable=True)
    parent: Mapped["Task | None"] = relationship(remote_side="Task.id", back_populates="children")
    children: Mapped[list["Task"]] = relationship(back_populates="parent")

    @jsonapi_attr
    def summary(self):
        """Computed, read-only presentation of current workflow state."""
        return f"{self.title} · {self.status}"

    @jsonapi_rpc(http_methods=["POST"])
    def complete(self, version: int):
        """Complete work with optimistic concurrency."""
        from actions import complete_task
        return complete_task(self, version)


class AuditEvent(ProtectedResource, Base):
    __tablename__ = "AuditEvent"
    http_methods = ["GET"]
    id: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str | None] = mapped_column(ForeignKey("Client.id"), nullable=True, index=True)
    actor: Mapped[str]
    created: Mapped[str]
    action: Mapped[str]
    subject: Mapped[str]


# Private tables never inherit SAFRSBase and are never registered with either API.
class Account(Base):
    __tablename__ = "_account"
    user_id: Mapped[str] = mapped_column(ForeignKey("UserProfile.id"), primary_key=True)
    password_hash: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)
    active: Mapped[bool] = mapped_column(default=True)


class ReviewState(Base):
    __tablename__ = "_review_state"
    id: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("Client.id"))
    kind: Mapped[str]
    target: Mapped[str]
    version: Mapped[int]
    payload: Mapped[dict] = mapped_column(JSON)


EXPOSED.update({Role: "name", UserProfile: "name", Client: "name",
                AccountantAssignment: "id", Task: "title", AuditEvent: "action"})


class DemoMeta(Base):
    __tablename__ = "_demo_meta"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int]
