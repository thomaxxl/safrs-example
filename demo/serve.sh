#!/bin/sh
# Foreground server. Ctrl+C stops the watchers; the host retains the demo state.
set -eu
cd "$(dirname "$0")/.."
ctx=$1
export DEMO_BACKEND=$2 DEMO_PORT=$3
project="safrs-demo-$DEMO_PORT"
docker_ctx() { docker --context "$ctx" "$@"; }
compose() { docker_ctx compose -f demo/compose.yaml -p "$project" "$@"; }
host() { python3.12 -B demo/host.py "$@"; }

if ! docker_ctx info >/dev/null 2>&1; then
  if [ -f .safrs-colima-home ] && [ -f .safrs-colima-profile ] && [ "$ctx" = "$(cat .safrs-docker-context)" ]; then
    local_home=$(cat .safrs-colima-home)
    COLIMA_HOME="$local_home" LIMA_HOME="$local_home/_lima" colima start "$(cat .safrs-colima-profile)" --activate=false
  elif [ "$ctx" = colima-safrs ]; then
    colima start safrs --activate=false --mount "$PWD/demo" --mount "$(host package)" --mount "$(host home):w" --cpu 4 --memory 8 --disk 24
  else
    echo "Docker context unavailable — $ctx" >&2; exit 1
  fi
fi
# Do not adopt a server launched elsewhere, even if its port lock is absent.
active=$(docker_ctx ps -q --filter "label=com.docker.compose.project=$project")
if [ -n "$active" ]; then
  echo "A demo is already running on port $DEMO_PORT. Stop its launcher before restarting." >&2
  exit 1
fi

SAFRS_PACKAGE=$(host package)
home=$(host home)
DEMO_DIR="$home/$DEMO_PORT"
DEMO_UID=$(id -u)
DEMO_GID=$(id -g)
DEMO_WEB_TAG=$(host tag web)
DEMO_UI_TAG=$(host tag ui)
export SAFRS_PACKAGE DEMO_DIR DEMO_UID DEMO_GID DEMO_WEB_TAG DEMO_UI_TAG
for service in web ui; do
  case "$service" in web) tag=$DEMO_WEB_TAG ;; ui) tag=$DEMO_UI_TAG ;; esac
  if ! docker_ctx image inspect "safrs-folio-$service:$tag" >/dev/null 2>&1; then
    compose build "$service"
  fi
done
host prepare "$ctx" "$DEMO_PORT"
cleanup() {
  code=$?
  trap - EXIT HUP INT TERM
  compose down --remove-orphans || true
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
printf '\nFolio synthetic accounting demo — http://127.0.0.1:%s\nBackend — %s. Ctrl+C stops the server.\nHost state — %s/state\nSAFRS — %s\n' "$DEMO_PORT" "$DEMO_BACKEND" "$DEMO_DIR" "$SAFRS_PACKAGE"
compose up --no-build --abort-on-container-exit --exit-code-from web
