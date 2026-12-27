"""Read a published comparison for a Folio period without opening Komptine."""

import base64
from contextlib import ExitStack
import hashlib
import os
import re
import stat
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from safrs.errors import ValidationError


class PublicFields(BaseModel):
    # Keep internal accounting metadata out of the review API at every depth.
    model_config = ConfigDict(strict=True, extra="ignore", str_max_length=4096)


class Metric(PublicFields):
    label: str
    value: str


class Issue(PublicFields):
    severity: Literal["blocked", "warning", "info"]
    code: str
    message: str


class Match(PublicFields):
    document: str
    movement: str
    basis: str


# Both the values and their difference must fit in a JS safe integer.
Cents = Annotated[int, Field(gt=-(2**52), lt=2**52)]


class VAT(PublicFields):
    grid: str
    accounting_cents: Cents | None
    komptine_cents: Cents | None


class Draft(PublicFields):
    name: str = Field(
        pattern=r"^[a-z0-9][a-z0-9_-]{0,95}[.](xml|xhtml|xlsx|txt|csv|json)$",
    )
    label: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size: int = Field(ge=0, le=64 * 1024**2)


class Summary(PublicFields):
    version: Literal["accounting.komptine/1"] = Field(alias="schema")
    run_id: str
    period: str
    cutoff: str
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    metrics: list[Metric]
    issues: list[Issue]
    matches: list[Match]
    vat: list[VAT]
    artifacts: list[Draft]


def _read(directory, name, limit):
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    fd = os.open(name, flags, dir_fd=directory)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError
        return data
    finally:
        os.close(fd)


def read(period, expected_run, *, selection=None):
    """Only the server's published Period determines the directory and filenames."""
    from snapshot import workspace

    if expected_run != period.run or not re.fullmatch("[0-9a-f]{16}", period.run):
        raise ValidationError("Reload the selected accounting run.", 409)

    with ExitStack() as stack:

        def directory(name, parent=None):
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(name, flags, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        try:
            # Walk from the root with pinned descriptors. A replace or symlink
            # swap cannot redirect a subsequent open to a different directory.
            parent = directory(workspace.anchor)
            for part in (*workspace.parts[1:], "state"):
                if part == "..":
                    raise ValueError
                parent = directory(part, parent)
            try:
                root = directory(period.run + ".komptine", parent)
            except FileNotFoundError:
                if selection is None:
                    return {"available": False}
                raise
            summary = Summary.model_validate_json(
                _read(root, "summary.json", 8 * 1024**2)
            )
            names = {draft.name for draft in summary.artifacts}
            if (
                (summary.run_id, summary.period, summary.cutoff)
                != (period.run, period.label, period.cutoff)
                or names.intersection({"summary.json", "audit.json"})
                or len(names) != len(summary.artifacts)
            ):
                raise ValueError
            if selection is None:
                return {"available": True, **summary.model_dump(by_alias=True)}

            slot, digest = selection
            if not re.fullmatch(r"[0-9]{1,6}", str(slot)):
                raise ValueError
            draft = summary.artifacts[int(slot)]
            if digest != draft.sha256:
                raise ValueError
            data = _read(root, draft.name, draft.size)
            if len(data) != draft.size or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError
            return {"content": base64.b64encode(data).decode("ascii")}
        except (OSError, ValueError, IndexError):
            raise ValidationError(
                "Cannot verify this Komptine comparison.", 422
            ) from None
