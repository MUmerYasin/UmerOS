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

"""H280 - the ``tmp`` package uses relative sibling imports and no longer
mutates ``sys.path`` on import.

Drift-recon: all modules already imported siblings relatively and
``tmp/__init__.py`` had already dropped its self-injection.  Remaining hacks:
``tmp/test_tmp.py`` inserted both the project root and its own directory at
import time, and ``permissions.py`` / ``reaper.py`` / ``tmpfs.py`` had
`except`-based fallbacks inserting the project root when ``core.*`` imports
failed.
"""
from __future__ import annotations

import ast
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = ROOT / "tmp"
SIBLING_MODULES = {
    "fhs",
    "hierarchy",
    "secure_io",
    "lockfile",
    "reaper",
    "permissions",
    "tmpfs",
    "manager",
    "cli",
    "test_tmp",
}


def _parse(path: pathlib.Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _is_main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If):
        return False
    test = node.test
    return (
        isinstance(test, ast.Compare)
        and isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


def _guarded_ids(tree: ast.Module) -> set[int]:
    ids: set[int] = set()
    for node in tree.body:
        if _is_main_guard(node):
            ids.update(id(child) for child in ast.walk(node))
    return ids


def _sys_path_mutations(tree: ast.Module) -> list[ast.AST]:
    guarded = _guarded_ids(tree)
    found: list[ast.AST] = []
    for node in ast.walk(tree):
        if id(node) in guarded:
            continue
        if isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr in {"insert", "append", "extend"}
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "path"
                and isinstance(func.value.value, ast.Name)
                and func.value.value.id == "sys"
            ):
                found.append(node)
    return found


def _absolute_sibling_imports(tree: ast.Module) -> list[str]:
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module and node.module.split(".")[0] in SIBLING_MODULES:
                bad.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in SIBLING_MODULES:
                    bad.append(alias.name)
    return bad


class TestTmpImports(unittest.TestCase):

    def test_no_absolute_sibling_imports(self):
        for path in sorted(TMP.glob("*.py")):
            self.assertEqual(_absolute_sibling_imports(_parse(path)), [], path.name)

    def test_relative_imports_are_present_non_vacuously(self):
        relative = []
        for path in sorted(TMP.glob("*.py")):
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.ImportFrom) and node.level >= 1:
                    relative.append(f"{path.name}:{node.module}")
        for expected in (
            "manager.py:fhs",
            "manager.py:hierarchy",
            "manager.py:lockfile",
            "manager.py:permissions",
            "manager.py:reaper",
            "manager.py:secure_io",
            "manager.py:tmpfs",
            "hierarchy.py:fhs",
            "reaper.py:fhs",
            "permissions.py:fhs",
            "lockfile.py:fhs",
            "secure_io.py:fhs",
            "cli.py:manager",
            "__init__.py:fhs",
        ):
            self.assertIn(expected, relative)

    def test_no_module_level_sys_path_mutation(self):
        for path in sorted(TMP.glob("*.py")):
            self.assertEqual(_sys_path_mutations(_parse(path)), [], path.name)

    def test_test_tmp_has_no_tmp_dir_self_injection(self):
        path = TMP / "test_tmp.py"
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        self.assertNotIn("_tmp_dir", text)
        self.assertEqual(_sys_path_mutations(tree), [])
        guarded = _guarded_ids(tree)
        guarded_inserts = [
            node
            for node in ast.walk(tree)
            if id(node) in guarded
            and isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "insert"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "path"
        ]
        self.assertEqual(len(guarded_inserts), 1)
        self.assertIn("_root_dir", ast.unparse(guarded_inserts[0].args[1]))

    def test_core_guards_import_directly_without_fallbacks(self):
        for name, symbol in (("permissions.py", "CAP_FS_PERMS"), ("reaper.py", "CAP_REAPER")):
            text = (TMP / name).read_text(encoding="utf-8")
            self.assertIn(f"from core.capability_gate import gate, {symbol}", text)
            self.assertNotIn("standalone fallback", text)
            self.assertNotIn("_proj = os.path.dirname", text)
        text = (TMP / "tmpfs.py").read_text(encoding="utf-8")
        self.assertIn("from core.path_guard import safe_join, PathTraversalError", text)
        self.assertNotIn("standalone fallback", text)
        self.assertNotIn("_proj = os.path.dirname", text)

    def test_clean_interpreter_imports_without_touching_sys_path(self):
        script = (
            "import pathlib, sys\n"
            "root = pathlib.Path(sys.argv[1]).resolve()\n"
            "before = list(sys.path)\n"
            "import tmp\n"
            "import tmp.permissions\n"
            "import tmp.reaper\n"
            "import tmp.tmpfs\n"
            "import tmp.test_tmp\n"
            "import tmp.cli\n"
            "after = list(sys.path)\n"
            "assert after == before, (before, after)\n"
            "assert str(root / 'tmp') not in sys.path\n"
            "for bare in ('fhs', 'hierarchy', 'secure_io', 'lockfile', 'reaper',\n"
            "             'permissions', 'tmpfs', 'manager', 'cli'):\n"
            "    assert bare not in sys.modules, bare\n"
            "    assert 'tmp.' + bare in sys.modules, bare\n"
            "assert callable(tmp.permissions.gate.require)\n"
            "assert callable(tmp.reaper.gate.require)\n"
            "assert callable(tmp.tmpfs.safe_join)\n"
            "assert tmp.test_tmp.__package__ == 'tmp'\n"
            "print('OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as t:
            proc = subprocess.run(
                [sys.executable, "-c", script, str(ROOT)],
                cwd=t,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn("OK", proc.stdout)

    def test_standalone_script_still_runs(self):
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as t:
            proc = subprocess.run(
                [sys.executable, str(TMP / "test_tmp.py")],
                cwd=t,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn("0 FAILED", proc.stdout)


if __name__ == "__main__":
    unittest.main()
