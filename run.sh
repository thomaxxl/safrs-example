#!/bin/sh
# Run isolated Docker tests against the local SAFRS working tree.
set -eu
cd "$(dirname "$0")"

print_help() {
  cat <<'HELP'
SAFRS Docker test launcher

Usage
  ./run.sh [options] [command] [options] [--] [pytest arguments]

Commands
  test       One backend's app and regression tests (default)
  all        Both backends, core, performance and LogicBank, with full coverage
  coverage   Alias for all
  core       SAFRS checkout tests, excluding performance
  perf       Performance tests without coverage instrumentation
  logicbank  Isolated LogicBank integration test
  fuzz       Separate Hypothesis suite without coverage instrumentation
  demo       Synthetic accounting app with persistent users, roles and clients

Options
  -h, --help                 Show help without starting Docker
  --backend flask|fastapi    Backend for test or demo (default fastapi)
  --port PORT                Demo localhost port (default 5658)
  --profile PROFILE          Fuzz profile (default smoke)
  --docker-context NAME      Docker context (default colima-safrs)
  --                         Forward remaining arguments to pytest

Fuzz profiles
  smoke, standard, deep, overnight

Examples
  ./run.sh all
  ./run.sh demo --backend fastapi
  ./run.sh demo --backend flask --port 5659
  ./run.sh test --backend flask
  ./run.sh core -k relationship
  ./run.sh fuzz --profile deep --hypothesis-show-statistics
  ./run.sh test -- --help

Environment
  SAFRS_BACKEND, SAFRS_FUZZ_PROFILE and SAFRS_DOCKER_CONTEXT provide defaults.
  Command-line options override environment values.

Coverage and results
  Coverage-enabled commands end with aggregate line and branch percentages.
  test combines its selected backend's groups. all combines all seven groups.
  all also exports reports under results/coverage/ and updates latest on success.
  all and coverage accept no pytest arguments. Other commands forward them.
  Pytest arguments to test run that selection instead of both default groups.

Exit codes
  0 means success, 2 means invalid usage. Test failures return the first failing
  group's exit code. Remaining groups still run. Setup failures stop the run.
HELP
}

usage_error() {
  printf 'Error — %s\nRun ./run.sh --help for usage.\n' "$1" >&2
  exit 2
}

require_value() {
  if [ "$#" -lt 2 ] || [ -z "$2" ]; then usage_error "$1 requires a value"; fi
  case "$2" in --*|-h) usage_error "$1 requires a value" ;; esac
}

# Stop parsing at the first pytest argument, preserving its quoting.
mode=test
mode_supplied=false
demo_port=${SAFRS_DEMO_PORT:-5658}
port_option=false
backend_option=false
profile_option=false
context_option=false
test_backend=${SAFRS_BACKEND:-fastapi}
fuzz_profile=${SAFRS_FUZZ_PROFILE:-smoke}
ctx=${SAFRS_DOCKER_CONTEXT:-colima-safrs}
while [ "$#" -gt 0 ]; do
  case "$1" in
    -h|--help|help) print_help; exit 0 ;;
    --backend)
      require_value "$@"
      test_backend=$2
      backend_option=true
      shift 2 ;;
    --port)
      require_value "$@"
      demo_port=$2
      port_option=true
      shift 2 ;;
    --profile)
      require_value "$@"
      fuzz_profile=$2
      profile_option=true
      shift 2 ;;
    --docker-context)
      require_value "$@"
      ctx=$2
      context_option=true
      shift 2 ;;
    --) shift; break ;;
    test|all|coverage|core|perf|logicbank|fuzz|demo)
      if [ "$mode_supplied" = true ]; then break; fi
      mode=$1
      mode_supplied=true
      shift ;;
    *)
      if [ "$mode_supplied" = true ]; then break; fi
      usage_error "Unknown command or option '$1'" ;;
  esac
done
[ "$mode" != coverage ] || mode=all
if [ "$mode" = all ] && [ "$#" -gt 0 ]; then
  usage_error "all and coverage do not accept pytest arguments"
fi
if [ "$backend_option" = true ] && [ "$mode" != test ] && [ "$mode" != demo ]; then
  usage_error "--backend applies only to test or demo; all always runs both backends"
fi
if [ "$profile_option" = true ] && [ "$mode" != fuzz ]; then
  usage_error "--profile applies only to fuzz"
fi
case "$mode/$test_backend" in
  test/flask|test/fastapi|demo/flask|demo/fastapi) ;;
  test/*|demo/*) usage_error "Backend must be flask or fastapi" ;;
esac
case "$mode/$fuzz_profile" in
  fuzz/smoke|fuzz/standard|fuzz/deep|fuzz/overnight) ;;
  fuzz/*) usage_error "Unknown fuzz profile '$fuzz_profile'" ;;
esac

# Optional machine-local recovery settings never enter the published checkout.
if [ "$context_option" = false ] && [ -z "${SAFRS_DOCKER_CONTEXT:-}" ] &&
   [ -f .safrs-docker-context ]; then
  IFS= read -r ctx < .safrs-docker-context
fi

if [ "$port_option" = true ] && [ "$mode" != demo ]; then usage_error "--port applies only to demo"; fi
if [ "$mode" = demo ]; then
  [ "$#" -eq 0 ] || usage_error "demo does not accept pytest arguments"
  case "$demo_port" in ''|*[!0-9]*) usage_error "Port must be an integer" ;; esac
  [ "$demo_port" -ge 1024 ] && [ "$demo_port" -le 65535 ] || usage_error "Port must be 1024 to 65535"
  exec ./demo/run.sh "$ctx" "$test_backend" "$demo_port"
fi

compose() {
  docker --context "$ctx" compose -f compose.yaml -p "$project" "$@"
}

record_failure() {
  if [ "$status" -eq 0 ]; then status=$1; fi
}

cleanup() {
  cleanup_status=$1
  trap - EXIT HUP INT TERM
  if [ -n "$SAFRS_STAGE" ]; then rm -rf "$SAFRS_STAGE"; fi
  if [ "$compose_started" = true ]; then
    compose down -v --remove-orphans || echo "Warning — Docker cleanup failed" >&2
  fi
  exit "$cleanup_status"
}

prepare_environment() {
  for dependency in docker python3.12 git; do
    command -v "$dependency" >/dev/null 2>&1 || {
      echo "Required command missing — $dependency" >&2
      exit 1
    }
  done
  if ! docker --context "$ctx" info >/dev/null 2>&1; then
    if [ -f .safrs-docker-context ] && [ -f .safrs-colima-home ] &&
       [ -f .safrs-colima-profile ] && [ "$ctx" = "$(cat .safrs-docker-context)" ]; then
      local_colima_home=$(cat .safrs-colima-home)
      local_colima_profile=$(cat .safrs-colima-profile)
      mkdir -p "$local_colima_home"
      # Preserve the configured profile's existing development shares.
      COLIMA_HOME="$local_colima_home" LIMA_HOME="$local_colima_home/_lima" colima start "$local_colima_profile" --activate=false
    elif [ "$ctx" = colima-safrs ]; then
      colima start safrs --activate=false --mount none --cpu 4 --memory 4 --disk 24
    else
      echo "Docker context unavailable — $ctx" >&2
      exit 1
    fi
  fi
  if [ "$mode" = fuzz ]; then
    docker --context "$ctx" volume create safrs-fuzz-corpus >/dev/null
  fi
  SAFRS_STAGE=$(mktemp -d /tmp/safrs-stage.XXXXXXXX)
  export SAFRS_STAGE
  python3.12 stage-source.py "$SAFRS_STAGE" "$mode"
  compose_started=true
  compose build safrs
}


run_group() {
  label=$1
  shift
  printf '\n=== %s ===\n' "$label"
  key=$(printf '%s' "$label" | sed 's| / |-|')
  case "$mode/$label" in
    all/core|all/performance|all/LogicBank)
      set -- -e "SAFRS_CASE_GROUP=$label" "$@" -p suite_inventory ;;
  esac
  if compose run --rm -T -e "COVERAGE_FILE=/coverage/.coverage.$key" "$@"; then
    result=PASS
  else
    code=$?
    result="FAIL (exit $code)"
    record_failure "$code"
  fi
  printf '%-28s %s\n' "$label" "$result" >> "$SAFRS_STAGE/results.txt"
}

run_integration() {
  backend=$1
  run_group "$backend / app" -e "SAFRS_BACKEND=$backend" safrs tests
  # Collect independently even if the app's conftest fails to import.
  paths=$(python3.12 -c 'import configparser; c=configparser.ConfigParser(); c.read("pytest.ini"); print(" ".join(p for p in c["pytest"]["testpaths"].split() if p != "tests"))')
  if [ -n "$paths" ]; then
    set -f
    set -- $paths
    set +f
    run_group "$backend / regression" -e "SAFRS_BACKEND=$backend" safrs "$@"
  fi
}

run_shared() {
  group=$1
  shift
  case "$group" in
    fuzz)
      run_group fuzz \
        -v safrs-fuzz-corpus:/fuzz-corpus \
        -e SAFRS_FUZZ_DATABASE=/fuzz-corpus \
        -e "SAFRS_FUZZ_PROFILE=$fuzz_profile" \
        -w /app/safrs safrs \
        fuzz/properties.py fuzz/http_properties.py fuzz/campaign.py --no-cov "$@" ;;
    core) run_group core -w /app/safrs safrs tests --ignore=tests/performance "$@" ;;
    perf)
      if [ "$mode" != all ]; then set -- --no-cov "$@"; fi
      run_group performance -w /app/safrs safrs tests/performance "$@"
      ;;
    logicbank) run_group LogicBank safrs safrs/tests/check_fastapi_logicbank.py "$@" ;;
  esac
}

export_coverage() {
  mkdir -p results/coverage
  out=$(mktemp -d "results/coverage/$(date -u +%Y%m%dT%H%M%SZ).XXXXXXXX")
  if compose run --rm --no-deps -T --entrypoint python safrs /app/report-coverage.py > "$SAFRS_STAGE/reports.tar" &&
     tar -xf "$SAFRS_STAGE/reports.tar" -C "$out" &&
     python3.12 coverage-summary.py "$out" "$status"; then
    echo "Coverage export complete"
  else
    echo "Coverage export failed" >&2
    record_failure 1
  fi
}

print_results() {
  printf '\n=== SAFRS test results ===\n'
  cat "$SAFRS_STAGE/results.txt"
  case "$mode" in
    all|test|core|logicbank)
      if compose run --rm --no-deps -T --entrypoint python safrs /app/print-coverage.py; then
        :
      else
        echo "Aggregate coverage failed" >&2
        record_failure 1
      fi
      ;;
  esac
}

# Preserve the original result even if cleanup has a separate failure.
status=0
project="safrs-test-$$"
COMPOSE_PROJECT_NAME=$project
export COMPOSE_PROJECT_NAME
SAFRS_STAGE=
compose_started=false
trap 'cleanup $?' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
prepare_environment

case "$mode" in
  all)
    run_integration flask
    # Each backend receives a fresh disposable PostgreSQL database.
    compose rm -sfv db
    run_integration fastapi
    for suite in core perf logicbank; do run_shared "$suite"; done
    export_coverage ;;
  test)
    if [ "$#" -eq 0 ]; then
      run_integration "$test_backend"
    else
      run_group "$test_backend / selected" -e "SAFRS_BACKEND=$test_backend" safrs "$@"
    fi ;;
  *) run_shared "$mode" "$@" ;;
esac
print_results
exit "$status"
