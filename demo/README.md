# Folio accounting demo

From the repository root:

```sh
./run.sh demo
./run.sh demo --backend flask --port 5659
```

Open the exact address printed by the launcher, normally
http://127.0.0.1:5658. The service binds to loopback. `Ctrl+C` stops the server;
its Docker volume retains accounts, assignments and review work. Flask and
FastAPI expose the same models and workflows. Different ports have separate
state volumes. A second launcher for an active port exits without stopping the
running demo. Do not expose these public demo accounts to the Internet.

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

## Shared Folio source

This directory owns the [Folio workspace](frontend/src/folio/) and [ledger package](backend/folio/). The [local Folio host](../folio/README.md) uses those same directories through internal relative links. Keep them in this checkout when packaging or backing it up. Docker builds independently and only uses fictional fixtures. Never add a link or mount from the demo back into a private workspace.

The React entry point supplies session checks and the SAFRS transport. The local playbook host supplies its own transport and an optional dashboard comparison. Both hosts use the same React-admin provider setup, ledger views, notes, corrections, matches and exports. The Python host binds resource permissions and period features in `backend/folio_adapter.py`. Each host owns its storage, evidence checks, write authorization and transactions. The demo keeps the client predicates, audit log and fictional export label. No mode is selected from a URL or imported data.

For changes to these directories run both demo adapters below and, when working alongside Accounting, run `./verify.sh` in the sibling `folio` directory. Keep source changes separate from sample volumes and private data.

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
startup, including to older demo volumes. It has a synthetic invoice, movement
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

The synthetic tests in `tests/` include large pages, summary authorization,
queue ordering, supplier relationships and sparse includes. Run them in the
built image once with `DEMO_BACKEND=fastapi` and once with `DEMO_BACKEND=flask`.
Override the image's Compose project label so an active demo launcher cannot
mistake the test container exiting for its own server stopping.

```sh
docker run --rm --label com.docker.compose.project=folio-demo-tests --tmpfs /state:uid=10001,gid=10001,mode=0700 \
  -e DEMO_BACKEND=fastapi safrs-accounting-demo:local \
  python -m pytest -c /dev/null /app/demo/tests -q
```

The general SAFRS coverage and deep fuzz suites remain separate from this demo.

See [the verification record](docs/verification.md) for the latest backend,
coverage, deep fuzz and browser results.
