"""Reconcile independent discovery with the three checkout pytest invocations."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path("/app/safrs")
STORE = Path("/coverage")
GROUPS = ("core", "performance", "LogicBank")
collected = []
outcomes = {}


def pytest_collection_finish(session):
    collected.extend(item.nodeid.removeprefix("safrs/") for item in session.items)


def pytest_runtest_logreport(report):
    if report.when == "call" or not report.passed:
        outcomes[report.nodeid.removeprefix("safrs/")] = report.outcome


def pytest_sessionfinish(session, exitstatus):
    group = os.environ["SAFRS_CASE_GROUP"]
    (STORE / f"cases-{group}.json").write_text(json.dumps({
        "collected": sorted(collected), "outcomes": outcomes,
    }))


def reconcile(out):
    # Include standalone check scripts even when pytest's filename rules omit them.
    paths = []
    for path in sorted((ROOT / "tests").rglob("*.py")):
        tree = ast.parse(path.read_bytes(), filename=str(path))
        if path.match("test_*.py") or path.match("*_test.py") or any(
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
            for n in ast.walk(tree)
        ):
            paths.append(str(path.relative_to(ROOT)))
    if not paths:
        raise RuntimeError("No checkout tests found")
    subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-o", "addopts=",
         "-p", "suite_inventory", *paths],
        cwd=ROOT, env=dict(os.environ, SAFRS_CASE_GROUP="expected"),
        stdout=subprocess.DEVNULL, check=True,
    )

    def read(group):
        return json.loads((STORE / f"cases-{group}.json").read_text())

    expected = set(read("expected")["collected"])
    groups = {name: read(name)["outcomes"] for name in GROUPS}
    actual = {key for cases in groups.values() for key in cases}
    report = {
        "expected": sorted(expected), "groups": groups,
        "missing": sorted(expected - actual), "unexpected": sorted(actual - expected),
        "uncollected_files": sorted(set(paths) - {key.split("::")[0] for key in expected}),
        "not_passed": sorted(key for cases in groups.values() for key, status in cases.items()
                             if status != "passed"),
    }
    (out / "test-inventory.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
