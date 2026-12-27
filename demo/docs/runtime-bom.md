# Runtime sources

- SAFRS: the launcher stages the designated local working checkout using the
  existing `stage-source.py` privacy filters and SHA-256 manifest. The build verifies
  the manifest. The console records its exact revision. No framework patch is
  included in this demo.
- Folio frontend/models/metadata: copied from the user-designated Accounting
  review app. Preserve its existing layout and canonical adapter behavior.
- `safrs-jsonapi-client`: approved materialization is `demo/vendor/safrs-jsonapi-client`,
  copied from the Accounting review app's local source materialization. Installed
  through `file:../vendor/safrs-jsonapi-client`. No floating Git/archive dependency.
  The vendor's MIT license is retained. This deliberately reproduces the designated
  existing frontend instead of refreshing to an unreviewed newer client.
- SessionStore: copied from the designated Pokebot dashboard source, without
  configuration, keys, stores, account data or team/session content.
- Python 3.12 and Node 22 build stages. Existing repository constraints pin common
  dependencies; demo additions pin Argon2 and PyMuPDF in `requirements.txt`.

React-admin components use the canonical normalized metadata and provider,
including relationship hydration and RPC `execute`. Authentication is the explicit
non-resource session exception. Explorer uses provider `execute` in raw read mode
for predefined canonical resource queries. It does not replace JSON:API parsing.
