# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""H105 - ``installer/`` per-file baseline (dead ``install.py`` already removed).

Drift-recon: the row's ``installer/install.py`` was deleted by H106/H98, so the
literal defect is gone.  The surviving package still had one baseline gap:
``installer/__init__.py`` lacked a §4.4 tier label and the canonical docstring
trailer (``installer.py`` was already fully compliant).  This pins the canon-
ical baseline across the whole surviving folder and the absence of the stub.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INST = ROOT / "installer"
TIERS = ("[TODAY]", "[EXPERIMENTAL]", "[FUTURE]")
TRAILER_A = "Author:  Umer OS Project"
TRAILER_L = "License: GPL-3.0 (GNU General Public License v3)"


class TestInstallerBaselineH105(unittest.TestCase):
    def test_only_two_surviving_modules_no_dead_stub(self) -> None:
        names = sorted(p.name for p in INST.glob("*.py"))
        self.assertEqual(names, ["__init__.py", "installer.py"])
        self.assertFalse((INST / "install.py").exists())

    def test_canonical_baseline_on_surviving_modules(self) -> None:
        for p in sorted(INST.glob("*.py")):
            with self.subTest(module=p.name):
                raw = p.read_bytes()
                self.assertNotIn(b"\r\r\n", raw)
                text = raw.decode("utf-8")
                self.assertIn("GNU General Public License", text[:700], p.name)
                tree = ast.parse(text)
                doc = ast.get_docstring(tree)
                self.assertIsNotNone(doc, p.name)
                title = (doc or "").splitlines()[0]
                self.assertTrue(any(t in title for t in TIERS), (p.name, title))
                self.assertIn(TRAILER_A, doc or "", p.name)
                self.assertIn(TRAILER_L, doc or "", p.name)
                first = tree.body[1]
                self.assertIsInstance(first, ast.ImportFrom, p.name)
                self.assertEqual(getattr(first, "module", None), "__future__", p.name)
                self.assertIn("annotations", [a.name for a in first.names])
                self.assertTrue(
                    any(
                        isinstance(n, ast.Import)
                        and any(a.name == "logging" for a in n.names)
                        for n in ast.walk(tree)
                    ),
                    p.name,
                )

    def test_package_reexports_real_installer(self) -> None:
        import installer
        import installer.installer as real
        self.assertIs(installer.UmerInstaller, real.UmerInstaller)


if __name__ == "__main__":
    unittest.main()
