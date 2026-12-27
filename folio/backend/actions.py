"""Workspace operations used by the SAFRS instance methods."""

import base64, json
from safrs.errors import ValidationError
import snapshot
from pydantic import BaseModel, ConfigDict
from profile_notes import save_note, read_notes, Changed, corrections, save_correction


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = ""
    version: int = 0
    scope: str
    target: str
    body: str
    archived: bool = False


def profile_notes(run):
    results = snapshot.checked(
        snapshot.workspace / "state" / (run.run + ".notes.json"), snapshot.workspace
    )
    evaluated = json.loads(results.read_text()) if results.is_file() else {}
    notes = read_notes(snapshot.workspace)
    for n in notes:
        entry = evaluated.get(n["id"], {})
        n["outcome"] = (
            entry.get("outcome") if entry.get("version") == n["version"] else None
        )
    return notes


def store_note(period, note: dict):
    try:
        with snapshot.lock:
            return dict(
                id=save_note(
                    snapshot.workspace, **Note.model_validate(note).model_dump()
                )
            )
    except Changed:
        raise ValidationError("Reload the updated note.", 409) from None
    except ValueError:
        raise ValidationError("Check the note and its target.", 422) from None


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int
    values: dict[str, str | int]


def show_correction(item: int):
    if item not in snapshot.editable:
        raise ValidationError("Unavailable", 404)
    code, settings, applied = snapshot.editable[item]
    entry = corrections(snapshot.workspace).get(
        (code, settings), dict(version=0, values={})
    )
    return dict(**entry, applied=applied)


def correct(item: int, edit: dict):
    if item not in snapshot.editable:
        raise ValidationError("Unavailable", 404)
    code, settings, _ = snapshot.editable[item]
    try:
        edit = Correction.model_validate(edit)
        with snapshot.lock:
            return dict(
                version=save_correction(
                    snapshot.workspace, code, settings, edit.version, edit.values
                )
            )
    except Changed:
        raise ValidationError("Reload the corrected fields.", 409) from None
    except ValueError:
        raise ValidationError("Check the entered values.", 422) from None


def preview(item: int, page: int | None = None, thumbnail: bool = False):
    """Render a verified page, never return an arbitrary path or active PDF content."""
    import pymupdf

    try:
        path, digest, initial = snapshot.assets[item]
        if path.suffix.lower() not in {
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tif",
            ".tiff",
            ".webp",
        }:
            raise ValueError()
        if page is None:
            page = initial
        page = int(page)
        thumbnail = str(thumbnail).lower() in ("true", "1")
        with snapshot.lock:
            data = (
                snapshot.original(item)
                if digest
                else snapshot.checked(path, snapshot.output).read_bytes()
            )
            with pymupdf.open(stream=data, filetype=path.suffix[1:]) as doc:
                if not 1 <= page <= len(doc):
                    raise ValueError()
                src = doc[page - 1]
                scale = min(
                    3,
                    (420 if thumbnail else 1900) / max(src.rect.width, src.rect.height),
                )
                pix = src.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
                return dict(
                    pages=len(doc),
                    image=base64.b64encode(
                        pix.tobytes("jpg", jpg_quality=78 if thumbnail else 90)
                    ).decode(),
                )
    except Exception:
        raise ValidationError("Preview unavailable or source changed", 404) from None
