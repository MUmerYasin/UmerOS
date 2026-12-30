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

"""H300 - resolve the ``/usr`` root at runtime instead of baking literal paths.

Drift-recon: H297 already removed import-time ``mkdir`` side effects, but 44
``usr/`` modules still baked literal ``/usr/...`` roots into class/module
constants and none of the active filesystem managers accepted a runtime root
argument or honoured ``UMEROS_USR_ROOT``.  The fix introduces
``core.usr_root`` (mirroring ``srv/fhs.py`` / ``sources/source_tree.py``),
rewrites root constants via ``usr_path``/``usr_str``, and rebases the 17 active
FS managers onto ``usr_root`` arg / env override on construction.  This pins:
* ``default_usr_root`` precedence and purity (no directories created).
* No literal ``/usr/...`` root-constant assignments remain in ``usr/*.py``.
* Every active FS manager accepts ``usr_root`` and redirects its path
  attributes under an explicit arg or ``UMEROS_USR_ROOT``, without creating
  anything on construction or mutating class-level defaults.
* Explicit ``bootstrap()`` provisions the rebased directory under the runtime
  root (H297 capability gate preserved).
"""
from __future__ import annotations

import ast
import importlib
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from core.capability_gate import gate
from core.usr_root import (
    DEFAULT_USR_ROOT,
    USR_ROOT_ENV_VAR,
    apply_usr_root,
    default_usr_root,
    has_usr_root_override,
    resolve_usr_root,
    usr_path,
    usr_str,
)

ROOT = pathlib.Path(__file__).resolve().parent.parent
USR = ROOT / "usr"

# module -> (class, path attributes expected under the runtime /usr root)
MANAGERS = {
    "bsd_compat_manager": ("BSDCompatManager", ["BASE_DIR"]),
    "dict_manager": ("DictManager", ["BASE_DIR"]),
    "games_data_manager": ("GamesDataManager", ["BASE_DIR"]),
    "icc_profile_manager": ("ICCProfileManager", ["BASE_DIR", "ICC_DIR"]),
    "misc_data_manager": ("MiscDataManager", ["BASE_DIR", "MAGIC_SYMLINK", "MAGIC_REAL"]),
    "nls_manager": ("NLSManager", ["BASE_DIR"]),
    "ppd_manager": ("PPDManager", ["BASE_DIR"]),
    "terminfo_manager": ("TerminfoManager", ["BASE_DIR"]),
    "tmac_manager": ("TmacManager", ["BASE_DIR"]),
    "xml_manager": ("XMLManager", ["BASE_DIR"]),
    "sendmail_manager": ("SendmailManager", ["LIB_SENDMAIL", "SBIN_SENDMAIL"]),
    "interpreter_manager": ("InterpreterManager", ["BASE_DIR"]),
    "spool_manager": ("SpoolManager", []),  # path dicts checked separately
    "dconf_manager": ("DConfManager", ["_dconf_path", "_db_path", "_profile_path"]),
    "wayland_manager": ("WaylandProtocolManager", ["_wayland_path", "_protocols_path"]),
    "xdg_manager": ("XDGSessionManager", ["_x11_path", "_wayland_path"]),
    "user_help_manager": ("UserHelpManager", ["_base_path"]),
}


class _AllowAll:
    def query(self, pid: int, cap: str) -> bool:
        return True


def _literal_usr_constants(path: pathlib.Path) -> list[str]:
    tree = ast.parse(path.read_bytes().decode("utf-8"))
    bad = []
    for node in tree.body:
        assigns = [node] if isinstance(node, ast.Assign) else (
            [x for x in node.body if isinstance(x, ast.Assign)]
            if isinstance(node, ast.ClassDef) else [])
        for a in assigns:
            for sub in ast.walk(a.value):
                if (isinstance(sub, ast.Constant)
                        and isinstance(sub.value, str)
                        and sub.value.startswith("/usr/")):
                    bad.append(ast.unparse(a))
                    break
    return bad


class TestUsrRuntimeRootH300(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_env = os.environ.pop(USR_ROOT_ENV_VAR, None)

    def tearDown(self) -> None:
        if self._saved_env is None:
            os.environ.pop(USR_ROOT_ENV_VAR, None)
        else:
            os.environ[USR_ROOT_ENV_VAR] = self._saved_env

    def test_helper_precedence_and_purity(self) -> None:
        """Env override wins; POSIX/Windows defaults; helpers never mkdir."""
        with tempfile.TemporaryDirectory() as td:
            os.environ[USR_ROOT_ENV_VAR] = td
            self.assertEqual(default_usr_root(), pathlib.Path(td))
            self.assertTrue(has_usr_root_override())
            self.assertEqual(usr_path("lib/sendmail"), pathlib.Path(td) / "lib/sendmail")
            self.assertEqual(usr_str("share/misc"), str(pathlib.Path(td) / "share/misc"))
            self.assertEqual(resolve_usr_root("F:/alt"), pathlib.Path("F:/alt"))
            self.assertFalse((pathlib.Path(td) / "lib").exists())
        os.environ.pop(USR_ROOT_ENV_VAR, None)
        self.assertFalse(has_usr_root_override())
        self.assertEqual(default_usr_root(), DEFAULT_USR_ROOT)
        with mock.patch("core.usr_root.os.name", "posix"):
            self.assertEqual(default_usr_root(), pathlib.Path("/usr"))
        with mock.patch("core.usr_root.os.name", "nt"):
            self.assertEqual(default_usr_root(), pathlib.Path.home() / ".umeros" / "usr")
        holder = type("Holder", (), {})()
        with mock.patch.object(pathlib.Path, "mkdir") as m:
            self.assertEqual(apply_usr_root(holder, {"X": "share/x"}, "F:/stage"),
                             pathlib.Path("F:/stage"))
            self.assertEqual(holder.X, pathlib.Path("F:/stage/share/x"))
        m.assert_not_called()

    def test_no_literal_usr_root_constants(self) -> None:
        """AST: no module/class constant in usr/*.py bakes a literal /usr/ path."""
        modules = sorted(USR.glob("*.py"))
        self.assertEqual(len(modules), 61)
        for path in modules:
            with self.subTest(module=path.name):
                self.assertEqual(_literal_usr_constants(path), [])

    def test_manager_signatures_accept_usr_root(self) -> None:
        """All 17 active FS managers expose a usr_root constructor parameter."""
        for stem, (cls_name, _attrs) in MANAGERS.items():
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                cls = getattr(mod, cls_name)
                self.assertIn("usr_root", inspect_sig(cls))

    def test_explicit_arg_redirects_and_never_provisions(self) -> None:
        """usr_root=... rebases every path attribute without creating dirs."""
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            with mock.patch.object(pathlib.Path, "mkdir") as mk:
                for stem, (cls_name, attrs) in MANAGERS.items():
                    with self.subTest(module=stem):
                        mod = importlib.import_module(f"usr.{stem}")
                        obj = getattr(mod, cls_name)(usr_root=root)
                        for attr in attrs:
                            val = getattr(obj, attr)
                            self.assertTrue(
                                str(val).startswith(str(root)),
                                f"{stem}.{attr} = {val} not under {root}",
                            )
                        if stem == "spool_manager":
                            for table in (obj.REQUIRED_SYMLINKS, obj.OPTIONAL_SYMLINKS):
                                for cfg in table.values():
                                    self.assertTrue(str(cfg["path"]).startswith(str(root)))
                mk.assert_not_called()

    def test_env_override_redirects_and_arg_wins(self) -> None:
        """UMEROS_USR_ROOT redirects constructed managers; explicit arg wins."""
        with tempfile.TemporaryDirectory() as env_dir, \
             tempfile.TemporaryDirectory() as arg_dir:
            os.environ[USR_ROOT_ENV_VAR] = env_dir
            mod = importlib.import_module("usr.sendmail_manager")
            obj = mod.SendmailManager()
            self.assertEqual(obj.LIB_SENDMAIL, pathlib.Path(env_dir) / "lib/sendmail")
            forced = mod.SendmailManager(usr_root=arg_dir)
            self.assertEqual(forced.LIB_SENDMAIL, pathlib.Path(arg_dir) / "lib/sendmail")
            # class-level default is never mutated by instance rebasing
            self.assertNotIn(env_dir, str(mod.SendmailManager.LIB_SENDMAIL))
            self.assertNotIn(arg_dir, str(mod.SendmailManager.LIB_SENDMAIL))

    def test_bootstrap_provisions_rebased_dir(self) -> None:
        """Explicit bootstrap() creates the rebased dir under runtime root."""
        gate.wire(_AllowAll())
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            mod = importlib.import_module("usr.dict_manager")
            obj = mod.DictManager(usr_root=root)
            obj.bootstrap()
            self.assertTrue((root / "share/dict").is_dir())


def inspect_sig(cls) -> list[str]:
    import inspect
    return list(inspect.signature(cls.__init__).parameters)


if __name__ == "__main__":
    unittest.main()
