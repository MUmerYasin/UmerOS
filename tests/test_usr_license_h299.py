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

"""H299 - canonical GPL-3.0 header baseline across all 61 ``usr/*.py`` modules.

Drift-recon: the row claimed 58/61 shipped no licence header and only 3 carried
any GPL/Copyright/SPDX string.  The 12-line GPL header block was already present
on all 61 (the repo's own ``LicenseManager`` reports 61/61 GPL-3.0 compliant);
what was missing was the §1 docstring trailer (``Author:  Umer OS Project`` +
``License: GPL-3.0 (GNU General Public License v3)``) on all 61, and the
``from __future__ import annotations`` first statement on 13.  This pins the
full baseline for every module.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

from legal.licenses import LicenseManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
USR = ROOT / "usr"

CANONICAL_AUTHOR = "Author:  Umer OS Project"
CANONICAL_LICENSE = "License: GPL-3.0 (GNU General Public License v3)"
TRAILER = f"{CANONICAL_AUTHOR}\n{CANONICAL_LICENSE}"

GPL_BLOCK = "\n".join([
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
])


def _normalized(path: pathlib.Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _first_statement(tree: ast.Module) -> ast.AST:
    body = [
        n for n in tree.body
        if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value, str))
    ]
    return body[0]


class TestUsrLicenseH299(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.modules = sorted(USR.glob("*.py"))

    def test_module_count(self) -> None:
        self.assertEqual(len(self.modules), 61)

    def test_gpl_block_and_docstring_trailer_and_future(self) -> None:
        for path in self.modules:
            with self.subTest(module=path.name):
                src = _normalized(path)
                self.assertTrue(src.startswith(GPL_BLOCK + "\n"), "GPL block missing")
                tree = ast.parse(src)
                doc = tree.body[0]
                self.assertIsInstance(doc, ast.Expr)
                self.assertIsInstance(doc.value, ast.Constant)
                doc_body = "\n".join(src.splitlines()[doc.lineno:doc.end_lineno - 1])
                self.assertTrue(doc_body.rstrip().endswith(TRAILER), "canonical trailer missing")
                first = _first_statement(tree)
                self.assertIsInstance(first, ast.ImportFrom)
                self.assertEqual(first.module, "__future__")
                self.assertIn("annotations", [a.name for a in first.names])

    def test_clean_crlf_line_endings(self) -> None:
        for path in self.modules:
            with self.subTest(module=path.name):
                raw = path.read_bytes()
                self.assertIn(b"\r\n", raw)
                self.assertNotIn(b"\r\r\n", raw)

    def test_repo_license_audit_compliant(self) -> None:
        result = LicenseManager().scan_directory(str(USR))
        self.assertTrue(result.is_fully_compliant)
        self.assertEqual(result.total_files_scanned, 61)
        self.assertEqual(result.missing_license_files, [])
        self.assertEqual(result.license_distribution, {"GPL-3.0": 61})


if __name__ == "__main__":
    unittest.main()
