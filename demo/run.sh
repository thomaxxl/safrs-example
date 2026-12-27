#!/bin/sh
# Hold the per-port lock until the foreground server finishes its cleanup.
set -eu
exec python3.12 "$(dirname "$0")/launch.py" "$@"
