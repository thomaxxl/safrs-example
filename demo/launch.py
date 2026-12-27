"""Portable foreground launcher lock; never releases custody before cleanup."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


def locked_run(lock_path, command):
    lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("A demo launcher already owns this port. Stop it before restarting.", file=sys.stderr)
            return 1
        child = subprocess.Popen(command, start_new_session=True, pass_fds=(lock.fileno(),))
        previous = {}
        def forward(signum, frame):
            try:
                os.killpg(child.pid, signum)
            except ProcessLookupError:
                pass
        try:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                previous[sig] = signal.signal(sig, forward)
            result = child.wait()
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        return result if result >= 0 else 128 - result


def main():
    if len(sys.argv) != 4 or sys.argv[2] not in {"flask", "fastapi"} or not sys.argv[3].isdigit() or not 1024 <= int(sys.argv[3]) <= 65535:
        print("Use ./run.sh demo [--backend flask|fastapi] [--port PORT]", file=sys.stderr)
        return 2
    root = Path(__file__).resolve().parents[1]
    return locked_run(Path(tempfile.gettempdir()) / ("safrs-demo-" + str(os.getuid())) / (sys.argv[3] + ".lock"),
                      ["/bin/sh", str(root / "demo/serve.sh"), *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
