"""Compare percentages only between successful complete runs."""
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])
previous = out.parent / "latest"
summary = {}
for group in ("flask", "fastapi", "combined"):
    totals = json.loads((out / group / "coverage.json").read_text())["totals"]
    print(group, end="")
    summary[group] = {}
    for kind, covered, total in (("lines", "covered_lines", "num_statements"),
                                 ("branches", "covered_branches", "num_branches")):
        pct = 100 * totals[covered] / totals[total]
        summary[group][kind] = pct
        print(f"  {kind} {totals[covered]}/{totals[total]} ({pct:.2f}%)", end="")
        if (previous / "summary.json").exists():
            old = json.loads((previous / "summary.json").read_text())[group][kind]
            print(f" ({pct-old:+.2f} pp)", end="")
    print()
(out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print("Reports:", out.resolve())
inventory = json.loads((out / "test-inventory.json").read_text())
total = len(inventory["expected"])
print(f"Checkout cases accounted for: {total - len(inventory['missing'])}/{total}")
for field in ("missing", "unexpected", "uncollected_files", "not_passed"):
    if inventory[field]:
        print(field, inventory[field][:10], file=sys.stderr)
        raise SystemExit(1)
if sys.argv[2] == "0":
    link = out.parent / (".latest-" + out.name)
    link.symlink_to(out.name)
    link.replace(previous)
