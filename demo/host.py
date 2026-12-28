"""Host-side preparation for the synthetic demo. Never mount an Accounting workspace."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEPS = {
    'web': ('constraints.txt', 'demo/requirements.txt'),
    'ui': ('demo/frontend/package.json', 'demo/frontend/package-lock.json',
           'demo/vendor/safrs-jsonapi-client/package.json', 'demo/vendor/safrs-jsonapi-client/package-lock.json'),
}


def image_tag(target, root=ROOT):
    digest = sha256()
    for path in ('demo/Dockerfile', 'demo/Dockerfile.dockerignore', *DEPS[target]):
        digest.update(sha256((root / path).read_bytes()).digest())
    return digest.hexdigest()[:20]


def package():
    config = ROOT / '.safrs-source'
    configured = os.getenv('SAFRS_SOURCE') or (config.read_text().strip() if config.is_file() else '')
    path = (Path(configured).expanduser() if configured else ROOT / 'safrs').resolve() / 'safrs'
    if path.is_symlink() or not (path / '__init__.py').is_file():
        raise SystemExit('Set SAFRS_SOURCE to a checkout containing safrs/__init__.py')
    return path


def data_home():
    home = Path(os.getenv('FOLIO_DEMO_HOME') or '~/.local/share/safrs-example/folio').expanduser().resolve()
    if home.is_relative_to(ROOT):
        raise SystemExit('Keep the synthetic databases and session keys outside this checkout.')
    return home


def private_dir(path):
    if path.is_symlink():
        raise SystemExit(f'Refusing symlink at {path}')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise SystemExit(f'Expected an owner-only directory at {path} (mode 0700).')


def unpack(stream, target):
    """Import only known files from a stopped, read-only legacy demo volume."""
    databases = {'folio.sqlite', 'auth/sessions.sqlite3'}
    allowed = {f + suffix for f in databases for suffix in ('', '-wal', '-journal')}
    allowed.add('session.key')
    with tarfile.open(fileobj=stream, mode='r|') as archive:
        for member in archive:
            name = member.name.removeprefix('./')
            if member.isdir() and name in ('.', '', 'auth'):
                continue
            if name in {f + '-shm' for f in databases}:
                continue  # SQLite reconstructs the WAL index after the copy.
            if name not in allowed or not member.isfile():
                raise RuntimeError('Unexpected file in old demo volume. Original volume retained.')
            path = target / name
            path.parent.mkdir(mode=0o700, exist_ok=True)
            with archive.extractfile(member) as src, path.open('xb') as out:
                os.fchmod(out.fileno(), 0o600)
                shutil.copyfileobj(src, out)
    if not any(target.iterdir()):
        return
    if (target / 'session.key').stat().st_size != 32:
        raise RuntimeError('Invalid demo session key')
    for name in databases:
        db = sqlite3.connect((target / name).as_uri() + '?mode=rw', uri=True)
        try:
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise RuntimeError(f'Failed to verify {name}')
            if name == 'folio.sqlite':
                db.execute('SELECT id FROM Client LIMIT 1')
        finally:
            db.close()


def prepare_state(context, port):
    if not port.isdecimal() or not 1024 <= int(port) <= 65535:
        raise ValueError('Invalid port')
    folder = data_home() / port
    for path in (folder.parent, folder, folder / 'dist'):
        private_dir(path)
    state = folder / 'state'
    if state.exists() or state.is_symlink():
        private_dir(state)
        return
    docker = ['docker', '--context', context]
    volume = f'safrs-demo-{port}_state'
    volumes = subprocess.check_output(docker + ['volume', 'ls', '-q'], text=True).splitlines()
    if volume not in volumes:
        private_dir(state)
        return
    if subprocess.check_output(docker + ['ps', '-q', '--filter', 'volume=' + volume]).strip():
        raise SystemExit('Stop the previous demo before importing its data.')
    print(f'Copying {volume} to {state}. The original volume stays unchanged.', flush=True)
    command = docker + ['run', '--rm', '--network', 'none', '--read-only',
                        '--label', 'com.docker.compose.project=folio-state-import',
                        '--mount', f'type=volume,source={volume},target=/legacy,readonly',
                        '--entrypoint', 'tar', 'safrs-folio-web:' + image_tag('web'),
                        '-c', '-C', '/legacy', '.']
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
            with proc.stdout:
                unpack(proc.stdout, Path(temp))
                # Consume the final tar padding before checking the container exit.
                while proc.stdout.read(65536):
                    pass
            if proc.wait():
                raise SystemExit('Could not import demo volume. Host state not replaced.')
        Path(temp).rename(state)


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1] == 'package':
        print(package())
    elif sys.argv[1] == 'home':
        private_dir(data_home())
        print(data_home())
    elif sys.argv[1] == 'tag':
        print(image_tag(sys.argv[2]))
    elif sys.argv[1] == 'prepare':
        prepare_state(*sys.argv[2:])
