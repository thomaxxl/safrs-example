"""Catch a copied or partially relinked Folio before the apps diverge again."""

import unittest
from pathlib import Path


class SharedSource(unittest.TestCase):
    def test_both_links_use_one_folio_checkout(self):
        root = Path(__file__).resolve().parents[1]
        ledger = root / "backend/folio"
        ui = root / "frontend/src/folio"
        self.assertTrue(ledger.is_symlink() and ui.is_symlink())
        demo = root.parent / "demo"
        self.assertTrue((ledger / "ledger.py").samefile(demo / "backend/folio/ledger.py"))
        self.assertTrue((ui / "resources.tsx").samefile(demo / "frontend/src/folio/resources.tsx"))
        self.assertFalse((root / "frontend/src/resources.tsx").exists())
