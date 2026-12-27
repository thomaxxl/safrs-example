#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")"
python_bin="${PYTHON_BIN:-python3.12}"
"$python_bin" -m venv .venv
mkdir -p tmp
if [[ -n ${SAFRS_SOURCE:-} ]]; then
    source_path="$SAFRS_SOURCE"
else
    ref=495974a5fe9b3fcd23f24c7f11883537ce9f7e2c
    source_path=$(mktemp -d "$PWD/tmp/safrs.XXXXXXXX")
    trap 'rm -rf "$source_path"' EXIT
    git clone --quiet --no-checkout https://github.com/thomaxxl/safrs.git "$source_path"
    git -C "$source_path" checkout -q --detach "$ref"
    git -C "$source_path" apply "$PWD/backend/safrs-fastapi.patch"
fi
.venv/bin/python -m pip install -q -r backend/requirements.txt "$source_path"
# Use the same reviewed client sources as the standalone demo image.
client=../demo/vendor/safrs-jsonapi-client
(cd "$client" && npm ci --no-audit --no-fund && npm run build)
(cd frontend && npm ci --no-audit --no-fund)
