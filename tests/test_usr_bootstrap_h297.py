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

"""H297 - move ``/usr`` directory provisioning out of construction paths.

Ten ``usr/`` managers used to call ``BASE_DIR.mkdir(...)`` (and sibling dirs)
from ``_refresh()`` invoked by ``__init__``, creating system trees as a hidden
side effect of construction with no capability gate or opt-in.  This pins:
* Construction of every H297-row manager performs ZERO ``mkdir`` calls.
* ``__init__`` and ``_refresh`` are read-only by AST inspection.
* Explicit ``bootstrap()`` is gated by ``CAP_FS_ADMIN`` (fail-closed under
  strict gate) and is the only construction-adjacent method that provisions
  the manager's directory skeleton.
* The four row-listed ``initialize()``-only managers have in-memory ``__init__``
  and no construction-time ``mkdir`` side effects (drift-recon).
"""
from __future__ import annotations

import ast
import importlib
import pathlib
import tempfile
import unittest
from unittest import mock

from core.capability_gate import gate

# Modules actively fixed (constructor -> _refresh -> mkdir chain removed).
EDITED = {
    "bsd_compat_manager": ("BSDCompatManager", ["BASE_DIR"]),
    "dict_manager": ("DictManager", ["BASE_DIR"]),
    "games_data_manager": ("GamesDataManager", ["BASE_DIR", "SCORES_DIR"]),
    "icc_profile_manager": ("ICCProfileManager", ["BASE_DIR", "ICC_DIR"]),
    "misc_data_manager": ("MiscDataManager", ["BASE_DIR"]),
    "nls_manager": ("NLSManager", ["BASE_DIR"]),
    "ppd_manager": ("PPDManager", ["BASE_DIR"]),
    "terminfo_manager": ("TerminfoManager", ["BASE_DIR"]),
    "tmac_manager": ("TmacManager", ["BASE_DIR"]),
    "xml_manager": ("XMLManager", ["BASE_DIR"]),
}

# Row-listed modules where dirs are provisioned only by explicit initialize().
INIT_ONLY = {
    "dconf_manager": "DConfManager",
    "user_help_manager": "UserHelpManager",
    "wayland_manager": "WaylandProtocolManager",
    "xdg_manager": "XDGSessionManager",
}


class _AllowAll:
    def query(self, pid: int, cap: str) -> bool:
        return True


def _mkdir_calls(node: ast.AST) -> list[ast.Call]:
    return [
        sub for sub in ast.walk(node)
        if isinstance(sub, ast.Call)
        and isinstance(sub.func, ast.Attribute)
        and sub.func.attr == "mkdir"
    ]


def _class_node(stem: str, cls_name: str) -> ast.ClassDef:
    path = pathlib.Path("usr") / f"{stem}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return next(
        n for n in tree.body
        if isinstance(n, ast.ClassDef) and n.name == cls_name
    )


class TestUsrBootstrapH297(unittest.TestCase):
    def setUp(self) -> None:
        self._gate_state = gate.snapshot()
        gate.unwire()
        gate.set_strict(True)

    def tearDown(self) -> None:
        gate.restore(self._gate_state)

    def test_construction_never_calls_mkdir(self) -> None:
        """No H297-row manager creates a directory when constructed."""
        for stem, (cls_name, _dirs) in EDITED.items():
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                cls = getattr(mod, cls_name)
                with mock.patch.object(pathlib.Path, "mkdir") as m:
                    cls()
                m.assert_not_called()
        for stem, cls_name in INIT_ONLY.items():
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                cls = getattr(mod, cls_name)
                with mock.patch.object(pathlib.Path, "mkdir") as m:
                    cls()
                m.assert_not_called()

    def test_construction_path_is_read_only(self) -> None:
        """AST: no ``mkdir`` reachable from ``__init__`` or ``_refresh``."""
        for stem, (cls_name, _dirs) in EDITED.items():
            with self.subTest(module=stem):
                cls_node = _class_node(stem, cls_name)
                methods = {
                    n.name: n for n in cls_node.body
                    if isinstance(n, ast.FunctionDef)
                }
                self.assertIn("__init__", methods)
                self.assertIn("_refresh", methods)
                self.assertIn("bootstrap", methods)
                self.assertEqual(_mkdir_calls(methods["__init__"]), [])
                self.assertEqual(_mkdir_calls(methods["_refresh"]), [])

    def test_bootstrap_gate_precedes_mkdir(self) -> None:
        """AST: ``bootstrap()`` checks ``gate.require(CAP_FS_ADMIN)`` first."""
        for stem, (cls_name, dirs) in EDITED.items():
            with self.subTest(module=stem):
                cls_node = _class_node(stem, cls_name)
                boot = next(
                    n for n in cls_node.body
                    if isinstance(n, ast.FunctionDef) and n.name == "bootstrap"
                )
                calls = _mkdir_calls(boot)
                self.assertEqual(len(calls), len(dirs))
                require_lines = [
                    s.lineno for s in ast.walk(boot)
                    if isinstance(s, ast.Call)
                    and isinstance(s.func, ast.Attribute)
                    and s.func.attr == "require"
                    and "gate" in ast.unparse(s.func.value)
                    and "CAP_FS_ADMIN" in ast.unparse(s)
                ]
                self.assertTrue(require_lines, f"{stem}: missing gate.require")
                self.assertLess(min(require_lines), min(c.lineno for c in calls))

    def test_bootstrap_fail_closed_without_capability(self) -> None:
        """Strict gate with no trust source denies ``bootstrap()``."""
        for stem, (cls_name, _dirs) in EDITED.items():
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                cls = getattr(mod, cls_name)
                obj = cls()
                with mock.patch.object(pathlib.Path, "mkdir") as m:
                    with self.assertRaises(PermissionError):
                        obj.bootstrap()
                m.assert_not_called()

    def test_bootstrap_provisions_only_configured_dirs(self) -> None:
        """With capability granted, ``bootstrap()`` creates its configured dirs."""
        gate.wire(_AllowAll())
        for stem, (cls_name, dirs) in EDITED.items():
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                cls = getattr(mod, cls_name)
                saved = {attr: getattr(cls, attr) for attr in dirs}
                try:
                    with tempfile.TemporaryDirectory() as td:
                        root = pathlib.Path(td)
                        for idx, attr in enumerate(dirs):
                            setattr(cls, attr, root / f"dir{idx}")
                        obj = cls()
                        obj.bootstrap()
                        for attr in dirs:
                            self.assertTrue(
                                getattr(obj, attr).is_dir(),
                                f"{stem}: {attr} not created by bootstrap()",
                            )
                finally:
                    for attr, orig in saved.items():
                        setattr(cls, attr, orig)


if __name__ == "__main__":
    unittest.main()
