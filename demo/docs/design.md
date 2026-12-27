# Folio multi-client SAFRS demo

## Access model

Admin can manage all demo accounts, roles, clients, assignments and accounting
data. Regular users can access only their own client data. Accountants can read,
edit, reconcile and review records only for clients assigned to them. All
decisions are enforced on the server for resources, relationships, includes,
metadata, aggregates, RPC actions and binary previews/exports.

Authentication follows Pokebot's persistent revocable sessions, Argon2 password
hashes, short access cookies, rotating refresh cookies, version invalidation and
same-origin checks. No credentials, signing keys, account/session databases or
live team data are copied from Pokebot. Add explicit CSRF protection on mutations.
Private authentication tables are not SAFRS resources.

## Canonical API

Reuse Folio's SQLAlchemy Period, Item, Detail, Document, Finding, Income, Costs,
Transaction, Supplier, Comment and MatchSuggestion resources and relationships.
Add Role, UserProfile, Client, AccountantAssignment, Task and AuditEvent resources.
Read filtered accounting projections through SAFRS, preserving filtering, sorting,
pagination, sparse fields and nested includes. Dashboard metrics belong to Period.
Review, correction, reconciliation, notes and export use jsonapi_rpc. Computed
task attributes use jsonapi_attr. Real task resources demonstrate CRUD and
relationship writes. Expose live schema and locally served API documentation.

## Exceptions

Auth login/session/logout/client switching and device revocation are auth/session
contracts. Static frontend and Swagger assets are static transport. Binary
document and archive content remain authorized RPC results. They supplement
canonical resource data instead of replacing its SQLAlchemy/SAFRS surface.

## Data and UI

Copy the Folio frontend design and workflow views, adding sign-in, client switching,
admin account/assignment controls, task CRUD and an API capability explorer.
Use only the documented fictional ACME data, exported without private paths or
reviewer notes. Seed a second synthetic client with independent identifiers and
permissions. No original books, evidence, profiles or Pokebot stores are modified.

## Verification

Test all roles, unauthenticated access, cross-client guessed IDs, collections,
counts, nested includes, relationship/RPC targets, binary content, CSRF, password
hash secrecy, refresh/revocation, admin assignment changes, create/update ownership,
optimistic review conflicts and rollback. Browser checks cover sign-in, dashboard,
client switching, review actions and admin controls using synthetic data only.

## Capability matrix

| Capability | Demonstration |
| --- | --- |
| ORM resources and read-only projections | Period, Item, Detail, Document, Finding, Income, Costs, Transaction, Supplier |
| Standard CRUD and relationship writes | Task, Client, AccountantAssignment, public profile updates |
| Nested includes and relationship pagination | Document/Period/Supplier relationships, Task children and parent |
| Filtering, sorting, pagination, sparse fields, counts | Interactive explorer queries and the dashboard’s filtered invoice labels |
| Relationship writes | Choose or clear a task parent using JSON:API linkage |
| Reconciliation | Practice period with a proposed debit, evidence acceptance and versioned review |
| Request inspection | Redacted activity in the current tab and raw explorer responses in the active scope |
| Computed JSON:API attributes | Task.summary |
| Instance and class RPCs | Review, correct, comment, preview, notes, reconcile, UBL export, complete, provision |
| Live schema and documentation | Active adapter OpenAPI/Swagger and local Swagger UI |
| Request transactions and optimistic updates | Review annotations, correction/note drafts and completion |
| Authentication and authorization integration | Session/CSRF middleware, SQL scopes, row hooks and write guards |
| Client metadata and relationship labels | Generated admin.yaml and vendored canonical client |

The demo uses SQLite. PostgreSQL-specific behavior, every optional SAFRS extension,
and external tax/bookkeeping execution are outside this accounting demonstration.

Application integration uses strict JSON:API mode. Pagination retains SAFRS's
established safe fallback/clamping behavior for malformed numeric pages. The
finite authorization scan budget is 60,000 candidates for the known two-client
synthetic dataset; SQL scopes and object checks are both retained. Flask's model
POST transport permission is needed by declared POST RPCs. The app rejects
collection and relationship writes on Item/Period and direct UserProfile creates
in middleware and `_s_post`, and removes those unavailable creates from the public
schema. Regression tests exercise those denials on both adapters.
