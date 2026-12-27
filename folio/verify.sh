#!/bin/bash
set -euo pipefail
cd -P "$(dirname "$0")"
umask 077
export FOLIO_FIXTURE="$(mktemp -d)"
trap 'rm -rf "$FOLIO_FIXTURE"' EXIT
FOLIO_FIXTURE="$(cd "$FOLIO_FIXTURE" && pwd -P)"
(cd frontend && npm run build)
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python tests/fixture.py "$FOLIO_FIXTURE"
(cd frontend && npm test)
