# Integration test support

The Python modules in this directory are test fixtures maintained by this suite.
The app, model and verifier compatibility modules were moved from SAFRS commit
d7c049f so current SAFRS checkouts can remove development scripts without
breaking these integration regressions. Staging copies missing fixtures to
the container checkout's tmp directory, preserving existing tracked helpers.

The Northwind SQLite fixture is exported only at its exact tracked path and
reviewed SHA-256 checksum in stage-source.py. All other database files remain
excluded. Modified or symlinked copies of that fixture are rejected.
