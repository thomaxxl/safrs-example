#!/bin/sh
# Foreground server. Ctrl+C stops it and preserves the synthetic state volume.
set -eu
cd "$(dirname "$0")/.."
ctx=$1
export DEMO_BACKEND=$2 DEMO_PORT=$3
if ! docker --context "$ctx" info >/dev/null 2>&1; then
  if [ -f .safrs-colima-home ] && [ -f .safrs-colima-profile ] && [ "$ctx" = "$(cat .safrs-docker-context)" ]; then
    local_home=$(cat .safrs-colima-home)
    COLIMA_HOME="$local_home" LIMA_HOME="$local_home/_lima" colima start "$(cat .safrs-colima-profile)" --activate=false --mount none --cpu 4 --memory 8 --disk 24
  elif [ "$ctx" = colima-safrs ]; then
    colima start safrs --activate=false --mount none --cpu 4 --memory 8 --disk 24
  else
    echo "Docker context unavailable — $ctx" >&2; exit 1
  fi
fi
project="safrs-demo-$DEMO_PORT"
# Do not adopt a server launched elsewhere, even if its port lock is absent.
if [ -n "$(docker --context "$ctx" ps -q --filter "label=com.docker.compose.project=$project")" ]; then
  echo "A demo is already running on port $DEMO_PORT. Stop its launcher before restarting." >&2
  exit 1
fi
SAFRS_STAGE=$(mktemp -d /tmp/safrs-demo.XXXXXXXX)
export SAFRS_STAGE
compose() { docker --context "$ctx" compose -f demo/compose.yaml -p "$project" "$@"; }
cleanup() {
  code=$?
  trap - EXIT HUP INT TERM
  compose down --remove-orphans || true
  rm -rf "$SAFRS_STAGE"
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
python3.12 stage-source.py "$SAFRS_STAGE" demo
printf '\nFolio synthetic accounting demo — http://127.0.0.1:%s\nBackend — %s. Ctrl+C stops the server and preserves demo data.\n' "$DEMO_PORT" "$DEMO_BACKEND"
compose up --build --abort-on-container-exit --exit-code-from web
