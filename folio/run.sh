#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")"
umask 077

# Both folders point to the same Folio source as the Docker demo.
if [[ ! -f backend/folio/ledger.py || ! -f frontend/src/folio/resources.tsx ]]; then
    echo "Missing shared Folio source. Check the two links described in folio/README.md." >&2
    exit 1
fi

accounting="$(.venv/bin/python -B backend/folio_paths.py accounting)"
export FOLIO_ACCOUNTING_ROOT="$accounting"
case "${1:-demo}" in
  demo) export REVIEW_PORT="${REVIEW_PORT:-5173}"
        REVIEW_WORKSPACE="$(.venv/bin/python - <<'PYTHON'
from pathlib import Path
import os
runs=[p for p in Path(os.environ["FOLIO_ACCOUNTING_ROOT"]).glob('.demo-acme-*') if not p.is_symlink() and (p/'state/accounting.sqlite').is_file() and (p/'output/2026/latest/advice.md').is_file()]
if not runs:raise SystemExit("Run the 2026 ACME demo first.")
print(max(runs,key=lambda p:(p/'output/2026/latest/advice.md').stat().st_mtime))
PYTHON
)"
        export REVIEW_WORKSPACE
        unset REVIEW_TOKEN;;
  komptine) export REVIEW_PORT="${REVIEW_PORT:-5175}"
            REVIEW_WORKSPACE="$(cd "$accounting" && .venv/bin/python -B scripts/komptine_demo.py)"
            export REVIEW_WORKSPACE
            unset REVIEW_TOKEN;;
  private) export REVIEW_PORT="${REVIEW_PORT:-5174}"
           REVIEW_WORKSPACE="$(.venv/bin/python -B backend/folio_paths.py private)"
           export REVIEW_WORKSPACE
           unset REVIEW_TOKEN;;
  *) echo "Use ./run.sh [demo|komptine|private]"; exit 1;;
esac
test -f "$REVIEW_WORKSPACE/state/accounting.sqlite" || { echo "Run the accounting playbook first."; exit 1; }
# Follow the shared source link so a change made from either app is picked up.
index=frontend/dist/index.html
if [[ ! -f "$index" ]] || [[ -n "$(find -L frontend/src frontend/index.html \
    frontend/vite.config.ts frontend/package.json frontend/package-lock.json \
    -type f -newer "$index" -print -quit)" ]]; then
    (unset REVIEW_TOKEN REVIEW_WORKSPACE FOLIO_ACCOUNTING_ROOT FOLIO_PRIVATE_WORKSPACE FOLIO_CONFIG; cd frontend && npm run build)
fi
if [[ ${1:-demo} == private ]]; then
    REVIEW_TOKEN="$(.venv/bin/python -c 'import secrets;print(secrets.token_urlsafe())')"
    export REVIEW_TOKEN
fi
exec .venv/bin/python -B backend/launch.py
