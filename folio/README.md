# Folio · Belgian accounting review

Open the [dashboard](http://127.0.0.1:5173/) for the period overview. Use the [review queue](http://127.0.0.1:5173/?view=queue) to compare an extraction with its source. Use the [gallery](http://127.0.0.1:5173/?view=gallery) to browse images and PDFs. These links open the synthetic workspace while its server is running.

## Source and settings

The local Folio host lives in `safrs-example/folio`. An Accounting installation can link its `review-app` directory here. The [workspace](frontend/src/folio/) and [ledger](backend/folio/) are internal links to the [standalone synthetic demo](../demo/README.md). Both hosts use the same review code. The local host adds playbook loading, profile saves and Komptine. The Docker host has separate authenticated sample companies, practice data, tasks and an API explorer.

Keep the Accounting installation, source documents, company settings, reports and databases outside this repository. The local host imports code from the configured playbook. Use trusted checkouts and review changes before opening private data.

Create a user-only file at `~/.config/folio/paths.json` with the paths for this machine. Only the private launcher needs the second entry.

```json
{
  "accounting_root": "/path/to/Accounting",
  "private_workspace": "/path/to/external-review/output/.private"
}
```

Set `FOLIO_CONFIG` to use another file outside this checkout. `FOLIO_ACCOUNTING_ROOT` and `FOLIO_PRIVATE_WORKSPACE` override the corresponding settings. The Accounting root must contain the installed scripts and the private workspace must be an existing direct path. There is no need to link a data directory into Folio.

## Start

From this directory, run the following once with Bash, Git, Python 3.12, Node.js 22.12+ and npm installed. Installation downloads pinned dependencies. Runtime uses localhost only. Restart after editing shared sources. The launcher rebuilds the frontend when the sources change.

```sh
./setup.sh
(cd frontend && npm run build)
./run.sh demo
```

The demo uses the newest completed full-year 2026 ACME advice in the configured Accounting root’s `.demo-acme-*` workspaces. To generate one, follow the ACME instructions in the Accounting guide and run `.venv/bin/python scripts/acme_review.py` from Accounting. Stop with Control-C. Restart after a new accounting run.

For confidential review on macOS, double-click **Review private.command** or run `./run.sh private`. The launcher reads the external workspace selected by `private_workspace`. It opens the local browser with a new access key, held in tab session storage. Use the tab opened by the launcher. Close the tab and stop the process when done. Avoid browser extensions, shared browser sessions and synced profiles for confidential work. Keep the server on loopback. Demo and private use ports 5173 and 5174 respectively. Override with REVIEW_PORT if needed.

## Review a run

Open **Review** in the header to choose **Review queue**, **Findings** or **Reports**. In **Documents**, switch between **List** and **Gallery**. Gallery bookmarks still work.

- Select an annual, quarterly or monthly run. The app loads the latest complete run for each period on startup. A run can include evidence through a later reporting cutoff. Documents and Gallery initially show the selected month or quarter and undated records. **Include other dates** shows all retained evidence.
- **Review queue** shows source records explicitly referenced by findings. **Findings** shows the issue, supporting evidence and note editor together. Switch between documents with the selector or arrows above the preview. The controls below the preview move between pages within one PDF. A separate message identifies actions without linked evidence. **Documents** includes bank and ledger rows. Use search, type and status filters to narrow the list.
- [Income](http://127.0.0.1:5173/?view=income) groups customer invoices and issued credit notes. [Costs](http://127.0.0.1:5173/?view=costs) groups supplier invoices, receipts, supplier credits and refunds. Both include unpaid items. Both open in List view with details. Choose Gallery for image and PDF thumbnails. Bank and ledger entries remain under Documents.
- **Gallery** includes image and PDF source records and generated PDFs. Green badges distinguish settled documents, payment allocations and evidence-only matches. Amber flags possible matches and partial payments. Red signals open or missing support. Review marks do not confirm payment. Previews open at the recorded page. Use left and right arrows to switch documents, the page controls for a PDF, Escape to close, or **Open review** for the selected item. Multiple records on one page can share the same thumbnail. Nonvisual sources remain available as extracted records.
- **Reports** includes available advice, missing documents, invoice aging, tax drafts and assessments. Text appears as plain text. Review source fields against original evidence. The viewer shows recorded extractions, which may differ from later accounting adjustments.
- Save a note, flag for follow-up, mark reviewed or reopen. These actions change only the local review state for that item and run. A new run starts a separate review. Use the playbook workflows in Accounting for corrections. No filings, payments or changes to the books are made here.

## Komptine comparisons

Run `./run.sh komptine` from this folder to open a separate fictional workspace at [127.0.0.1:5175](http://127.0.0.1:5175/). This requires the pinned installation in the Accounting Komptine guide. Each launch creates new November, Q4 and annual reviews. Select a period and expand **Review comparison** on the dashboard.

For company reviews, generate a comparison in Accounting and restart Folio. The dashboard reads only the selected run's summary. Open a proposed document or payment to check the source. Draft downloads are available when explicitly generated and verified. Missing figures stay unavailable. A missing comparison hides the panel. CODA duplicates, withheld statements and empty statements do not contribute additional movements.

## Reconciling payments

- **Transactions** shows Bank and Visa rows. Choose **Needs attention** to find missing support, possible matches, owner transfers and missing statements. Open a movement to inspect linked findings or expand **Linked transactions and statements**. The annual view covers links that cross months. A bank settlement and its individual card purchases overlap.
- **Bank match** in a receipt or invoice viewer shows allocations and possible payments, including the source, dates, amount and comparison reason. A matching OCR amount may be a line item. Compare the original first.
- **Correct fields** saves document date, gross amount, currency, issuer or invoice number for the next run. Use the same control to clear a saved correction. The app preserves the original and the published report. Rerun the accounting review and restart Folio to see updated findings.
- **Findings** shows open tasks. A group can include several checks. Select a record to see the specific issue and supporting document. Open related supplier profiles or expand the transaction lists to inspect payments. Possible transactions are shown separately. Profile notes in groups target the selected record. Review marks cover the group. Recently closed and upcoming checks stay in the missing-documents report. Marking something reviewed records review progress only. Supplying the missing evidence or correcting the underlying reading lets the playbook recheck it.

## Profile notes

Open **Profile notes** in the top bar or **Add profile note** in a document or finding. Add company-wide context, select a stable record code, match text in a bank description, or target transfers with registered owner accounts. Save, edit or archive a note and run the playbook again. Reopen Folio to see the evaluation for the selected period. A changed note stays pending until the next run. Finding codes are period-specific. Matching is literal and case-insensitive for bank descriptions.

Profile notes live beside the company configuration in `company/review-notes.sqlite`. Include this confidential file when backing up the profile. The playbook writes the result for each note version to `state/<run>.notes.json`. Matching notes appear in advice and on applicable findings. Free text never changes balances, marks an invoice paid or overrides tax treatment. Ordinary review notes and flags remain local to the selected run.

## Reading the dashboard

The dashboard uses the selected run and shows amounts in EUR. Income uses the mapped sales ledger, with eligible net customer invoices as a fallback. Costs covers eligible supplier invoices and receipts excluding VAT, adjusted for supplier credits and refunds. The profit calculation uses all expenses from the balanced ledger close, including payroll and bank fees. Other income appears separately. Missing results are shown as unavailable.

For incomplete runs, the evidence panel lists gross readings separately from financial results. These are review aids and can include disputed or duplicate costs. Folio leaves unmatched payment status unknown when there are no bank or ledger entries.

The playbook and app use the same issuer checks for supported invoice tables. The company name, registration, payee, signed quantities, unit rates and totals must agree. Confirmed copies remain in Documents and are hidden from Income and Costs. Matching versions count once and disputed totals stay out of income pending review. Historical app views can reflect newer recognition rules and corrections retained at the run date. Previously generated reports are unchanged until the playbook is rerun.

Net VAT is the signed net of the period's VAT journal postings before payments. The annual corporate tax estimate comes from the playbook's calculated results or confirmed scenario, before advances. For a month or quarter matching the full calendar year's ledger, Folio allocates annual tax in proportion to pre-tax profit. This uses full-year information and is only an indicative allocation.

Outstanding amounts include VAT and reflect remaining balances at the earlier of period end and reporting cutoff. They include unpaid invoices from earlier periods retained by the run. Select an invoice to open the corresponding document.

## Implementation and checks

The FastAPI process serves the built React-admin app, SAFRS JSON:API and model-generated admin YAML on one origin. See [runtime details](runtime-bom.md). The accounting database opens read-only. Source previews check the stored SHA-256, including for members of ZIP files. Generated PDF reports come from the selected output directory. PyMuPDF renders JPEG previews and thumbnails in memory. An unavailable preview can indicate a missing, changed or unreadable source.

Private mode creates `state/folio.sqlite` under the external evidence root. This separate SQLite database stores the review projection and annotations. The playbook skips the state directory during ingestion. Each launch refreshes derived tables from completed runs in a transaction, preserves notes by run and item, and imports legacy marks from `output/.private/state/web-review.sqlite` if present. The demo keeps its projection in memory and its annotations in its own `state/web-review.sqlite`.

The private app database contains unencrypted confidential text, amounts and review notes. Restrict access to the share, run only one writer, and stop Folio before copying the database for backup or disconnecting the share. A stale save is rejected. Reload before editing again.

Run `(cd frontend && npx playwright install chromium)` once for browser tests, then `./verify.sh`. This builds the client, exercises the API with a temporary private fixture and runs Chromium against a separate disposable workspace on port 15174.

### Transaction reconciliation

In Transactions, filter by Bank or Visa and select Unaccounted, Check match or Invoice matched. Remove the active filter above the list to clear it. Needs attention also includes unclassified owner transfers, partial matches and missing statements. A checkmark means the movement has matching invoice evidence or a full invoice allocation. Open Document references to distinguish an evidence-only link from an allocated amount. An invoice may still have an outstanding balance. Open a row for its statement reference and linked records. A possible match uses the document date and amount, including the original currency and signed amount on a foreign Visa charge. Confirm the payee and exchange evidence before recording payment.

### Suppliers

Select a period and open **Suppliers**. Search by supplier name or a built-in alias. Select an invoice, supporting document or bank movement to inspect the original and its evidence. **Back to list** keeps the selected supplier. A debit with an identical payee can appear without support. Only the match status confirms a link.

Use **Edit supplier profile** to save a review note or one exact alternate issuer spelling per alias. On the next playbook run, notes appear on related findings and unambiguous aliases group records under the selected supplier. Manual corrections take precedence. Archive an incorrect alias and rerun to remove its effect.

In **Transactions**, open **Filters** beside search to select a source, reconciliation type, review status, dates and amounts. Selecting a specific reconciliation type clears **Needs attention**. Search stays active while filtering and accepts supplier names or statement descriptions. The Supplier column distinguishes possible links and payee suggestions.

Both date and amount limits are inclusive. Leave a field empty for no limit. For payments between €25 and €100, enter **−100** as the minimum and **−25** as the maximum. Both decimal points and commas work. The **Apply filters** button shows the matching count. Cancel or Escape discards changes. Remove an individual filter above the list or choose **Clear filters** to keep only your search. Changing the reporting period resets filters.

For an **Unaccounted** movement, open **Document details → Best match**. Up to five same-run documents are ranked by reference, supplier or customer name, amount and date. The comparison uses the payable total when available and checks foreign Visa purchases in their original currency. For foreign Visa charges, a similar converted amount alone cannot qualify an unrelated invoice. Nearby receipt photos and scans within 14 days can appear as weak matches even if the total is unreadable. A won amount found in the document text is a clue to verify. Single clues appear below stronger evidence. Select a row to compare the original or extracted text. Only Accept match links an eligible document as evidence. Previewing never changes the transaction.

Use the **Withholding tax settlement** filter to review matched bedrijfsvoorheffing payments. The bank detail links to the notice, including when it was issued in a previous period. The notice shows the settlement date and links back to a debit when the selected period includes it.

Use the dashboard bank fee subtotal to open the period's **Bank fees** filter. Charge details show the fee type and any related transfer. A suggested transfer is identified as such. Fees are already part of bank cash flow. The report shows a separate expense subtotal to compare with the ledger. **Social contributions** includes recognized Acerta fund debits and refunds. Search for NMBS in Transactions and select **Receipt matched** or **Check match** to inspect ticket evidence.

### Comments and transaction exports

Open **Comments** below a transaction or document title to add dated context. The app stores comments against the stable source record code in the local review database. The same record shares its thread across periods and reruns. Replacing a source with a different file can change its code. Use **Profile notes** for instructions to evaluate on the next playbook run. Exports omit comments and review notes.

The supplier directory excludes invoice headings, PDF notices and missing identities. A labelled seller or a unique company name in the header can recover an issuer. A possible document match alone does not establish a transaction’s supplier. An identical debit payee can still suggest one. A dash means no supplier was established.

In **Transactions**, tick individual rows or **Select all filtered**, then choose **Export UBL**. Changing filters clears the selection. The ZIP contains one [UBL 2.1](https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.html) RemittanceAdvice per selected payment, original supporting files deduplicated by hash, and a manifest with signed amounts in minor units. Only confirmed documents appear as XML references. The manifest lists tentative evidence separately under possible_unconfirmed. Review these files before sharing. A payment alone cannot establish invoice totals or VAT. The XML describes payment activity and is unsuitable for submission as a Peppol invoice.

**Include full statements** also packages original statement files, which may contain unrelated movements. Keep the download confidential. A changed or unavailable original stops the export. Select at most 1,000 movements and 64 MiB of unique source documents per download.

The SAFRS Item.comments relationship links to Comment by stable code. Item.add_comment appends a timestamped entry for the selected item. Period.export_ubl checks each selected ID against the period before generating the archive.

### Accept a bank match

In **Gallery**, open a receipt or invoice. For possible and unaccounted matches, **Bank match** appears beside the preview or below it on narrow screens. When no suggestion exists, the panel opens transaction search automatically. Select a proposed bank or Visa movement, or use **Search other bank and Visa transactions** to find open movements in this period. Check the merchant, signed amount and date before choosing **Accept match**. The app updates the evidence links immediately and saves the one-to-one choice in the company profile. The next playbook review rechecks the support finding. Allocations, duplicate checks and protected payments take precedence. Accepting evidence does not settle the invoice in the ledger or verify its VAT.

Priority Pass visit receipts use the visit date for Visa comparisons. The comparison also shows the date charged. Repeated exports with identical visit details share one retained receipt. Earlier report files stay unchanged.

Use browser Back and Forward to revisit sections, filtered lists, records and gallery previews. Search text and filter values stay in the current tab’s memory.

### Recurring supplier evidence

Company-specific supplier rules are kept in the private workspace under `company/supplier-profiles.json`. A subscription profile identifies an issuer and invoice reference prefix, reads the labelled issue date, and checks card merchant, amount and timing. A payment receipt with the same invoice number, issuer, amount and currency accompanies the invoice. Retain the profile with workspace backups.

The DIGI supplier profile links a full service month on a usage annex to the following billing month named in a unique DIGI debit. Paid shows the bank amount on both documents. Only the main invoice can substantiate the total. If it is missing, download it from MyDIGI and add it to the input folder. A conflicting total requires review. Identical invoice re-exports count once.
