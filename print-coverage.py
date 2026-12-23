"""Print coverage combined across pytest groups from this invocation."""
from pathlib import Path
import json
import coverage

root = Path("/coverage")
paths = sorted(root.glob(".coverage.*"))
if not paths:
    print("\nNo coverage data collected for this run.")
else:
    for path in paths:
        data = coverage.CoverageData(basename=str(path))
        data.read()
        if not data.has_arcs() or not data.measured_files():
            raise SystemExit(f"Incomplete coverage data in {path.name}")
    cov = coverage.Coverage(data_file=str(root / "aggregate.coverage"),
                            source=["/app/safrs/safrs"], branch=True)
    cov.combine(data_paths=[str(p) for p in paths], strict=True, keep=True)
    cov.save()
    dest = root / "aggregate.json"
    cov.json_report(outfile=str(dest))
    totals = json.loads(dest.read_text())["totals"]
    print(f"\n=== Aggregate coverage for this run ({len(paths)} groups) ===")
    for label, covered, total in (
        ("Lines", "covered_lines", "num_statements"),
        ("Branches", "covered_branches", "num_branches"),
    ):
        count, denominator = totals[covered], totals[total]
        percent = 100 * count / denominator if denominator else 100.0
        print(f"{label:<9} {percent:.2f}%  ({count}/{denominator})")
    print("Combined from " + ", ".join(p.name.removeprefix(".coverage.") for p in paths))
