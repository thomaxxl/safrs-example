# SAFRS example and test suite

Docker integration tests and synthetic examples for Flask and FastAPI, built
against the SAFRS source checkout. Tests use disposable PostgreSQL and SQLite
data. No production database or credentials are required.

## Getting started

Install Git, Docker with Compose and BuildKit support for additional build
contexts, and Python 3.12. Clone with the pinned SAFRS submodule.

    git clone --recurse-submodules https://github.com/thomaxxl/safrs-example.git
    cd safrs-example
    ./run.sh --help
    ./run.sh --docker-context default all

The launcher defaults to the optional Colima profile and context
colima-safrs. On Docker Desktop or a standard Docker installation, select
the appropriate context with --docker-context or SAFRS_DOCKER_CONTEXT.
Colima is started automatically only when its default context is selected
and unavailable.

## Select the source checkout

The test commands stage the pinned safrs/ submodule by default. The [Folio demo](demo/README.md) mounts the selected Python package directly. To exercise a
separate working tree, set SAFRS_SOURCE to its path. Alternatively, place
that path in a local .safrs-source file, which Git ignores. The environment
variable takes precedence. Uncommitted and nonignored untracked source files
are staged, excluding private configuration, databases, keys and caches.
The build verifies a SHA-256 manifest and imports the staged package.

The source checkout must contain the selected core tests and fuzz suite.
Use git submodule update --init to initialize the pinned revision.
The versioned support/ modules supply integration fixtures absent from that
checkout without replacing its tests. See support/README.md for their provenance.
The public Northwind database is copied only at its reviewed tracked path and
SHA-256 checksum. Modified, untracked and other database files remain excluded.

## Commands

    ./run.sh all
    ./run.sh test --backend flask
    ./run.sh test --backend fastapi
    ./run.sh core
    ./run.sh perf
    ./run.sh logicbank
    ./run.sh core -k relationship
    ./run.sh test -- --help

The default command is test and defaults to FastAPI. It runs the app and
regression groups in separate containers. Pytest arguments select tests
directly instead. The all command and its alias coverage run Flask, FastAPI,
core, performance and isolated LogicBank groups. The disposable PostgreSQL
database is recreated between backends. Shared tests select their own adapters.

Launcher options precede pytest arguments. Use -- to forward an option
such as --help to pytest. Existing SAFRS_BACKEND, SAFRS_FUZZ_PROFILE and
SAFRS_DOCKER_CONTEXT defaults remain supported. The all and coverage modes
accept no pytest arguments.

A failing test group leaves the remaining groups scheduled. The exit code
preserves the first group failure. Setup failures stop the run, and cleanup
removes the disposable project resources. The persistent fuzz example volume
is retained.

## Aggregate coverage

Each coverage-enabled invocation ends with an aggregate line and branch
summary. The test command combines its selected backend's app and regression
groups. The all command combines all seven groups, including the core tests.
The individual pytest tables show per-group coverage. Each invocation uses a
fresh volume, so earlier runs cannot contribute coverage.

Full runs export timestamped reports under results/coverage/.
The latest link is updated only after successful tests, complete coverage
data and checkout test reconciliation. Open
results/coverage/latest/combined/html/index.html for combined HTML.
The Flask, FastAPI and combined directories also contain JSON, XML and
coverage databases. The summary.json file records line and branch percentages
separately. The HTML headline combines statements and branches.

The test-inventory.json report compares independently collected checkout cases,
including parameter values and the isolated LogicBank check, with actual
outcomes. Missing, unexpected, skipped or failed checkout cases prevent a
successful full report. JSON:API audit snapshot tests verify known results,
which do not establish strict conformance. See the core audit documentation.

## Separate fuzz suite

    ./run.sh fuzz --hypothesis-show-statistics
    ./run.sh fuzz --profile deep --hypothesis-show-statistics
    ./run.sh fuzz --profile overnight --hypothesis-show-statistics
    ./run.sh fuzz -k test_http_

| Profile | Property examples | State sequences per backend | Maximum steps |
| --- | ---: | ---: | ---: |
| smoke | 40 | 40 | 10 |
| standard | 1,000 | 100 | 20 |
| deep | 10,000 | 1,000 | 30 |
| overnight | 100,000 | 10,000 | 75 |

Finite strategies can exhaust sooner. Generation is randomized. The Docker
volume safrs-fuzz-corpus retains Hypothesis examples across runs.
Use --hypothesis-seed=NUMBER or a printed failure reproduction blob to
reproduce a failure. See the source checkout's fuzz/README.md.

Properties exercise helpers, real application endpoints, nested includes,
filtering, sorting, pagination, serialization, state transitions and backend
parity using isolated SQLite data and in-process clients. Failures remain
strict failures. Fuzz and standalone performance runs disable coverage and
do not modify the coverage baseline.

## Synthetic test environment

The Compose database uses trust authentication on an internal network with
no published host ports. This configuration is intended for disposable
synthetic tests. Database files, local paths, private configuration, caches,
generated schemas and run artifacts are excluded from Git.

## Local Docker recovery settings

For an isolated test engine, an ignored .safrs-docker-context file can select a
machine-local context. CLI and SAFRS_DOCKER_CONTEXT values take precedence.
An accompanying ignored .safrs-colima-home and .safrs-colima-profile pair lets
the launcher start that context with its VM storage on a dedicated volume.
These local files are never committed. The default clone still uses the
documented Docker context selection.

## Source staging regression checks

Run the host-side boundary checks with Python's standard unittest runner.

    python3.12 -m unittest discover -s launcher-tests -v

These checks verify private tracked files and unrelated databases are excluded,
the exact reviewed public fixture is copied, modified or untracked fixtures are
rejected or excluded, and symlinks cannot escape the selected source checkout.

## Accounting demo

`./run.sh demo` starts the synthetic Folio accounting application on
http://127.0.0.1:5658. Use `--backend flask --port 5659` for Flask. It includes
client-scoped users and accountants, admin role/assignment management, accounting
review workflows, task CRUD and an API explorer. See [demo/README.md](demo/README.md)
for demo accounts, host setup and state migration.

Edit the demo or shared Folio files on the host. Python reloads automatically.
Refresh after Vite finishes bundling frontend edits. Docker reuses the images
until dependency inputs change. Per-port data lives outside the repository at
`~/.local/share/safrs-example/folio/<port>/state/` by default.
