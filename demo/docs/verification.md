# Verification record — 2026-12-26

This follow-up covered the accounting demo only. No fuzz tests were run.
Docker staged SAFRS `731e3102f31002be2296f1d158e47eb8628aed8f` with the same
package manifest as on December 24. The build checked the package hashes,
import location, dependencies, TypeScript and production bundle.
The isolated demo suite passed on FastAPI and Flask with 72 tests each.
Both runs reported the existing Starlette TestClient and WSGI deprecations.
See `results/4812/{source,build,fastapi,flask}.log` for local evidence.

## Manual reconciliation and review

Browser checks used disposable, independent SQLite state for each adapter.
The exercise uses only the synthetic invoice and debit for PRACTICE-42.

- As the assigned accountant, open **Practice reconciliation**, enter a note,
  select the proposed debit, accept, then mark the invoice reviewed. Both
  actions returned 200 and the draft survived the match. The reviewed invoice,
  note and link were visible in a second tab.
- As the regular Sandbox owner, open **Documents** in **Reconciliation practice**.
  From the bank debit choose **Best match**, accept and follow the invoice link.
  The previous build sent a stale invoice version and got 409 on immediate
  review. The demo now updates the matched invoice version and bank state
  together. Review succeeded without reloading. Separate notes on the bank
  and invoice and the **2 of 2 reviewed** count survived a full reload.
- Draft comments disabled status changes. Posting restored the controls.
  Reopening a review, flagging, removing the flag and marking reviewed again
  preserved the match. The API explorer showed scoped audit entries.
- The matched debit export returned 200 through both browsers. Automated
  checks inspected the ZIP, XML amount, manifest, evidence hashes, candidate
  and matched references, missing source rejection and cross-client denial.
  Completion of the browser file save was not independently verified.

## Idle sessions

Before the fix, the first export after a long idle period returned 403 on both
adapters. The UI now refreshes the session before a write, checks the same
device, user, role and selected client, then submits once. An expired access
cookie by itself cannot authorize a write. The browser test shortened the
access cookie lifetime to eight seconds in disposable containers only.
For both adapters the logs show a refresh-only session check followed by one
successful match, review and export respectively. Switching scope in another
tab stopped the old tab from exporting again. See the sanitized records in
`results/merged/4812-flask-idle.log` and `results/merged/4812-fastapi-idle.log`.

## Relationship pagination follow-up

With the pagination patch applied, the ACME accountant opened **API explorer
→ Client periods** in each demo. The following request reproduces the original
difference on unpatched SAFRS.

```http
GET /api/Client/acme/periods?sort=id&page[limit]=3&page[offset]=0&fields[Period]=company,label,cutoff
```

| Strict mode | Flask count / total | FastAPI count / total |
| --- | --- | --- |
| Before the fix | 3 / 3 | 18 / 18 |
| After the fix, all six pages | 18 / 18 | 18 / 18 |

Both adapters served IDs 1–17 and 101 exactly once in the same order. The
explorer showed **3 of 18** on every page and disabled Next on page six.
The server uses the same filtered, authorized membership for totals and
links. Legacy Flask preserves page-length metadata for ordinary list
relationships. The explorer falls back to page length when older servers
report totals inconsistent with the pagination links.

The running demos used the patched working tree at `731e310` with package
manifest `83667fc948020f17882be76e5133da76c2ab19fdada76a476dc41e04f6232330`.
The same SAFRS patch is recorded in `9b17355` on top of `b58b15c`.
The regression `test_explorer_relationship_and_nested_pages` checks both
metadata fields against the 18 authorized periods and retains its pagination,
sparse fieldset and nested include assertions.

Both demo suites passed with 72 tests each, including the ACME regression.
See `results/4826/flask.log` and `results/4827/fastapi.log`. Both ran in
isolated containers using the same image, with matching code and fixture
hashes verified against the two running services.

The full seven-group run on `9b17355` had 2,329 passes and eight Flask-only
Swagger skips on FastAPI. All 867 checkout cases were accounted for. Combined
coverage was 97.10% of lines and 92.79% of branches. See `results/4825/suite.log`.
On the patched older checkout, the count tests passed but 11 unrelated app
tests for PRs #205–207 failed because that checkout predates their merge.
See `results/4824/suite.log`. Neither run invoked the separate fuzz suite.

# Verification record — 2026-12-24

The demo uses SAFRS source revision `731e3102f31002be2296f1d158e47eb8628aed8f`
with package manifest
`a17b44a2fa56b51aabc5d8df948a18f1bd97a9be5c0a140af0992f29e6f2f716`.
The staged source manifest and imported package path are verified by the Docker
build. Demo changes do not modify the SAFRS implementation.

## Automated checks

| Check | Result | Local evidence |
| --- | --- | --- |
| Demo, FastAPI | 63 passed | `results/4730/fastapi.log` |
| Demo, Flask | 63 passed | `results/4730/flask.log` |
| Frontend/vendor build and Python dependency check | Passed | `results/4730/build.log` |
| Host launcher lifecycle | 3 passed; duplicate launch preserved active server | `results/4728/launcher.log`, `duplicate.log` |
| Full SAFRS suite, both adapters plus core/performance/LogicBank | 2,262 passed, 8 expected Flask-only Swagger skips, 4 subtests passed | `results/4613/suite.log` |
| Aggregate SAFRS coverage | 8,788/9,058 lines (97.02%); 3,415/3,692 branches (92.50%) | `results/coverage/latest/summary.json` |
| Separate deep fuzz suite | 41 passed in 22m34s | `results/4612/suite.log` |

Executor terminal receipts, exact command arguments, exit status, timeout state
and retained artifact hashes were independently checked. Run evidence is retained
locally under the ignored `results/` directory.

Demo endpoint checks use isolated temporary SQLite state and actual Flask or
FastAPI HTTP handling. They cover all three roles, assignment revocation,
collections/counts, guessed IDs, relationships/nested includes, cross-client
mutation rollback, preview/export ownership, optimistic conflicts, cookie
rotation/revocation, CSRF/Origin rejection, hidden account storage and admin
lifecycle constraints. Compatibility checks include old-volume initialization,
legacy-cookie migration, per-origin cookie separation, malformed client-switch
JSON, exact resource/instance schema coverage and canonical documentation aliases.

The deep fuzz campaign exercised malformed query inputs, pagination, nested
includes/documents, serialization, backend parity and transactions. Each adapter
completed 1,000 stateful sequences with a 30-step budget. The invalid-relationship
rollback property completed 10,000 passing generated examples per adapter.
Application startup is reused for this property; every example checks the seeded
baseline and unchanged record/relationship state, including collection-wide ranks.
Stateful sequences retain fresh application isolation.

## Findings

No new SAFRS assertion failures occurred in the completed deep campaign. A separate
strict content-negotiation probe reproduced inconsistent zero-quality handling:
`q=0` returns 406, whereas equivalent `q=0.0` and `q=0.000` return 200 on both
adapters. Its four failing assertions and two passing controls are documented in
[the bug reproduction](../../bug-repros/README.md). No framework fix or expected
failure marker was added.

Demo review found and fixed malformed client-switch JSON returning 500, duplicate
launcher cleanup interfering with an existing server, stale client selectors after
administration changes, unavailable workspace retry after failed switching,
shared-port cookie collisions and incomplete Flask resource documentation.
Security checks remain active in the generated and custom endpoints.

The demo uses fictional imported snapshots and persistent review drafts. External
Accounting playbook execution, real payments, filing and optional database-specific
SAFRS extensions are outside this demonstration.

## Browser and runtime checks

Both adapters were restarted with their existing state volumes and passed their
container health checks. In the same browser, FastAPI retained the assigned
accountant session while Flask used an administrator session independently. The
completed synthetic client task survived the restart. An assigned accountant
opened an invoice preview and marked it reviewed. Swagger “Try it out” returned
HTTP 200 JSON:API collection responses on both adapters through the canonical
same-origin documentation, with the expected security response headers.

These are local working-tree changes; this implementation has not been committed
or published by this verification run.
