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

"""H277 - ``srv/permissions.py`` has no dead imports.

Drift-recon: the row named only ``Tuple``, but ``Optional`` was equally
unused.  The AST pin requires every remaining module-level import to be
referenced, so a different dead import cannot pass unnoticed.
"""
from __future__ import annotations

import ast
import pathlib
import tempfile
import unittest

import srv
from srv.fhs import StandardProtocol
from srv.permissions import PermissionAuditResult, SrvPermissionManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "srv" / "permissions.py"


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


def _tree() -> ast.Module:
    return ast.parse(TARGET.read_text(encoding="utf-8"))


class TestPermissionsDeadImports(unittest.TestCase):

    def test_named_dead_imports_are_absent(self):
        imports = _module_imports(_tree())
        for name in ("Tuple", "Optional"):
            self.assertNotIn(name, imports, name)

    def test_every_remaining_module_level_import_is_used(self):
        tree = _tree()
        imports = _module_imports(tree)
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        unused = sorted(name for name in imports if name not in used)
        self.assertEqual(unused, [], f"unused imports in permissions.py: {unused}")

    def test_live_imports_are_present_non_vacuously(self):
        imports = _module_imports(_tree())
        for expected in ("logging", "os", "stat", "dataclass", "field", "Path", "Any", "Dict", "List", "StandardProtocol", "gate", "CAP_FS_PERMS"):
            self.assertIn(expected, imports, expected)

    def test_future_import_is_first_statement(self):
        body = [
            node
            for node in _tree().body
            if not (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            )
        ]
        self.assertIsInstance(body[0], ast.ImportFrom)
        self.assertEqual(body[0].module, "__future__")

    def test_permission_helpers_still_work(self):
        self.assertEqual(SrvPermissionManager.get_profile(StandardProtocol.WWW).name, "www")
        self.assertEqual(SrvPermissionManager.get_profile("www").name, "www")
        with tempfile.TemporaryDirectory() as tmp:
            result = SrvPermissionManager.audit_service(tmp)
            self.assertIsInstance(result, PermissionAuditResult)
            self.assertIsInstance(result.is_secure, bool)
        self.assertTrue(srv._selftest())


if __name__ == "__main__":
    unittest.main()
