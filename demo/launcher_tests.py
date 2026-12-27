"""Host-only launcher lifecycle regressions; no Docker daemon is used."""
import os
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]

class LauncherTests(unittest.TestCase):
    def test_lock_survives_signal_until_child_cleanup_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            child = path / "child.py"
            child.write_text("import signal,time\nfrom pathlib import Path\np=Path(__file__).parent\ndef stop(*args):\n (p/'stopping').touch()\n while not (p/'release').exists(): time.sleep(0.02)\n (p/'stopped').touch()\n raise SystemExit(0)\nsignal.signal(signal.SIGTERM,stop)\n(p/'ready').touch()\nwhile True: time.sleep(0.05)\n")
            wrapper = "from pathlib import Path; from launch import locked_run; import sys; sys.exit(locked_run(Path(sys.argv[1]),sys.argv[2:]))"
            env = dict(os.environ, PYTHONPATH=str(ROOT / "demo"), PYTHONDONTWRITEBYTECODE="1")
            command = [sys.executable, "-c", wrapper, str(path / "port.lock"), sys.executable, str(child)]
            first = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            def wait_for(name):
                deadline=time.monotonic()+5
                while not (path/name).exists() and time.monotonic()<deadline:
                    time.sleep(0.02)
                self.assertTrue((path/name).exists(), name)
            try:
                wait_for("ready")
                second=subprocess.run(command, env=env, capture_output=True, timeout=5)
                self.assertEqual(second.returncode,1)
                self.assertIn(b"already owns",second.stderr)
                first.terminate()
                wait_for("stopping")
                during=subprocess.run(command, env=env, capture_output=True, timeout=5)
                self.assertEqual(during.returncode,1)
                (path/"release").touch()
                first.communicate(timeout=5)
                self.assertEqual(first.returncode,0)
                self.assertTrue((path/"stopped").exists())
                reuse=subprocess.run(command[:-2]+[sys.executable,"-c","raise SystemExit(7)"],env=env,capture_output=True,timeout=5)
                self.assertEqual(reuse.returncode,7)
            finally:
                (path/"release").touch()
                if first.poll() is None:
                    first.terminate();first.communicate(timeout=5)

    def test_child_keeps_lock_if_parent_is_killed(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            pidfile=path/"child.pid"
            wrapper="from pathlib import Path; from launch import locked_run; import sys; sys.exit(locked_run(Path(sys.argv[1]),sys.argv[2:]))"
            child="import os,time; from pathlib import Path; import sys; Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(20)"
            env=dict(os.environ,PYTHONPATH=str(ROOT/"demo"),PYTHONDONTWRITEBYTECODE="1")
            command=[sys.executable,"-c",wrapper,str(path/"port.lock"),sys.executable,"-c",child,str(pidfile)]
            parent=subprocess.Popen(command,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            child_pid=None
            try:
                deadline=time.monotonic()+5
                while (not pidfile.exists() or not pidfile.stat().st_size) and time.monotonic()<deadline: time.sleep(0.02)
                self.assertTrue(pidfile.exists())
                child_pid=int(pidfile.read_text())
                parent.kill();parent.wait(timeout=5)
                duplicate=subprocess.run(command,env=env,capture_output=True,timeout=5)
                self.assertEqual(duplicate.returncode,1)
                self.assertIn(b"already owns",duplicate.stderr)
            finally:
                if parent.poll() is None: parent.kill();parent.wait(timeout=5)
                if child_pid:
                    try: os.killpg(child_pid,signal.SIGTERM)
                    except ProcessLookupError: pass

    def test_existing_server_is_never_cleaned_up_by_second_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            docker=path/"docker"
            docker.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\ncase "$*" in *" ps "*) echo existing-demo;; esac\nexit 0\n')
            docker.chmod(0o700)
            calls=path/"calls"
            env=dict(os.environ,PATH=str(path)+os.pathsep+os.environ["PATH"],CALLS=str(calls))
            result=subprocess.run(["/bin/sh",str(ROOT/"demo/serve.sh"),"synthetic","fastapi","5658"],env=env,capture_output=True,timeout=5)
            self.assertEqual(result.returncode,1)
            self.assertIn(b"already running",result.stderr)
            self.assertNotIn(" compose ",calls.read_text())

if __name__ == "__main__":
    unittest.main(verbosity=2)
