"""Private, local dashboard sign-ins. Independent of the collector and team databases."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
import hashlib
import hmac
import os
import secrets
from pathlib import Path
import sqlite3
import stat
from time import time


@dataclass(frozen=True)
class Session:
    device: str
    user_id: str | None = None
    version: int = 0
    tenant_id: str | None = None
    cookies: tuple[str, str] | None = field(default=None, repr=False)


ACCESS_SECONDS = 15 * 60
REMEMBER_SECONDS = 180 * 86400
RENEW_BEFORE = 120
GRACE_SECONDS = 60


class SessionStore:
    def __init__(self, data_dir: Path, key: bytes, scope: bytes, multiuser: bool) -> None:
        self.key = key
        self.scope = scope
        self.multiuser = multiuser
        directory = data_dir / "auth"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError(f"Dashboard auth directory must be private and owner-only: {directory}")

        path = directory / "sessions.sqlite3"
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
                raise PermissionError(f"Invalid dashboard session database: {path}")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)

        # Only startup creates the file. Do not silently replace a lost store during a request.
        self._uri = path.absolute().as_uri() + "?mode=rw"
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (digest BLOB PRIMARY KEY, expires_at REAL NOT NULL)")
            # Original tables are read only for migration of still-valid cookies.
            db.execute("CREATE TABLE IF NOT EXISTS android_sessions (digest BLOB PRIMARY KEY, refreshed_at REAL NOT NULL)")
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (time(),))

            db.execute("CREATE TABLE IF NOT EXISTS account_sessions (digest BLOB PRIMARY KEY, "
                       "expires_at REAL NOT NULL, user_id TEXT NOT NULL, version INTEGER NOT NULL, tenant_id TEXT)")

            db.execute("DELETE FROM account_sessions WHERE expires_at <= ?", (time(),))
            db.executescript("""
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY, owner BLOB NOT NULL, label TEXT NOT NULL,
                    user_id TEXT, version INTEGER NOT NULL, tenant_id TEXT,
                    access BLOB UNIQUE NOT NULL, access_until REAL NOT NULL,
                    refresh BLOB UNIQUE NOT NULL, idle_until REAL NOT NULL,
                    nonce BLOB NOT NULL, pending BLOB
                );
                CREATE TABLE IF NOT EXISTS spent (
                    digest BLOB PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                    grace_until REAL, legacy INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS spent_device ON spent(device);
                CREATE INDEX IF NOT EXISTS spent_expiry ON spent(grace_until);
            """)
            db.execute("DELETE FROM devices WHERE idle_until <= ?", (time(),))

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # Each operation owns its connection. HTTP handlers and streams can run in
        # different threads or API processes and observe committed logouts immediately.
        with closing(sqlite3.connect(self._uri, uri=True, timeout=2)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.row_factory = sqlite3.Row
            with db:
                yield db

    @staticmethod
    def _remove(db: sqlite3.Connection, digest: bytes) -> None:
        db.execute("DELETE FROM sessions WHERE digest = ?", (digest,))
        db.execute("DELETE FROM android_sessions WHERE digest = ?", (digest,))
        db.execute("DELETE FROM account_sessions WHERE digest = ?", (digest,))

    def digest(self, token: str) -> bytes:
        # Compatible with the previous single-cookie database.
        return hmac.digest(self.key, hashlib.sha256(token.encode("utf8", "surrogatepass")).digest(), "sha256")

    def _owner(self, user_id):
        # The owner index must never be a verifier for the operator password.
        return hmac.digest(self.scope, b"owner:" + (b"single" if user_id is None else b"user:" + user_id.encode()), "sha256")

    @staticmethod
    def _session(row, cookies=None):
        return Session(row["id"], row["user_id"], row["version"], row["tenant_id"], cookies)

    def _pair(self, source, nonce, until):
        # Reproduce the same result for simultaneous requests and dropped replies.
        # Neither the source secret nor either successor is stored in SQLite.
        seed = source.encode("utf8", "surrogatepass") + nonce
        access = hmac.digest(self.key, b"access:" + seed + float(until).hex().encode(), "sha256")
        refresh = hmac.digest(self.key, b"refresh:" + seed, "sha256")
        return access.hex(), refresh.hex()

    def _create(self, db, label, user, version, tenant, source=None):
        now = time()
        device, nonce = secrets.token_hex(16), secrets.token_bytes(32)
        pair = self._pair(source or secrets.token_hex(32), nonce, now + ACCESS_SECONDS)
        pending = self.digest(source) if source else None
        db.execute("DELETE FROM devices WHERE idle_until <= ?", (now,))
        db.execute("INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (device, self._owner(user), label, user, version, tenant,
                    self.digest(pair[0]), now + ACCESS_SECONDS, self.digest(pair[1]),
                    now + REMEMBER_SECONDS, nonce, pending))
        if pending:
            db.execute("INSERT INTO spent VALUES (?,?,NULL,1)", (pending, device))
        return Session(device, user, version, tenant, pair)

    def _revoke(self, db, access, refresh):
        if access:
            digest = self.digest(access)
            self._remove(db, digest)
            db.execute("DELETE FROM devices WHERE access=? OR id IN "
                       "(SELECT device FROM spent WHERE digest=? AND legacy=1)", (digest, digest))
        if refresh:
            digest = self.digest(refresh)
            db.execute("DELETE FROM devices WHERE refresh=? OR id IN "
                       "(SELECT device FROM spent WHERE digest=? AND legacy=0)", (digest, digest))

    def logout(self, access, refresh):
        with self._connect() as db:
            self._revoke(db, access, refresh)

    def login(self, label, actor, access, refresh):
        with self._connect() as db:
            self._revoke(db, access, refresh)
            return self._create(db, label, actor.user_id if actor else None,
                                actor.version if actor else 0, actor.tenant_id if actor else None)

    def _legacy(self, db, digest, now):
        if self.multiuser:
            return db.execute("SELECT user_id,version,tenant_id FROM account_sessions "
                              "WHERE digest=? AND expires_at>?", (digest, now)).fetchone()
        if db.execute("SELECT 1 FROM sessions WHERE digest=? AND expires_at>? UNION ALL "
                      "SELECT 1 FROM android_sessions WHERE digest=?", (digest, now, digest)).fetchone():
            return (None, 0, None)
        return None

    def _matches(self, row, now):
        return row and row["idle_until"] > now and self.multiuser == (row["user_id"] is not None)

    def lookup(self, access, refresh=None, label="Browser", *, renew=False):
        if not access and not refresh:
            return None
        a = self.digest(access) if access else None
        r = self.digest(refresh) if refresh else None
        with self._connect() as db:
            now = time()
            row = db.execute("SELECT * FROM devices WHERE access=?", (a,)).fetchone()
            if self._matches(row, now) and row["access_until"] > now:
                if not renew or not r:
                    return self._session(row)
                if row["refresh"] == r and not row["pending"] and row["access_until"] > now + RENEW_BEFORE:
                    return self._session(row)
            if not renew:
                return None

            # Serialize only exchanges. Re-read under lock across API processes.
            db.execute("BEGIN IMMEDIATE")
            now = time()
            row = db.execute("SELECT * FROM devices WHERE refresh=?", (r,)).fetchone()
            if self._matches(row, now):
                # Once the original cookie would itself have expired, its
                # digest is no longer needed for detecting replay.
                db.execute("DELETE FROM spent WHERE grace_until < ?", (now - REMEMBER_SECONDS,))
                if row["pending"]:
                    db.execute("UPDATE spent SET grace_until=? WHERE digest=?", (now + GRACE_SECONDS, row["pending"]))
                    db.execute("UPDATE devices SET pending=NULL WHERE id=?", (row["id"],))
                if row["access"] == a and row["access_until"] > now + RENEW_BEFORE:
                    return self._session(row)
                nonce = secrets.token_bytes(32)
                pair = self._pair(refresh, nonce, now + ACCESS_SECONDS)
                db.execute("INSERT INTO spent VALUES (?,?,NULL,0)", (r, row["id"]))
                db.execute("UPDATE devices SET access=?, access_until=?, refresh=?, idle_until=?, nonce=?, pending=? "
                           "WHERE id=?", (self.digest(pair[0]), now + ACCESS_SECONDS, self.digest(pair[1]),
                                          now + REMEMBER_SECONDS, nonce, r, row["id"]))
                return self._session(row, pair)

            if a and (legacy := self._legacy(db, a, now)):
                self._remove(db, a)
                return self._create(db, label, *legacy, source=access)

            # A lost response is recoverable until the successor is first used.
            # After acknowledgement allow a bounded overlap for in-flight requests.
            old = db.execute("SELECT devices.*, spent.* FROM spent JOIN devices ON id=device "
                             "WHERE (digest=? AND legacy=0) OR (digest=? AND legacy=1)", (r, a)).fetchone()
            if not self._matches(old, now):
                return None
            if old["grace_until"] is not None and old["grace_until"] <= now:
                db.execute("DELETE FROM devices WHERE id=?", (old["id"],))
                return None
            until = old["access_until"]
            if until <= now + RENEW_BEFORE and old["pending"] == old["digest"]:
                # An unacknowledged reply can be retried after its access token
                # expired. Preserve the refresh successor, issue fresh access.
                until = now + ACCESS_SECONDS
            pair = self._pair(access if old["legacy"] else refresh, old["nonce"], until)
            if self.digest(pair[1]) != old["refresh"]:
                return None
            if until != old["access_until"]:
                db.execute("UPDATE devices SET access=?, access_until=? WHERE id=?",
                           (self.digest(pair[0]), until, old["id"]))
            return self._session(old, pair)

    def switch(self, session, tenant):
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM devices WHERE id=? AND tenant_id IS ?",
                             (session.device, session.tenant_id)).fetchone()
            if not self._matches(row, time()):
                return None
            # Keep the device identity for concurrent logout and remote revocation.
            # Pre-switch cookies may revoke, but cannot recover the new tenant.
            now = time()
            nonce = secrets.token_bytes(32)
            pair = self._pair(secrets.token_hex(32), nonce, now + ACCESS_SECONDS)
            db.execute("UPDATE spent SET grace_until=? WHERE device=? AND grace_until IS NULL",
                       (now + GRACE_SECONDS, session.device))
            db.execute("INSERT INTO spent VALUES (?,?,?,0)", (row["refresh"], session.device, now + GRACE_SECONDS))
            db.execute("UPDATE devices SET tenant_id=?, access=?, access_until=?, refresh=?, idle_until=?, "
                       "nonce=?, pending=NULL WHERE id=?",
                       (tenant, self.digest(pair[0]), now + ACCESS_SECONDS, self.digest(pair[1]),
                        now + REMEMBER_SECONDS, nonce, session.device))
            return Session(session.device, session.user_id, session.version, tenant, pair)

    def devices(self, session):
        with self._connect() as db:
            return [dict(id=row["id"], label=row["label"], current=row["id"] == session.device,
                         renewed=int(row["idle_until"] - REMEMBER_SECONDS))
                    for row in db.execute("SELECT * FROM devices WHERE owner=? AND version=? AND idle_until>? "
                                          "ORDER BY idle_until DESC", (self._owner(session.user_id), session.version, time()))]

    def forget(self, session, device):
        with self._connect() as db:
            return db.execute("DELETE FROM devices WHERE id=? AND owner=? AND version=? AND id<>?",
                              (device, self._owner(session.user_id), session.version, session.device)).rowcount == 1

    def current(self, session):
        # Internal handle for already admitted streams. Never accept device IDs over HTTP.
        with self._connect() as db:
            row = db.execute("SELECT * FROM devices WHERE id=? AND access_until>? AND tenant_id IS ?",
                             (session.device, time(), session.tenant_id)).fetchone()
            return self._session(row) if self._matches(row, time()) else None
