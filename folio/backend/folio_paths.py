"""Find the external Accounting playbook without embedding workstation paths."""
import json
import os
from pathlib import Path
import sys

REPOSITORY = Path(__file__).resolve().parents[2]


def configured(key, variable):
    value = os.getenv(variable)
    if not value:
        config = Path(os.getenv("FOLIO_CONFIG") or "~/.config/folio/paths.json").expanduser()
        if config.resolve().is_relative_to(REPOSITORY):
            raise RuntimeError("Keep the Folio configuration outside this checkout.")
        if config.is_file():
            value = json.loads(config.read_text(encoding="utf-8")).get(key)
    if not isinstance(value, str) or not Path(value).expanduser().is_absolute():
        raise RuntimeError(f"Configure {key} in the external Folio settings or set {variable}.")
    return Path(value).expanduser()


def external_workspace(path):
    if path.resolve().is_relative_to(REPOSITORY):
        raise RuntimeError("Keep Accounting data and state outside the source checkout.")
    return path


def accounting_root():
    root = external_workspace(configured("accounting_root", "FOLIO_ACCOUNTING_ROOT").resolve())
    if not (root / "scripts/accounting.py").is_file():
        raise RuntimeError("Cannot locate the Accounting playbook. Check accounting_root.")
    return root


def private_workspace():
    path = external_workspace(configured("private_workspace", "FOLIO_PRIVATE_WORKSPACE"))
    if path.name != ".private" or path.parent.name != "output" or path.resolve() != path:
        raise RuntimeError("Expected a direct path to the private playbook workspace.")
    external_workspace(path.parents[1])
    return path


if __name__ == "__main__":
    try:
        mode, = sys.argv[1:]
        print({"accounting": accounting_root, "private": private_workspace}[mode]())
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit("Cannot read the external Folio settings.") from exc
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
