# Folio runtime

Adapted from the SAFRS playbook starter. See setup.sh, backend/requirements.txt and frontend/package-lock.json for installation details.

| Layer | Source |
| --- | --- |
| Python | Python 3.12, FastAPI, SQLAlchemy, SQLite, PyMuPDF |
| SAFRS | thomaxxl/safrs at 495974a5fe9b3fcd23f24c7f11883537ce9f7e2c with the playbook's backend/safrs-fastapi.patch |
| Client | thomaxxl/safrs-jsonapi-client at 2c478a419dd67b6c7eb6dda21be0622debef6050 with [the client autoload patch](frontend/safrs-jsonapi-client.patch) |
| Browser | React 19, React-admin 5, MUI 7, TypeScript, Vite 7 and Playwright |

Period.items links to Item.period. Item.documents and Item.findings share a link table derived from action references. Detail.item uses the item ID for on-demand body and field reads. SQLAlchemy uses a dedicated SQLite file in private mode and an in-memory projection in demo mode. The middleware permits reads and six POST actions, Item.annotate, Item.correct, Item.add_comment, Item.accept_match, Period.store_note and Period.export_ubl. All exposed collections are read-only.

The client normalizes /ui/admin/admin.yaml at startup. reference/admin.yaml is a test snapshot. React-admin uses the SAFRS data provider for list, getOne and execute calls. Item.preview is a GET RPC returning a JPEG encoded in meta.result with a page count. This keeps local access headers on image requests without putting keys into image URLs. No active PDF, markup or remote document link is embedded.

Period.metrics holds a JSON summary in integer EUR cents. GET /api/Income and /api/Costs expose read-only projections of Item. Their IDs match Item IDs, so reviewing an invoice uses the same note, status and version in every view. GET /api/Period/{id}/income and /api/Period/{id}/costs list retained trade records. Follow /api/Income/{id}/document or /api/Costs/{id}/document to the underlying Document, and /period for the parent period. Accounting source kinds such as sales_invoice and purchase_invoice remain unchanged.

## Supplier and review API

Supplier represents a supplier within one published period. Its ID is derived from the period label and normalized supplier name. A renamed or merged supplier receives a new ID. Supplier.period and Period.suppliers connect each directory to its run. Supplier.documents includes supporting documents, Supplier.costs restricts these to the Costs projection and Supplier.transactions includes bank and card entries. Item.suppliers and Costs.suppliers provide reverse links. A payment link alone does not establish reconciliation.

The directory uses a sparse paged Supplier list with `filter[period_id]`. It loads only the selected supplier’s documents and transactions via the provider on `Supplier/{id}/documents` and `Supplier/{id}/transactions`. Transactions request `include=suppliers` on Transaction. The API also supports `GET /api/Period/{id}/suppliers` and `GET /api/Supplier/{id}/{relationship}`. The former lowercase directory endpoint has been removed.

The provider uses `execute` for all operations. Period.profile_notes evaluates the current workspace note versions against the selected run’s results. Item.correction compares the saved correction with the version applied in the snapshot. These GET methods combine current profile data with run-specific state. The POST methods receive `meta.args.note` for Period.store_note, `meta.args.edit` for Item.correct and individual mark, note and version arguments for Item.annotate. Stale profile writes return 409. No profile contents are copied into a writable SAFRS collection.

FastAPI serves the health probe, OpenAPI, generated admin schema and static UI. SAFRS generates the application API under `/api`. The client is installed from `file:../../demo/vendor/safrs-jsonapi-client` by setup.sh.

## Transaction API

`GET /api/Transaction?filter[period_id]=1&include=suppliers` lists bank and Visa movements. The example uses period ID 1. Use `filter[kind]=bank` or `filter[kind]=visa` to select one source. Both Period.transactions and Supplier.transactions return Transaction resources. Transaction.item shares its ID and review status with the underlying Item. Annotations still use Item.annotate.

`GET /api/Transaction/{id}?include=documents,candidates,linked_movements` loads the evidence for one movement. Transaction.documents links allocated invoices, receipts, matched evidence and recognized tax settlements. Transaction.candidates contains possible matches only. Document.transactions and Document.candidate_transactions provide the corresponding reverse links. Transaction.linked_movements returns Items for related transfers, fees and statements. The snapshot resolves all links within the same published run. Detail retains the matching rationale and allocation amounts. Evidence alone does not establish a full allocation.

## Documents and findings

Document and Finding are read-only SQLAlchemy projections of the published Item rows. Their IDs, review marks and versions are shared with Item. Period.documents and Period.findings select one run. Document includes source records such as bank and Visa rows because a check can cite these directly. Generated reports remain separate. Supplier.documents, Transaction.documents, Transaction.candidates, Income.document and Costs.document return Document resources.

Use `GET /api/Document/{id}?include=findings,suppliers,transactions,candidate_transactions` to review one record. For a grouped check use `GET /api/Finding/{id}?include=documents,suppliers,transactions,candidate_transactions`. The client orders included evidence according to the published review task and loads the selected preview on demand. Findings without linked records remain visible.

Finding.suppliers follows the supplier links on cited records. Finding.transactions includes directly cited movements and payments matched to cited documents. Finding.candidate_transactions excludes movements already present in Finding.transactions. The reverse relationships are Supplier.findings, Transaction.findings and Transaction.candidate_findings. A directly cited movement can still need supporting evidence.

## Shared review contracts

The frontend uses the same `folio/provider.ts` in both hosts. Accounting injects its key-bearing local transport and the Docker demo injects its session-aware transport. Both hosts use the vendored client from `demo/vendor/safrs-jsonapi-client`. The demo watches the mounted client source and the selected SAFRS package. The local host keeps the backend version above.

`Period.document_summary` is a read-only RPC for full progress and type counts during incremental loads. The document list respects the selected dates and the queue uses all rows with related findings. The provider requests rows from Document and applies the grouped period and related filter for the queue. The local mode always requests fresh pages on reentry. Only the authenticated host reuses list pages after a session and assignment check.

`Item.accept_match` returns the document ID, review version and match status plus the movement ID and state. The local mark version stays independent of the company match decision. The demo increments the document version on a match. Both update the two visible records and retain unsaved notes. `Item.comments` joins by stable code within the workspace. The demo also filters Comment by client. The local dashboard requests the comparison only for the selected run and fetches its visible document and movement codes from Document.

## Request scope

The provider sets `autoIncludeToOne: false`. Generated to-one metadata also sets `disable_autoload: true` so clients honoring the original metadata flag can skip duplicate parent records. Transaction lists request only suppliers. Document and Finding lists request no included records. Detail panels request the evidence and relationships they display. The vendored sources already include the client patch. Setup builds them directly.

## Destination suggestions

The review snapshot populates the read-only MatchSuggestion resource for unsupported bank and Visa rows. Transaction.suggestions is separate from Transaction.documents and Transaction.candidates. The Best match tab requests `/api/MatchSuggestion?filter[transaction_id]={id}&sort=rank&include=document` on demand. Ranking uses only the selected run and leaves the accounting database unchanged. Gallery status uses the projected state and bank_status fields without per-tile relationship queries.
