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

"""H275 - ``srv/test_srv.py`` carries the canonical GPL-3.0 docstring trailer
and ``from __future__ import annotations``.

Drift-recon: the row claimed ZERO licence strings and no future import.  The
12-line GPL header block was already present; what was missing was the §1
docstring trailer, the future import, and a trailing space in the summary line.
"""
from __future__ import annotations

import ast
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from legal.licenses import LicenseManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRV = ROOT / "srv"
TARGET = SRV / "test_srv.py"

CANONICAL_AUTHOR = "Author:  Umer OS Project"
CANONICAL_LICENSE = "License: GPL-3.0 (GNU General Public License v3)"
TRAILER = f"{CANONICAL_AUTHOR}\n{CANONICAL_LICENSE}"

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


def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def _first_statement(tree: ast.Module) -> ast.AST:
    body = [
        node
        for node in tree.body
        if not (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )
    ]
    return body[0]


class TestTestSrvHeader(unittest.TestCase):

    def test_canonical_gpl_block_present(self):
        self.assertTrue(_text(TARGET).startswith(GPL_BLOCK + "\n"))

    def test_docstring_ends_with_canonical_trailer(self):
        doc = ast.get_docstring(ast.parse(_text(TARGET)))
        self.assertIsNotNone(doc)
        self.assertTrue(doc.rstrip().endswith(TRAILER), repr(doc))
        self.assertFalse(any(line.endswith(" ") for line in doc.splitlines()))

    def test_future_import_first_statement_after_docstring(self):
        first = _first_statement(ast.parse(_text(TARGET)))
        self.assertIsInstance(first, ast.ImportFrom)
        self.assertEqual(first.module, "__future__")
        self.assertEqual(first.names[0].name, "annotations")

    def test_no_noncanonical_licence_forms(self):
        text = _text(TARGET)
        self.assertNotIn("GNU General Public License Version 3", text)
        self.assertNotIn("Author: UmerOS Project", text)
        self.assertNotIn("Licence: GPL", text)
        lines = [line for line in text.splitlines() if line.startswith("License:")]
        self.assertEqual(lines, [CANONICAL_LICENSE])

    def test_all_twelve_srv_modules_match_the_baseline(self):
        modules = sorted(SRV.glob("*.py"))
        self.assertEqual(len(modules), 12, [p.name for p in modules])
        for path in modules:
            text = _text(path)
            self.assertTrue(text.startswith(GPL_BLOCK + "\n"), path.name)
            doc = ast.get_docstring(ast.parse(text))
            self.assertIsNotNone(doc, path.name)
            self.assertTrue(doc.rstrip().endswith(TRAILER), path.name)
            first = _first_statement(ast.parse(text))
            self.assertIsInstance(first, ast.ImportFrom, path.name)
            self.assertEqual(first.module, "__future__", path.name)

    def test_license_manager_audit_is_fully_compliant(self):
        result = LicenseManager().scan_directory("srv")
        self.assertEqual(result.total_files_scanned, 12)
        self.assertEqual(result.compliant_files, 12)
        self.assertTrue(result.is_fully_compliant)

    def test_script_still_runs_standalone(self):
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(TARGET)],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn("0 FAILED", proc.stdout)


if __name__ == "__main__":
    unittest.main()
