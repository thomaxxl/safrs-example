"""Offline checks for host binds, dependency reuse and one-time volume import."""
import io
import os
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from demo import host


class HostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / 'demo-data'
        env = patch.dict(os.environ, FOLIO_DEMO_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)

    def test_only_dependency_inputs_change_image_tags(self):
        inputs = {'demo/Dockerfile', 'demo/Dockerfile.dockerignore', *host.DEPS['web'], *host.DEPS['ui']}
        for name in inputs | {'demo/backend/app.py', 'demo/frontend/src/main.tsx'}:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('before')

        def tags():
            return [host.image_tag(target, self.root) for target in ('web', 'ui')]

        initial = tags()
        for name in ('demo/backend/app.py', 'demo/frontend/src/main.tsx'):
            (self.root / name).write_text('after')
        self.assertEqual(tags(), initial)
        (self.root / 'demo/frontend/package-lock.json').write_text('changed')
        self.assertEqual(tags()[0], initial[0])
        self.assertNotEqual(tags()[1], initial[1])
        (self.root / 'constraints.txt').write_text('changed')
        self.assertNotEqual(tags()[0], initial[0])

    def test_data_is_external_and_each_port_keeps_its_own_state(self):
        with patch.dict(os.environ, FOLIO_DEMO_HOME=str(host.ROOT / 'demo/state')):
            with self.assertRaises(SystemExit):
                host.data_home()
        with patch.object(host.subprocess, 'check_output', return_value='') as docker:
            for port in ['5658', '5659']:
                host.prepare_state('test', port)
                folder = self.home / port / 'state'
                self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
                (folder / 'marker').write_text(port)
            host.prepare_state('test', '5658')
            self.assertEqual(docker.call_count, 2)
            self.assertEqual((self.home / '5658/state/marker').read_text(), '5658')
        (self.home / '5660').symlink_to(self.home / '5658')
        with self.assertRaises(SystemExit):
            host.prepare_state('test', '5660')

    def test_running_volume_is_not_imported(self):
        with patch.object(host.subprocess, 'check_output', side_effect=['safrs-demo-5658_state\n', b'writer']):
            with self.assertRaisesRegex(SystemExit, 'Stop'):
                host.prepare_state('test', '5658')
        self.assertFalse((self.home / '5658/state').exists())

    def test_volume_import_preserves_committed_wal_and_auth(self):
        old = self.root / 'old'
        (old / 'auth').mkdir(parents=True)
        (old / 'session.key').write_bytes(os.urandom(32))
        accounts = sqlite3.connect(old / 'auth/sessions.sqlite3')
        accounts.execute('CREATE TABLE sessions (digest BLOB)')
        accounts.close()
        db = sqlite3.connect(old / 'folio.sqlite')
        self.addCleanup(db.close)
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE Client (id TEXT)')
        db.execute("INSERT INTO Client VALUES ('example')")
        db.commit()
        self.assertTrue((old / 'folio.sqlite-wal').stat().st_size)
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode='w') as archive:
            archive.add(old, arcname='.')
        stream.seek(0)
        self.home.mkdir()
        host.unpack(stream, self.home)
        new = sqlite3.connect(self.home / 'folio.sqlite')
        self.addCleanup(new.close)
        self.assertEqual(new.execute('SELECT id FROM Client').fetchone(), ('example',))
        self.assertEqual((old / 'session.key').read_bytes(), (self.home / 'session.key').read_bytes())
        self.assertEqual((self.home / 'auth/sessions.sqlite3').stat().st_mode & 0o777, 0o600)

    def test_archive_cannot_write_outside_or_redirect_state(self):
        for name, kind in [('../unexpected', tarfile.REGTYPE), ('session.key', tarfile.SYMTYPE)]:
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode='w') as archive:
                item = tarfile.TarInfo(name)
                item.type = kind
                archive.addfile(item)
            stream.seek(0)
            with self.assertRaisesRegex(RuntimeError, 'Unexpected'):
                host.unpack(stream, self.home)
        self.assertFalse((self.root / 'unexpected').exists())
