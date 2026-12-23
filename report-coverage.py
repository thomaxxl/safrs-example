"""Combine independent pytest-cov runs inside the same image and source tree."""
from pathlib import Path
import coverage
import suite_inventory
import sys
import tarfile

root = Path("/coverage")
out = root / "reports"
package = Path("/app/safrs/safrs")
groups = {"flask": ["flask-app", "flask-regression"],
          "fastapi": ["fastapi-app", "fastapi-regression"]}
groups["combined"] = groups["flask"] + groups["fastapi"] + ["core", "performance", "LogicBank"]
for name, runs in groups.items():
    dest = out / name
    dest.mkdir(parents=True)
    cov = coverage.Coverage(data_file=str(dest / ".coverage"), source=[str(package)], branch=True)
    paths = [root / (".coverage." + run) for run in runs]
    for path in paths:
        data = coverage.CoverageData(basename=str(path))
        data.read()
        if not data.has_arcs() or not data.measured_files():
            raise SystemExit(f"Missing branch data for {path.name}")
    cov.combine(data_paths=[str(p) for p in paths], strict=True, keep=True)
    cov.save()
    cov.json_report(outfile=str(dest / "coverage.json"))
    cov.xml_report(outfile=str(dest / "coverage.xml"))
    cov.html_report(directory=str(dest / "html"))
suite_inventory.reconcile(out)
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    archive.add(out, arcname=".")
