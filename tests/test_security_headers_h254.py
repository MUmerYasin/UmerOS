"""Regression + mutation tests for security/ headers and future imports (H254).

H254 claimed "missing GPL-3.0 header in every module" and that only two
modules import ``from __future__ import annotations``. Drift-recon showed the
folder now holds **17** modules (not 14): 13 were compliant, 4 lacked the
header, and 8 lacked the future import.

These tests pin the §1 per-file baseline for every ``security/**/*.py`` module:
* the canonical 12-line GPL-3.0 block;
* the docstring trailer ``Author:  Umer OS Project`` +
  ``License: GPL-3.0 (GNU General Public License v3)``;
* ``from __future__ import annotations`` as the first statement after the
  module docstring;
* no wrong-form banner pair;
* the repo's own fail-closed ``LicenseManager`` audit reports full compliance.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

import ast
import unittest
from pathlib import Path

from legal.licenses import LicenseManager

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SECURITY_DIR = PROJECT_ROOT / "security"
MODULES = sorted(SECURITY_DIR.rglob("*.py"))

CANONICAL_BLOCK = LicenseManager.GPL_HEADER_TEMPLATE
TRAILER_AUTHOR = "Author:  Umer OS Project"
TRAILER_LICENSE = "License: GPL-3.0 (GNU General Public License v3)"
WRONG_LICENSE = "License: GPL-3.0 (GNU General Public License Version 3)"
WRONG_AUTHOR = "Author: UmerOS Project"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


class SecurityHeadersBaseline(unittest.TestCase):
    def test_module_discovery(self):
        # The row said 14; drift-recon found 17 (antivirus/ + star_shield/).
        self.assertGreaterEqual(len(MODULES), 17)
        self.assertIn(SECURITY_DIR / "__init__.py", MODULES)
        self.assertIn(SECURITY_DIR / "star_shield" / "dslm.py", MODULES)

    def test_canonical_gpl_block_in_every_module(self):
        for p in MODULES:
            with self.subTest(module=str(p.relative_to(PROJECT_ROOT))):
                self.assertIn(CANONICAL_BLOCK, _read(p))

    def test_docstring_trailer_in_every_module(self):
        for p in MODULES:
            txt = _read(p)
            with self.subTest(module=str(p.relative_to(PROJECT_ROOT))):
                self.assertIn(TRAILER_AUTHOR, txt)
                self.assertIn(TRAILER_LICENSE, txt)

    def test_future_annotations_first_after_docstring(self):
        for p in MODULES:
            tree = ast.parse(_read(p))
            with self.subTest(module=str(p.relative_to(PROJECT_ROOT))):
                self.assertGreaterEqual(len(tree.body), 2)
                self.assertIsInstance(tree.body[0], ast.Expr)
                node = tree.body[1]
                self.assertIsInstance(node, ast.ImportFrom)
                self.assertEqual(node.module, "__future__")
                self.assertTrue(
                    any(a.name == "annotations" for a in node.names),
                    "from __future__ import annotations missing",
                )

    def test_no_wrong_form_banner(self):
        for p in MODULES:
            txt = _read(p)
            with self.subTest(module=str(p.relative_to(PROJECT_ROOT))):
                self.assertNotIn(WRONG_LICENSE, txt)
                self.assertNotIn(WRONG_AUTHOR, txt)

    def test_repo_audit_reports_full_compliance(self):
        res = LicenseManager.scan_directory(str(SECURITY_DIR))
        self.assertEqual(res.total_files_scanned, len(MODULES))
        self.assertEqual(res.compliant_files, len(MODULES))
        self.assertEqual(res.missing_license_files, [])
        self.assertTrue(res.is_fully_compliant)


if __name__ == "__main__":
    unittest.main()
