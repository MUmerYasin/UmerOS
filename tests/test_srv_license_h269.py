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

"""H269 - canonical GPL-3.0 licence trailers across the ``srv`` package.

Drift-recon: the row named 9 modules with verbose `Version 3` trailers.  Live
state had 9 such modules, `backup.py` with the truncated `License: GPL-3.0`,
and `srv/__init__.py` with a comment-only non-canonical header and no docstring
trailer; `test_srv.py` is H275's scope and is excluded here.  The repo's own
`LicenseManager` audit already reported 12/12 compliant - the audit reads only
the header region, so the docstring trailers needed AST checks.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

import srv
from legal.licenses import LicenseManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRV = ROOT / "srv"

CANON_AUTHOR = "Author:  Umer OS Project"
CANON_LICENSE = "License: GPL-3.0 (GNU General Public License v3)"
TRAILER = f"{CANON_AUTHOR}\n{CANON_LICENSE}"
GPL_BLOCK = "\n".join(
    [
        "# This program is free software: you can redistribute it and/or modify",
        "# it under the terms of the GNU General Public License as published by",
        "# the Free Software Foundation, either version 3 of the License, or",
        "# (at your option) any later version.",
        "#",
        "# This program is distributed in the hope that it will be useful,",
        "# but WITHOUT ANY WARRANTY; without even the implied warranty of",
        "# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the",
        "# GNU General Public License for more details.",
        "#",
        "# You should have received a copy of the GNU General Public License",
        "# along with this program.  If not, see <https://www.gnu.org/licenses/>.",
    ]
)

MODULES = (
    "__init__.py",
    "backup.py",
    "cli.py",
    "fhs.py",
    "hierarchy.py",
    "manager.py",
    "permissions.py",
    "protocols.py",
    "service.py",
    "systemd_manager.py",
    "yum_manager.py",
)


def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


class TestSrvLicenceTrailers(unittest.TestCase):

    def test_all_eleven_in_scope_modules_have_the_gpl_block(self):
        for name in MODULES:
            self.assertTrue(_text(SRV / name).startswith(GPL_BLOCK + "\n"), name)

    def test_all_docstrings_end_with_the_canonical_trailer(self):
        for name in MODULES:
            doc = ast.get_docstring(ast.parse(_text(SRV / name)))
            self.assertIsNotNone(doc, name)
            self.assertTrue(doc.rstrip().endswith(TRAILER), name)

    def test_no_noncanonical_licence_forms(self):
        for name in MODULES:
            text = _text(SRV / name)
            self.assertNotIn("GNU General Public License Version 3", text, name)
            self.assertNotIn("Author: UmerOS Project", text, name)
            self.assertNotIn("Licence: GPL", text, name)
            self.assertNotIn("License: GPL-3.0\n", text, name)
            lines = [l for l in text.splitlines() if l.startswith("License:")]
            self.assertEqual(lines, [CANON_LICENSE], name)

    def test_future_import_is_first_statement(self):
        for name in MODULES:
            body = [
                n
                for n in ast.parse(_text(SRV / name)).body
                if not (
                    isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)
                )
            ]
            self.assertIsInstance(body[0], ast.ImportFrom, name)
            self.assertEqual(body[0].module, "__future__", name)

    def test_license_manager_audit_is_fully_compliant(self):
        result = LicenseManager().scan_directory("srv")
        self.assertEqual(result.total_files_scanned, 12)
        self.assertEqual(result.compliant_files, 12)
        self.assertTrue(result.is_fully_compliant)

    def test_package_still_imports_and_keeps_reference_marker(self):
        self.assertIn("[REFERENCE-ONLY]", _text(SRV / "__init__.py"))
        self.assertTrue(srv._selftest())


if __name__ == "__main__":
    unittest.main()
