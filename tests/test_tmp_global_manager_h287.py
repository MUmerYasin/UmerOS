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

"""H287 - the global ``tmp`` manager singleton has no hidden init side effects.

Drift-recon: H279 already removed the ``TmpManager.__init__`` filesystem
mutation, so ``get_default_tmp_manager()`` no longer bootstraps ``/tmp`` on
first call.  The remaining gap was an unexplained lazy global singleton with
no way to opt into provisioning or reconfigure it.  Now ``bootstrap`` is an
explicit keyword-only flag, ``tmp_root`` configures first creation, a lock
guards initialization, and ``reset_default_tmp_manager()`` clears the cache.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import tmp
from tmp import manager as manager_mod

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestGlobalTmpManager(unittest.TestCase):

    def setUp(self):
        manager_mod.reset_default_tmp_manager()

    def tearDown(self):
        manager_mod.reset_default_tmp_manager()

    def test_get_default_manager_has_no_fs_side_effect(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "configured-tmp"
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(root)}):
                mgr = manager_mod.get_default_tmp_manager()
                self.assertEqual(mgr.root, root.resolve())
                self.assertFalse(root.exists())
                self.assertIs(manager_mod.get_default_tmp_manager(), mgr)
                self.assertFalse(root.exists())

    def test_bootstrap_is_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "configured-tmp"
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(root)}):
                mgr = manager_mod.get_default_tmp_manager(bootstrap=True)
                self.assertTrue((root / ".X11-unix").is_dir())
                self.assertTrue((root / "user").is_dir())
                self.assertTrue(mgr.audit_all()["fhs_compliant"])

    def test_tmp_root_and_reset_allow_reconfiguration(self):
        with tempfile.TemporaryDirectory() as t:
            first = pathlib.Path(t) / "first"
            second = pathlib.Path(t) / "second"
            m1 = manager_mod.get_default_tmp_manager(tmp_root=first)
            m2 = manager_mod.get_default_tmp_manager(tmp_root=second)
            self.assertIs(m1, m2)
            self.assertEqual(m1.root, first.resolve())
            manager_mod.reset_default_tmp_manager()
            m3 = manager_mod.get_default_tmp_manager(tmp_root=second)
            self.assertIsNot(m1, m3)
            self.assertEqual(m3.root, second.resolve())

    def test_concurrent_initialization_returns_single_instance(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "configured-tmp"
            results: list = []
            creations: list = []
            barrier = threading.Barrier(8)
            real_cls = manager_mod.TmpManager

            def slow_init(*args, **kwargs):
                time.sleep(0.05)  # widen the race window for unlocked init
                creations.append(1)
                return real_cls(*args, **kwargs)

            def worker():
                barrier.wait()
                results.append(manager_mod.get_default_tmp_manager())

            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(root)}), mock.patch.object(
                manager_mod, "TmpManager", side_effect=slow_init
            ):
                threads = [threading.Thread(target=worker) for _ in range(8)]
                for th in threads:
                    th.start()
                for th in threads:
                    th.join(timeout=10)
            self.assertEqual(len(results), 8)
            self.assertTrue(all(r is results[0] for r in results))
            self.assertEqual(len(creations), 1)
            self.assertFalse(root.exists())

    def test_helpers_create_only_requested_artifacts(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "configured-tmp"
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(root)}):
                f = manager_mod.get_temp_file(prefix="g_", suffix=".tmp")
                self.assertEqual(f.read_text(encoding="utf-8"), "")
                self.assertFalse((root / ".X11-unix").exists())
                d = manager_mod.get_temp_dir(prefix="gd_")
                self.assertTrue(d.is_dir())
                self.assertFalse((root / ".ICE-unix").exists())
                name = manager_mod.mktemp(template="gt_XXXXXXXXXX")
                self.assertTrue(name.exists())
                self.assertFalse((root / ".font-unix").exists())
                rep = manager_mod.clean_temp(max_age_seconds=0)
                self.assertIsNotNone(rep.summary())

    def test_package_exports_reset_helper(self):
        self.assertIn("reset_default_tmp_manager", tmp.__all__)
        self.assertIn("get_default_tmp_manager", tmp.__all__)
        self.assertTrue(callable(tmp.reset_default_tmp_manager))
        self.assertTrue(callable(tmp.get_default_tmp_manager))
        self.assertTrue(tmp._selftest())

    def test_clean_subprocess_get_default_manager_touches_nothing(self):
        script = (
            "import pathlib, sys\n"
            "from tmp.manager import get_default_tmp_manager\n"
            "mgr = get_default_tmp_manager()\n"
            "assert mgr.root == pathlib.Path(sys.argv[1]).resolve()\n"
            "assert not mgr.root.exists()\n"
            "print('OK')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as t:
            work = pathlib.Path(t) / "work"
            work.mkdir()
            root = pathlib.Path(t) / "configured-tmp"
            env["UMEROS_TMP_ROOT"] = str(root)
            proc = subprocess.run(
                [sys.executable, "-c", script, str(root)],
                cwd=str(work),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertIn("OK", proc.stdout)
            self.assertFalse((work / "UmerOS").exists())
            self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
