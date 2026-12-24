"""Verify the staging boundary with isolated synthetic Git repositories."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "stage-source.py"
FIXTURE = Path("examples/docker_fastapi_demo/backend/data/northwind.sqlite")
FIXTURE_HASH = "3716584eb836611c25cec9893c58a837dbc234dfc50ade9293eb2eeade1df781"


class StagingBoundary(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="safrs-staging-check-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.destination = self.root / "stage"
        self.destination.mkdir()
        subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q",
                        str(self.source)], check=True)
        self.write("safrs/__init__.py", b"# synthetic package")
        self.track("safrs/__init__.py")
        subprocess.run(["git", "-C", str(self.source),
                        "-c", "user.name=StagingFixture",
                        "-c", "user.email=fixture@example.invalid",
                        "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null",
                        "commit", "-q", "-m", "Synthetic staging fixture"], check=True)

    def write(self, name, data):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def track(self, *names):
        subprocess.run(["git", "-C", str(self.source), "add", "-f", "--", *names], check=True)

    def run_stage(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.destination), "core"],
            env=dict(os.environ, SAFRS_SOURCE=str(self.source)),
            capture_output=True, text=True,
        )

    def public_fixture_bytes(self):
        configured = os.environ.get("SAFRS_SOURCE")
        if not configured and (REPO / ".safrs-source").is_file():
            configured = (REPO / ".safrs-source").read_text().strip()
        source = Path(configured).expanduser() if configured else REPO / "safrs"
        data = (source / FIXTURE).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), FIXTURE_HASH)
        return data

    def test_private_tracked_files_are_excluded(self):
        names = (".env", "private.db", "secret.key", ".secrets/item")
        for name in names:
            self.write(name, b"synthetic excluded value")
        self.track(*names)
        result = self.run_stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.destination / "safrs/__init__.py").is_file())
        for name in names:
            self.assertFalse((self.destination / name).exists(), name)

    def test_reviewed_tracked_public_fixture_is_copied(self):
        data = self.public_fixture_bytes()
        self.write(FIXTURE, data)
        self.track(str(FIXTURE))
        result = self.run_stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.destination / FIXTURE).read_bytes(), data)

    def test_modified_public_fixture_is_rejected(self):
        self.write(FIXTURE, b"synthetic replacement data")
        self.track(str(FIXTURE))
        result = self.run_stage()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Reviewed public fixture was modified", result.stderr)
        self.assertFalse((self.destination / FIXTURE).exists())

    def test_untracked_fixture_and_other_databases_are_excluded(self):
        self.write(FIXTURE, self.public_fixture_bytes())
        self.write("other.sqlite", b"synthetic private data")
        self.track("other.sqlite")
        result = self.run_stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.destination / FIXTURE).exists())
        self.assertFalse((self.destination / "other.sqlite").exists())

    def test_outside_source_symlink_is_rejected(self):
        outside = self.root / "outside.txt"
        outside.write_text("synthetic outside value")
        (self.source / "escape.py").symlink_to(outside)
        self.track("escape.py")
        result = self.run_stage()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Source symlink leaves checkout", result.stderr)
        self.assertFalse((self.destination / "escape.py").exists())


if __name__ == "__main__":
    unittest.main()
