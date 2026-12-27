"""Path handling works from the real checkout and the Accounting link."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import folio_paths


class Paths(TestCase):
    def test_external_config_and_private_location(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            root = home / "Accounting"
            (root / "scripts").mkdir(parents=True)
            (root / "scripts/accounting.py").touch()
            workspace = home / "sample/output/.private"
            workspace.mkdir(parents=True)
            config = home / "paths.json"
            config.write_text(json.dumps({
                "accounting_root": str(root), "private_workspace": str(workspace)
            }))
            with patch.dict(os.environ, {"FOLIO_CONFIG": str(config)}, clear=True):
                self.assertEqual(folio_paths.accounting_root(), root)
                self.assertEqual(folio_paths.private_workspace(), workspace)
                os.environ["FOLIO_PRIVATE_WORKSPACE"] = str(home / "sample")
                with self.assertRaises(RuntimeError):
                    folio_paths.private_workspace()

    def test_checkout_cannot_be_a_data_or_config_target(self):
        repo = folio_paths.REPOSITORY
        with self.assertRaises(RuntimeError):
            folio_paths.external_workspace(repo / "folio/state")
        with patch.dict(os.environ, {"FOLIO_CONFIG": str(repo / "paths.json")}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "outside"):
                folio_paths.accounting_root()
        with tempfile.TemporaryDirectory() as temp:
            alias = Path(temp) / "data"
            alias.symlink_to(repo, target_is_directory=True)
            with self.assertRaises(RuntimeError):
                folio_paths.external_workspace(alias / "output" / ".private")
