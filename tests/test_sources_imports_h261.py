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

"""H261 - the ``sources`` package imports its siblings relatively and never
mutates ``sys.path`` on import.

Drift-recon: every ``sources/*.py`` module and ``sources/__init__.py`` already
used relative imports (``from .bibliography import ...``) and the package had
already dropped its self-injection.  Only ``sources/test_sources.py`` still
inserted both its own directory and the project root at ``sys.path[0]`` on
import.  The project-root insert is only needed for the documented standalone
``python sources/test_sources.py`` entry point, so it now lives inside the
``if __name__ == "__main__":`` guard; the ``sources/`` self-injection is gone.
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
SOURCES = ROOT / "sources"

SIBLING_MODULES = {
    "bibliography",
    "cli",
    "glossary",
    "manager",
    "signals",
    "source_tree",
    "specs_parser",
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


def _main_guard_nodes(tree: ast.Module) -> set[int]:
    ids: set[int] = set()
    for node in tree.body:
        if _is_main_guard(node):
            for child in ast.walk(node):
                ids.add(id(child))
    return ids


def _sys_path_mutations(tree: ast.Module) -> list[ast.AST]:
    """Calls/assignments that mutate ``sys.path`` outside the __main__ guard."""
    guarded = _main_guard_nodes(tree)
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
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr == "path"
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "sys"
                ):
                    found.append(node)
    return found


def _absolute_sibling_imports(tree: ast.Module) -> list[str]:
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level != 0 or not node.module:
                continue
            top = node.module.split(".")[0]
            if top in SIBLING_MODULES or top == "test_sources":
                bad.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in SIBLING_MODULES or top == "test_sources":
                    bad.append(alias.name)
    return bad


class TestSourcesImports(unittest.TestCase):

    def test_all_sources_modules_use_relative_sibling_imports(self):
        for path in sorted(SOURCES.glob("*.py")):
            tree = _parse(path)
            self.assertEqual(
                _absolute_sibling_imports(tree),
                [],
                f"{path.name} imports siblings by bare absolute name",
            )

    def test_relative_imports_are_actually_present(self):
        # Non-vacuity: the package and its siblings really do import each other
        # relatively, so the scan above is not passing on an empty set.
        relative: list[str] = []
        for path in sorted(SOURCES.glob("*.py")):
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.ImportFrom) and node.level >= 1:
                    relative.append(f"{path.name}:{node.module}")
        for expected in (
            "manager.py:bibliography",
            "manager.py:glossary",
            "manager.py:signals",
            "manager.py:specs_parser",
            "manager.py:source_tree",
            "cli.py:manager",
            "__init__.py:bibliography",
            "__init__.py:manager",
        ):
            self.assertIn(expected, relative)

    def test_no_module_level_sys_path_mutation_in_sources(self):
        for path in sorted(SOURCES.glob("*.py")):
            mutations = _sys_path_mutations(_parse(path))
            self.assertEqual(
                mutations,
                [],
                f"{path.name} mutates sys.path outside the __main__ guard",
            )

    def test_test_sources_has_no_src_dir_self_injection(self):
        path = SOURCES / "test_sources.py"
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        self.assertNotIn("_src_dir", text)
        self.assertEqual(_sys_path_mutations(tree), [])
        # The only sys.path mutation is the project-root insert inside the
        # standalone entry point.
        guarded = _main_guard_nodes(tree)
        guarded_calls = [
            node
            for node in ast.walk(tree)
            if id(node) in guarded
            and isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "insert"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "path"
        ]
        self.assertEqual(len(guarded_calls), 1)
        # ...and it inserts the project root, never the sources directory.
        arg = guarded_calls[0].args[1]
        self.assertIsInstance(arg, ast.Call)
        self.assertEqual(ast.unparse(arg.func), "str")
        self.assertEqual(ast.unparse(arg.args[0]), "_root_dir")

    def test_importing_sources_does_not_touch_sys_path_or_leak_bare_names(self):
        script = (
            "import pathlib, sys\n"
            "root = pathlib.Path(sys.argv[1]).resolve()\n"
            "before = list(sys.path)\n"
            "import sources\n"
            "import sources.test_sources\n"
            "after = list(sys.path)\n"
            "assert after == before, (before, after)\n"
            "assert str(root / 'sources') not in sys.path\n"
            "for bare in ('bibliography', 'signals', 'glossary', 'manager',\n"
            "             'specs_parser', 'source_tree'):\n"
            "    assert bare not in sys.modules, bare\n"
            "    assert 'sources.' + bare in sys.modules, bare\n"
            "assert sources.__package__ == 'sources'\n"
            "assert sources.test_sources.__package__ == 'sources'\n"
            "assert sources.manager.__name__ == 'sources.manager'\n"
            "print('OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-c", script, str(ROOT)],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn("OK", proc.stdout)

    def test_sources_imports_as_proper_subpackage_from_clean_interpreter(self):
        script = (
            "import sys\n"
            "import sources\n"
            "assert 'sources' in sources.__package__ or sources.__package__ == 'sources'\n"
            "from sources import SourcesManager, SignalDispatcher\n"
            "from sources.bibliography import BibliographyRegistry\n"
            "assert SourcesManager.__module__ == 'sources.manager'\n"
            "assert BibliographyRegistry.__module__ == 'sources.bibliography'\n"
            "print('OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-c", script],
                cwd=tmp,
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
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(SOURCES / "test_sources.py")],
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
