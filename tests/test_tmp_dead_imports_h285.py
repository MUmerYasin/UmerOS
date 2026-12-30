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

"""H285 - no dead imports across ``tmp/*.py``.

Drift-recon: the row named `shutil` in `hierarchy.py`/`reaper.py`/`manager.py`/
`test_tmp.py`, `json` in `test_tmp.py`, and `Tuple` in `secure_io.py`/
`hierarchy.py`/`fhs.py`.  An AST scan found many more dead imports across the
folder (`enum`/`Any`/`Dict`/`Optional` in `fhs.py`, `dataclass`/`field`/
`Optional`/`Set` in `hierarchy.py`, `os`/`shutil`/`time`/`Union` and five dead
re-exports in `manager.py`, `Any`/`Dict` in `reaper.py`, `Any`/`Callable`/
`Generator`/`stat` in `secure_io.py`, `Optional`/`io`/`os` in `tmpfs.py`,
`json`/`Path` in `cli.py`, `Optional` in `permissions.py`).  All are gone; the
AST pin requires every remaining module-level import to be referenced.
"""
from __future__ import annotations

import ast
import pathlib
import tempfile
import unittest

import tmp
from tmp.hierarchy import TmpHierarchy
from tmp.manager import TmpManager
from tmp.tmpfs import TmpFS

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = ROOT / "tmp"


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


def _used_names(tree: ast.Module) -> set[str]:
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    return used


class TestTmpDeadImports(unittest.TestCase):

    def test_named_dead_imports_are_absent(self):
        expected = {
            "hierarchy.py": ("shutil", "Tuple", "dataclass", "field", "Optional", "Set"),
            "reaper.py": ("shutil", "Any", "Dict"),
            "manager.py": ("shutil", "os", "time", "Union", "FHSValidationResult",
                           "PROTECTED_SOCKET_DIRS", "SecureTempDir", "SecureTempFile",
                           "TmpSecurityAuditResult"),
            "test_tmp.py": ("json", "shutil"),
            "secure_io.py": ("Tuple", "Any", "Callable", "Generator", "stat"),
            "fhs.py": ("Tuple", "enum", "Any", "Dict", "Optional"),
        }
        for name, dead in expected.items():
            imports = _module_imports(ast.parse((TMP / name).read_text(encoding="utf-8")))
            for symbol in dead:
                self.assertNotIn(symbol, imports, f"{name}: {symbol}")

    def test_every_remaining_module_level_import_is_used_folder_wide(self):
        for path in sorted(TMP.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            imports = _module_imports(tree)
            used = _used_names(tree)
            unused = sorted(name for name in imports if name not in used)
            self.assertEqual(unused, [], f"unused imports in {path.name}: {unused}")

    def test_live_imports_are_present_non_vacuously(self):
        expected = {
            "secure_io.py": ("shutil", "secrets", "os", "Path"),
            "hierarchy.py": ("os", "stat", "Path", "FHSValidator", "default_tmp_root"),
            "manager.py": ("logging", "TmpHierarchy", "TmpReaper", "ProcessLock",
                           "TmpPermissionManager", "SecureIO", "TmpFS", "default_tmp_root"),
            "fhs.py": ("os", "stat", "Path", "List", "Set"),
            "test_tmp.py": ("os", "sys", "Path", "tempfile"),
            "reaper.py": ("logging", "os", "default_tmp_root", "PROTECTED_SOCKET_DIRS"),
            "permissions.py": ("gate", "CAP_FS_PERMS", "default_tmp_root"),
            "tmpfs.py": ("safe_join", "PathTraversalError", "logging"),
        }
        for name, live in expected.items():
            imports = _module_imports(ast.parse((TMP / name).read_text(encoding="utf-8")))
            for symbol in live:
                self.assertIn(symbol, imports, f"{name}: {symbol}")

    def test_future_import_is_still_first_statement(self):
        for path in sorted(TMP.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            body = [
                node
                for node in tree.body
                if not (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                )
            ]
            self.assertIsInstance(body[0], ast.ImportFrom, path.name)
            self.assertEqual(body[0].module, "__future__", path.name)
            self.assertEqual(body[0].names[0].name, "annotations", path.name)

    def test_live_behaviour_still_works(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "tmp"
            mgr = TmpManager(tmp_root=root)
            self.assertFalse(root.exists())
            hier = TmpHierarchy(root)
            hier.bootstrap()
            self.assertTrue((root / ".X11-unix").is_dir())
            f = mgr.create_temp_file(content="payload")
            self.assertEqual(f.read_text(encoding="utf-8"), "payload")
            tfs = TmpFS()
            tfs.write_file("a.bin", b"RAM")
            self.assertEqual(tfs.read_file("a.bin"), b"RAM")
        self.assertTrue(tmp._selftest())


if __name__ == "__main__":
    unittest.main()
