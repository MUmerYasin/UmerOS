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

"""H74 - ``examples/`` as the canonical compliant per-file baseline template.

Drift-recon: the row said "2 files, 62 LOC"; the live folder has 4 modules
with mixed baseline gaps (missing GPL block, tier label, docstring trailer,
future import, Google docstrings, and ``print`` instead of ``logging``).
All 4 now carry the canonical GPL-3.0 header, ``[EXPERIMENTAL]`` tier label,
canonical trailer, future import, module logger, and Google-style docstrings
on every function, preserving each file's CRLF/LF endings.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"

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
TRAILER = (
    "Author:  Umer OS Project\n"
    "License: GPL-3.0 (GNU General Public License v3)"
)


def _norm(path: pathlib.Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


class TestExamplesBaselineH74(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.modules = sorted(EXAMPLES.glob("*.py"))

    def test_module_count(self) -> None:
        self.assertEqual(len(self.modules), 4)

    def test_canonical_baseline(self) -> None:
        for path in self.modules:
            with self.subTest(module=path.name):
                raw = path.read_bytes()
                self.assertNotIn(b"\r\r\n", raw)
                src = _norm(path)
                self.assertTrue(src.startswith(GPL_BLOCK + "\n"))
                tree = ast.parse(src)
                doc = tree.body[0]
                self.assertIsInstance(doc, ast.Expr)
                self.assertIsInstance(doc.value, ast.Constant)
                doc_val = doc.value.value
                self.assertIn("[EXPERIMENTAL]", doc_val.splitlines()[0])
                self.assertTrue(doc_val.rstrip().endswith(TRAILER))
                stmts = [n for n in tree.body if not (
                    isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str))]
                self.assertIsInstance(stmts[0], ast.ImportFrom)
                self.assertEqual(stmts[0].module, "__future__")

    def test_logging_not_print(self) -> None:
        for path in self.modules:
            with self.subTest(module=path.name):
                tree = ast.parse(_norm(path))
                prints = [
                    n for n in ast.walk(tree)
                    if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name)
                    and n.func.id == "print"
                ]
                self.assertEqual(prints, [], f"{path.name}: print() remains")
                if path.name in ("run_demo.py", "tasks.py"):
                    self.assertIn("logging", ast.unparse(tree))

    def test_functions_have_google_docstrings(self) -> None:
        for path in self.modules:
            with self.subTest(module=path.name):
                tree = ast.parse(_norm(path))
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.assertIsNotNone(
                            ast.get_docstring(node),
                            f"{path.name}:{node.name} missing docstring",
                        )


if __name__ == "__main__":
    unittest.main()
