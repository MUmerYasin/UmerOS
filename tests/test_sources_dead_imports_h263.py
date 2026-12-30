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

"""H263 - ``sources/source_tree.py`` has no dead imports.

Drift-recon: the row named only ``import shutil``, but ``import json`` was
equally unused in that module (no JSON calls; metadata uses ``asdict``).
Both are gone.  The pin is AST-based and requires every remaining module-level
import to be referenced somewhere in the module, so an inert "swap" of one
dead import for another cannot pass.
"""
from __future__ import annotations

import ast
import pathlib
import tempfile
import unittest

import sources
from sources.source_tree import SourcePackageMeta, SourceTreeManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "sources" / "source_tree.py"


def _module_imports(tree: ast.Module) -> dict[str, int]:
    found: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                found[alias.asname or alias.name.split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
            for alias in node.names:
                found[alias.asname or alias.name] = node.lineno
    return found


class TestSourceTreeDeadImports(unittest.TestCase):

    def test_named_dead_imports_are_absent(self):
        tree = ast.parse(TARGET.read_text(encoding="utf-8"))
        imports = _module_imports(tree)
        self.assertNotIn("shutil", imports)
        self.assertNotIn("json", imports)

    def test_every_remaining_module_level_import_is_used(self):
        tree = ast.parse(TARGET.read_text(encoding="utf-8"))
        imports = _module_imports(tree)
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        unused = sorted(name for name in imports if name not in used)
        self.assertEqual(unused, [], f"unused imports in source_tree.py: {unused}")

    def test_live_imports_are_present_non_vacuously(self):
        tree = ast.parse(TARGET.read_text(encoding="utf-8"))
        imports = _module_imports(tree)
        for expected in ("logging", "os", "time", "Path", "dataclass", "field", "asdict", "Optional"):
            self.assertIn(expected, imports, expected)

    def test_future_import_is_still_first_statement(self):
        tree = ast.parse(TARGET.read_text(encoding="utf-8"))
        body = [
            node
            for node in tree.body
            if not (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            )
        ]
        self.assertIsInstance(body[0], ast.ImportFrom)
        self.assertEqual(body[0].module, "__future__")
        self.assertEqual(body[0].names[0].name, "annotations")

    def test_module_still_works_without_those_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "src"
            mgr = SourceTreeManager(src_root=root)
            mgr.bootstrap()
            sample = root / "linux" / "kernel" / "main.c"
            sample.write_text("void umeros_kernel_init(void) { return; }\n", encoding="utf-8")
            matches = mgr.search_source_code("umeros_kernel_init")
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["line_number"], 1)
            packages = {p["name"] for p in mgr.list_source_packages()}
            self.assertIn("linux", packages)
        meta = SourcePackageMeta(name="demo", version="1.0", source_dir="src")
        self.assertEqual(meta.to_dict()["name"], "demo")
        self.assertIsNotNone(sources.default_src_root())
        self.assertTrue(sources._selftest())


if __name__ == "__main__":
    unittest.main()
