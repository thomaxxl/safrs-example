# Runtime sources

- SAFRS comes from a read-only bind of the selected checkout's `safrs/` package.
  The launcher prints the host path. The Python image contains its dependencies.
- Folio's shared UI and ledger are in `demo/frontend/src/folio` and
  `demo/backend/folio`. Both app hosts read those files.
- Vite uses the mounted TypeScript in `demo/vendor/safrs-jsonapi-client/src`.
  npm dependencies come from the checked-in manifests and locks.
- The API mounts the synthetic fixtures read-only. Only the API has access to
  the writable per-port state. The Vite watcher writes to a separate host
  directory served read-only by the API.
- SessionStore: copied from the designated Pokebot dashboard source, without
  configuration, keys, stores, account data or team/session content.
- Python 3.12 and Node 22 build stages. Existing repository constraints pin common
  dependencies; demo additions pin Argon2 and PyMuPDF in `requirements.txt`.

React-admin components use the canonical normalized metadata and provider,
including relationship hydration and RPC `execute`. Authentication is the explicit
non-resource session exception. Explorer uses provider `execute` in raw read mode
for predefined canonical resource queries. It does not replace JSON:API parsing.
