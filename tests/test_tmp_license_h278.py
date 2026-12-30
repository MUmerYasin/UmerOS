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

"""H278 - canonical GPL-3.0 licence trailers across the ``tmp`` package.

Drift-recon: the row named 10 modules with verbose `Licence: GPL-3.0 (GNU
General Public License Version 3)` trailers.  Live state had 7 such verbose
`License:` lines, `reaper.py` with a British `Licence: GNU General Public
License (GPL) version 3.0` line, `tmpfs.py` with a truncated `License: GPL-3.0`,
and `tmp/__init__.py` with a comment-only non-canonical header and no docstring
trailer.  `test_tmp.py` is H284's scope and is excluded here.  The repo's own
`LicenseManager` audit already reported 11/11 compliant - it reads only the
header region, so the docstring trailers needed AST checks.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

import tmp
from legal.licenses import LicenseManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = ROOT / "tmp"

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
    "cli.py",
    "fhs.py",
    "hierarchy.py",
    "lockfile.py",
    "manager.py",
    "permissions.py",
    "reaper.py",
    "secure_io.py",
    "tmpfs.py",
)


def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


class TestTmpLicenceTrailers(unittest.TestCase):

    def test_all_ten_in_scope_modules_have_the_gpl_block(self):
        for name in MODULES:
            self.assertTrue(_text(TMP / name).startswith(GPL_BLOCK + "\n"), name)

    def test_all_docstrings_end_with_the_canonical_trailer(self):
        for name in MODULES:
            doc = ast.get_docstring(ast.parse(_text(TMP / name)))
            self.assertIsNotNone(doc, name)
            self.assertTrue(doc.rstrip().endswith(TRAILER), name)

    def test_no_noncanonical_licence_forms(self):
        for name in MODULES:
            text = _text(TMP / name)
            self.assertNotIn("GNU General Public License Version 3", text, name)
            self.assertNotIn("GNU General Public License (GPL) version 3.0", text, name)
            self.assertNotIn("Author: UmerOS Project", text, name)
            self.assertNotIn("Licence: GPL", text, name)
            self.assertNotIn("GPL-3.0 — see LICENSE", text, name)
            lines = [l for l in text.splitlines() if l.startswith(("License:", "Licence:"))]
            self.assertEqual(lines, [CANON_LICENSE], name)

    def test_future_import_is_first_statement(self):
        for name in MODULES:
            body = [
                n
                for n in ast.parse(_text(TMP / name)).body
                if not (
                    isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)
                )
            ]
            self.assertIsInstance(body[0], ast.ImportFrom, name)
            self.assertEqual(body[0].module, "__future__", name)

    def test_license_manager_audit_is_fully_compliant(self):
        result = LicenseManager().scan_directory("tmp")
        self.assertEqual(result.total_files_scanned, 11)
        self.assertEqual(result.compliant_files, 11)
        self.assertTrue(result.is_fully_compliant)

    def test_package_still_imports_and_keeps_reference_marker(self):
        self.assertIn("[REFERENCE-ONLY]", _text(TMP / "__init__.py"))
        self.assertTrue(tmp._selftest())


if __name__ == "__main__":
    unittest.main()
