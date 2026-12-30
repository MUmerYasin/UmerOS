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

"""H107 - stdlib imports hoisted to module top; optional ``psutil`` lazy.

Drift-recon: ``datetime`` was already top-level but ``InstallLogger.record``
still did a redundant per-call ``import datetime as _dt``; ``detect_platform``
did per-call ``import multiprocessing``.  ``psutil`` was already guarded-lazy
and must stay that way.  This pins the AST import placement and runtime
behaviour of both methods.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "installer" / "installer.py"


def _func_imports(tree: ast.AST) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names: list[str] = []
            for sub in ast.walk(node):
                if isinstance(sub, ast.Import):
                    names.extend(a.name for a in sub.names)
                elif isinstance(sub, ast.ImportFrom):
                    names.append(sub.module or "")
            out[node.name] = names
    return out


class TestInstallerLazyImportsH107(unittest.TestCase):
    def test_stdlib_imports_at_module_top(self) -> None:
        tree = ast.parse(SRC.read_bytes().decode("utf-8"))
        top = set()
        for n in tree.body:
            if isinstance(n, ast.Import):
                top.update(a.name for a in n.names)
        self.assertIn("datetime", top)
        self.assertIn("multiprocessing", top)

    def test_no_per_call_stdlib_imports(self) -> None:
        tree = ast.parse(SRC.read_bytes().decode("utf-8"))
        fi = _func_imports(tree)
        self.assertNotIn("datetime", fi.get("record", []))
        self.assertNotIn("multiprocessing", fi.get("detect_platform", []))
        for fn, names in fi.items():
            with self.subTest(method=fn):
                self.assertNotIn("datetime", names)
                self.assertNotIn("multiprocessing", names)

    def test_psutil_stays_guarded_lazy(self) -> None:
        tree = ast.parse(SRC.read_bytes().decode("utf-8"))
        fi = _func_imports(tree)
        self.assertIn("psutil", fi.get("detect_platform", []))
        src = SRC.read_bytes().decode("utf-8")
        self.assertIn("except ImportError:", src)

    def test_runtime_record_and_detect_platform(self) -> None:
        import installer.installer as inst
        with __import__("tempfile").TemporaryDirectory() as td:
            logger = inst.InstallLogger(log_path=str(pathlib.Path(td) / "install.log"))
            logger.record("h107 check")
            self.assertEqual(len(logger._entries), 1)
            self.assertIn("h107 check", logger._entries[0])
            self.assertTrue(logger._entries[0].startswith("[20"))
        info = inst.UmerInstaller(interactive=False).detect_platform()
        self.assertIsInstance(info, dict)
        self.assertIn("arch", info)
        self.assertIn("python_version", info)
        self.assertIsInstance(info["cpu_count"], int)
        self.assertGreaterEqual(info["cpu_count"], 1)


if __name__ == "__main__":
    unittest.main()
