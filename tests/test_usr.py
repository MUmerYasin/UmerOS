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

"""H302 - comprehensive ``usr/`` baseline + live-manager suite against a tmp root.

Drift-recon: ``from __future__ import annotations``, module docstrings, type
hints, and lazy ``import shutil`` were already clean (H298/H299).  The live
gaps were missing ``__all__`` and ``_selftest()`` on all 60 submodules and the
absence of a ``test_usr.py`` exercising LIVE managers against a tmp root.  This
module pins the per-file baseline and drives real manager lifecycles entirely
beneath ``UMEROS_USR_ROOT``/``usr_root`` (never the host ``/usr``).
"""
from __future__ import annotations

import ast
import importlib
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from core.capability_gate import gate

ROOT = pathlib.Path(__file__).resolve().parent.parent
USR = ROOT / "usr"
MODULES = sorted(p.stem for p in USR.glob("*.py"))

BOOTSTRAP = [
    ("dict_manager", "DictManager"),
    ("games_data_manager", "GamesDataManager"),
    ("icc_profile_manager", "ICCProfileManager"),
    ("nls_manager", "NLSManager"),
    ("ppd_manager", "PPDManager"),
    ("terminfo_manager", "TerminfoManager"),
    ("tmac_manager", "TmacManager"),
    ("xml_manager", "XMLManager"),
    ("bsd_compat_manager", "BSDCompatManager"),
    ("misc_data_manager", "MiscDataManager"),
]


class _AllowAll:
    def query(self, pid: int, cap: str) -> bool:
        return True


class TestUsrBaselineH302(unittest.TestCase):
    def test_all_modules_declare_all_and_selftest(self) -> None:
        for name in MODULES:
            with self.subTest(module=name):
                mod = importlib.import_module(f"usr.{name}")
                self.assertIsInstance(mod.__all__, list)
                self.assertTrue(mod.__all__, f"{name}: empty __all__")
                self.assertTrue(callable(mod._selftest))
                tree = ast.parse((USR / f"{name}.py").read_bytes().decode("utf-8"))
                public_classes = {
                    n.name for n in tree.body
                    if isinstance(n, ast.ClassDef) and not n.name.startswith("_")
                }
                self.assertTrue(
                    public_classes.issubset(set(mod.__all__)),
                    f"{name}: __all__ missing classes {public_classes - set(mod.__all__)}",
                )

    def test_every_module_selftest_passes(self) -> None:
        for name in MODULES:
            with self.subTest(module=name):
                mod = importlib.import_module(f"usr.{name}")
                self.assertTrue(mod._selftest(), f"{name}: _selftest failed")

    def test_no_lazy_shutil_imports(self) -> None:
        """AST: no module imports shutil lazily inside a function body."""
        for path in sorted(USR.glob("*.py")):
            with self.subTest(module=path.name):
                tree = ast.parse(path.read_bytes().decode("utf-8"))
                hits = [
                    n for fn in ast.walk(tree)
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for n in ast.walk(fn)
                    if isinstance(n, ast.Import)
                    and any(a.name == "shutil" for a in n.names)
                ]
                self.assertEqual(hits, [])

    def test_package_selftest_cli(self) -> None:
        res = subprocess.run(
            [sys.executable, "-c", "import usr, sys; sys.exit(0 if usr._selftest() else 1)"],
            capture_output=True, text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), timeout=60,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


class TestUsrLiveManagersH302(unittest.TestCase):
    def setUp(self) -> None:
        self._gate_state = gate.snapshot()
        gate.wire(_AllowAll())
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        gate.restore(self._gate_state)

    def test_sendmail_lifecycle_under_tmp_root(self) -> None:
        mod = importlib.import_module("usr.sendmail_manager")
        mgr = mod.SendmailManager(usr_root=self.root)
        lib = self.root / "lib/sendmail"
        self.assertEqual(mgr.LIB_SENDMAIL, lib)
        lib.parent.mkdir(parents=True, exist_ok=True)
        target = self.root / "sbin/sendmail"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("#!/bin/sh\n", encoding="utf-8")
        self.assertFalse(mgr.has_lib_sendmail())
        self.assertIsInstance(mgr.get_status(), dict)
        self.assertTrue(mgr.create_sendmail_symlink(str(target)))
        self.assertTrue(lib.is_symlink())
        self.assertTrue(mgr.has_lib_sendmail())
        self.assertTrue(mgr.remove_sendmail_symlink())
        self.assertFalse(lib.is_symlink())

    def test_bootstrap_and_refresh_all_ten_managers(self) -> None:
        for stem, cls_name in BOOTSTRAP:
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                obj = getattr(mod, cls_name)(usr_root=self.root)
                obj.bootstrap()
                self.assertIsInstance(obj.get_status(), dict)
                # read-only refresh against the empty tmp skeleton must succeed
                if hasattr(obj, "_refresh"):
                    obj._refresh()
                self.assertIsInstance(obj.list_entries() if hasattr(obj, "list_entries")
                                      else obj.get_status(), (list, dict))

    def test_misc_file_lifecycle_under_tmp_root(self) -> None:
        mod = importlib.import_module("usr.misc_data_manager")
        mgr = mod.MiscDataManager(usr_root=self.root)
        self.assertEqual(mgr.BASE_DIR, self.root / "share/misc")
        mgr.bootstrap()
        self.assertIsNotNone(mgr.create_misc_file("units.lib"))
        self.assertTrue((self.root / "share/misc/units.lib").is_file())
        self.assertTrue(mgr.delete_misc_file("units.lib"))
        self.assertFalse((self.root / "share/misc/units.lib").exists())

    def test_init_only_managers_under_tmp_root(self) -> None:
        for stem, cls_name in [
            ("dconf_manager", "DConfManager"),
            ("wayland_manager", "WaylandProtocolManager"),
            ("xdg_manager", "XDGSessionManager"),
            ("user_help_manager", "UserHelpManager"),
        ]:
            with self.subTest(module=stem):
                mod = importlib.import_module(f"usr.{stem}")
                obj = getattr(mod, cls_name)(usr_root=self.root)
                self.assertTrue(obj.initialize())
                for val in vars(obj).values():
                    if isinstance(val, pathlib.Path):
                        self.assertTrue(str(val).startswith(str(self.root)), val)

    def test_simulated_kernel_managers_in_memory(self) -> None:
        from usr.io_uring import IOUringManager, IOSQE, IOUringOp
        from usr.landlock import LandlockManager
        from usr.seccomp import SeccompManager

        uring = IOUringManager()
        fd = uring.setup()
        uring.submit(fd, IOSQE(opcode=IOUringOp.IORING_OP_NOP, user_data=7))
        cqes = uring.wait(fd, 1)
        self.assertEqual(cqes[0].user_data, 7)
        self.assertEqual(uring.shutdown(fd), 0)

        ll = LandlockManager()
        rsid = ll.create_ruleset({"handled_access_fs": 1})
        self.assertGreaterEqual(rsid, 1)
        self.assertIsInstance(SeccompManager(), object)


if __name__ == "__main__":
    unittest.main()
