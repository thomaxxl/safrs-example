from __future__ import annotations

import re
from importlib.metadata import metadata

from packaging.specifiers import SpecifierSet
import tomllib
from pathlib import Path


def test_safrs_pyproject_requires_python_310_plus() -> None:
    pyproject_path = Path("safrs/pyproject.toml")
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

    requirement = SpecifierSet(pyproject["project"]["requires-python"])
    for version in ("3.10", "3.11", "3.12"):
        assert version in requirement
    for version in ("3.8", "3.9", "4.0"):
        assert version not in requirement
    classifiers = set(pyproject["project"]["classifiers"])
    assert "Programming Language :: Python :: 3.10" in classifiers
    assert "Programming Language :: Python :: 3.11" in classifiers
    assert "Programming Language :: Python :: 3.12" in classifiers
    assert "Programming Language :: Python :: 3.9" not in classifiers


def test_safrs_installed_metadata_matches_pyproject() -> None:
    pyproject = tomllib.loads(Path("safrs/pyproject.toml").read_text(encoding="utf-8"))
    installed = metadata("safrs")
    assert SpecifierSet(installed["Requires-Python"]) == SpecifierSet(
        pyproject["project"]["requires-python"]
    )
    assert set(installed.get_all("Classifier") or []) == set(pyproject["project"]["classifiers"])


def test_safrs_python_ci_uses_supported_runtime() -> None:
    workflow = Path("safrs/.github/workflows/python-app.yml").read_text(encoding="utf-8")
    assert re.search(r"python-version:\s*\"?3\.10\"?", workflow)
    assert "Python 3.8" not in workflow
