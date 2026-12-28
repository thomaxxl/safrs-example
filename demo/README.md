# Folio accounting demo

From the repository root:

```sh
./run.sh demo
./run.sh demo --backend flask --port 5659
```

Open the printed address, normally http://127.0.0.1:5658, after Vite and
the API finish starting. The server binds to loopback. Ctrl+C stops both
watchers and keeps your data. FastAPI and Flask use the same workflows.
Each port has its own data. A second launcher for an active port exits without
interrupting it. Keep these public demo accounts on localhost.

Use **Review** for **Review queue**, **Findings** and **Reports**.
In **Documents**, choose **Gallery** for thumbnails or **List** for rows.
You can still open existing `?view=gallery` bookmarks.

| Username | Password | Access |
| --- | --- | --- |
| admin | DemoAdmin!2026 | All clients, accounts, roles and assignments |
| accountant | DemoAccountant!2026 | Edit, reconcile and review ACME |
| accountant2 | DemoAccountant!2026 | Edit, reconcile and review Sandbox B |
| client | DemoClient!2026 | Own ACME records |
| client2 | DemoClient!2026 | Own Sandbox B records |

Accounting preserves the original Folio dashboard, review queue, income, costs,
suppliers, transactions, documents, findings, reports, gallery, correction drafts,
comments, notes, preview and UBL remittance export. Corrections and policy notes
are persistent review drafts. The imported accounting snapshots remain synthetic
published runs; this demo does not file taxes, initiate payments or rerun the
external Accounting playbook.

Client work demonstrates CRUD, a task hierarchy, nested includes, computed fields
and versioned completion. People & access lets admins provision accounts, change
roles, reset passwords, create clients, grant and revoke accountant assignments.
API explorer offers scoped query examples. Interactive API documentation is at
`/docs`, with the active adapter's schema at `/jsonapi.json`.

## Develop on the host

Run the same launcher from the repository root. The first run builds Python
and Node dependencies. Later runs reuse the images by a digest of the Docker
build files, Python requirements and constraints, or npm manifests and locks.
After changing a dependency, stop and start the launcher to install it.

| Edit on the host | What happens |
| --- | --- |
| `demo/backend/`, including `folio/` | Uvicorn reloads the API automatically. |
| The selected SAFRS checkout’s `safrs/` package | The same watcher reloads both adapter types. |
| `demo/frontend/src/` and `demo/vendor/safrs-jsonapi-client/src/` | Vite rebundles the browser app. Refresh when it reports completion. |
| `demo/tests/` | Run the tests again in the existing web container. |
| `demo/fixtures/` | Use a fresh port to seed a different synthetic dataset. Existing databases retain their own records. |

Both watchers poll for changes so edits cross VM file shares. The UI builder
has no network and writes only the generated `dist/` directory on the host.
The web container serves it on the same origin as the API. Restart after
editing Vite configuration, Docker configuration or launcher files.

### Source selection and file sharing

`SAFRS_SOURCE` selects a checkout, followed by the ignored `.safrs-source`
file and then the repository's `safrs/` submodule. The launcher prints the
resolved package directory. The demo mounts only this package and the
app's required code, tests and fixtures read-only. Keep private files out
of these directories. The local Accounting playbook and user settings
are separate from Docker.

Docker must be able to bind the host paths at their original locations.
On Colima, share the following directories with the selected profile.
The default profile's automatic startup uses these shares. For an existing
VM with sharing disabled, configure the three mounts and restart the VM
when other workloads can be stopped.

- This repository's `demo/` directory, read-only
- The selected checkout's `safrs/` package directory, read-only
- `~/.local/share/safrs-example/folio/` or the chosen `FOLIO_DEMO_HOME`, writable

### Saved demo state

By default the host directory for the FastAPI example is
`~/.local/share/safrs-example/folio/5658/state/`. The Flask example uses
`5659/state/`. The state includes the SQLite database, signing key and
session store. Keep the parent and per-port directories owner-only (0700).
Use `FOLIO_DEMO_HOME` to choose another dedicated directory outside this
checkout. Never point it at private books or share it between concurrent
instances on the same port.

When `state/` is absent, the launcher checks for the old
`safrs-demo-<port>_state` volume in that Docker context. It copies a stopped
volume once through a read-only mount, checks both SQLite databases and
retains the original volume. Further writes go to the host only. Stop the
launcher before backing up or restoring the entire state directory. To
start fresh without touching an existing dataset, choose an unused port.

## Shared Folio source

This directory owns the [Folio workspace](frontend/src/folio/) and [ledger package](backend/folio/). The [local Folio host](../folio/README.md) uses those same directories through internal relative links. Keep them in this checkout when packaging or backing it up. Docker builds independently and only uses fictional fixtures. Never add a link or mount from the demo back into a private workspace.

The React entry point supplies session checks and the SAFRS transport. The local playbook host supplies its own transport and an optional dashboard comparison. Both hosts use the same React-admin provider setup, ledger views, notes, corrections, matches and exports. The Python host binds resource permissions and period features in `backend/folio_adapter.py`. Each host owns its storage, evidence checks, write authorization and transactions. The demo keeps the client predicates, audit log and fictional export label. No mode is selected from a URL or imported data.

For changes to these directories run both demo adapters below and, when working alongside Accounting, run `./verify.sh` in the sibling `folio` directory. Keep synthetic state and private data separate.

## Five-minute walkthrough

1. Choose **accountant** on the login screen and sign in. The header shows the
   active adapter. Open an outstanding invoice to compare the preview with the
   extracted fields. A review draft stays on screen if you cancel navigation.
2. On the dashboard choose **Practice reconciliation**. Compare Juniper Paper
   Studio’s €121 invoice and the proposed debit. Select the transaction, accept
   the match and mark the invoice reviewed. Open **Transactions** to see the
   linked evidence. Choose **Full year 2026** to return to the original books.
3. In **Client work**, create a child task, rename it and use the tree icon to
   move it or clear its parent. Complete it and filter by **Done**. Expand
   **How SAFRS handles tasks** to see the computed summary and last write.
4. Open **API explorer**. Try **Client ledgers** and vary the number of documents
   per period. Compare the included resources, then page through **Client
   periods**. **Audit trail** shows the completed task and review actions.
   **Activity** shows the last 30 API calls from this tab with methods, redacted
   routes, HTTP statuses and timings. It clears when you change clients or sign
   out. Authentication requests, headers, bodies and filter values stay out of it.
5. Sign in as **admin** to try **People & access**. Create a client for a
   regular user and assign an accountant. New clients start with an empty
   workspace and support tasks. Only the two sample companies include ledgers.

The practice case is one separate period per sample company, added once on
startup, including to older demo databases. It has a synthetic invoice, movement
and match suggestion. As with other reviews, the result persists across restarts.
It does not change the 17 imported periods, their balances or any source files.

To start from the bank instead, select **Reconciliation practice** in
**Documents**, open the bank movement, use **Best match**, accept the invoice
and follow its link to review it. You can reopen a review without undoing
the match. To try the other direction with a fresh suggestion, sign in for the
other sample company. In **Transactions**, select the movement and export UBL
to inspect the XML, evidence and checksum manifest.

## Data provenance

`fixtures/accounting.json.gz` was exported from the Accounting project's documented
ACME Freelance BV fictional 2026 scenario. It contains 17 period projections,
27,179 accounting records, 470 supplier projections and their detail/relationship
tables. Review comments were omitted and marks/notes reset before export.
Local filesystem paths were scrubbed. `fixtures/assets.zip` contains 463 unique
generated evidence/report assets, addressed by SHA-256. No real books, private
workspaces, Pokebot account/session databases, signing keys or credentials are
included. A second client is an independent copy with remapped primary keys,
foreign keys, supplier identifiers and stable document codes. It deliberately
uses the same fictional documents to make access isolation easy to exercise.

## Large review lists

Documents and Review queue request 125 records initially and show up to 80.
Scroll near the bottom or activate **Load more** to continue. The next requests
grow to 250 and then 500 rows. The limit applies to a single page. Automatic
loading stops when the authorized total is reached. The list holds back the last
incomplete day so entries with the same date keep their display order.

The client uses ordinary SAFRS collection pagination, with a grouped filter
for the queue. `GET /api/Period/{id}/document_summary` supplies the progress
and document types for the whole authorized result. A failed append leaves
existing rows available. Retry starts over if rows overlap or the total changes.
Search and custom filters can read all remaining pages before showing exact
matches. Transactions and Gallery need the complete result for their controls.
Suppliers loads a directory and fetches the selected profile's two relationships.

The current workspace can reuse Documents and Review queue pages for up to
30 seconds in memory. It checks the signed-in session and assignments before
reuse and clears these pages on period changes and local review updates.
Other users' edits can take up to that interval to appear when revisiting a
list. Reload to fetch fresh data immediately.

## Security model

Private accounts use Argon2 hashes and are not SAFRS resources. The session store
is reused from Pokebot source, with newly generated demo keys, short access cookies,
rotating refresh cookies, origin-specific HttpOnly/SameSite cookies, revocation and account-version
checks. Mutations require the configured Origin, client header and CSRF token.
Roles and client assignments are loaded from the server on every request.
Before a write, Folio checks the remembered session and obtains a current CSRF
token. A change of login, role or selected client stops the write. The browser
never retries a mutation automatically.

SQL predicates scope collection counts, pages, direct reads and ORM relationship
loads. Object hooks provide a further row check. Transaction guards enforce admin
operations, immutable ownership, same-client task relationships and acyclic task
hierarchies. Preview/export resolve an authorized record before reading a
hash-addressed synthetic asset. Review and completion use compare-and-swap updates.
Both adapters run the same policy and domain actions. The underlying SAFRS checkout
is not patched by the demo.

## Verification

Run the host checks from the repository root with Python 3.12.

```sh
python3.12 -B -m unittest demo.launcher_tests demo.host_tests
```

With a demo running, select the launcher's Docker context and adjust the
port to match the instance. Run this for each adapter. The tests use a
temporary synthetic database inside the web container.

```sh
docker exec -w /tmp safrs-demo-5658-web-1 python -m pytest -c /dev/null -p no:cacheprovider /app/demo/tests -q
```

The general SAFRS coverage and deep fuzz suites remain separate from this demo.

See [the verification record](docs/verification.md) for the latest backend,
coverage, deep fuzz and browser results.
