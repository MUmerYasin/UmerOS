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

"""H279 - tmp roots are resolved at runtime and constructors do not mutate disk.

Drift-recon: ``fhs.py`` hardcoded ``Path("UmerOS/tmp")`` on Windows;
``TmpHierarchy.__init__`` and ``TmpManager.__init__`` created directories
(and chmod'd them / bootstrapped socket skeletons) on construction, and
``get_default_tmp_manager()`` triggered that on first call.  The root now
comes from ``UMEROS_TMP_ROOT`` at call time, directory creation is explicit,
and construction is side-effect-free.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import tmp
from tmp import fhs, manager
from tmp.hierarchy import TmpHierarchy
from tmp.lockfile import ProcessLock
from tmp.manager import TmpManager
from tmp.permissions import TmpPermissionManager
from tmp.reaper import TmpReaper
from tmp.secure_io import SecureIO

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _fake_os(name: str, environ: dict[str, str]) -> types.SimpleNamespace:
    return types.SimpleNamespace(name=name, environ=environ)


class TestRuntimeRoots(unittest.TestCase):

    def test_no_hardcoded_workstation_paths(self):
        for path in sorted((ROOT / "tmp").glob("*.py")):
            self.assertNotIn("UmerOS/tmp", path.read_text(encoding="utf-8"), path.name)

    def test_env_var_overrides_default(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t)
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(base / "scratch")}):
                self.assertEqual(fhs.default_tmp_root(), base / "scratch")
                self.assertEqual(TmpHierarchy().root, (base / "scratch").resolve())
                self.assertEqual(TmpManager().root, (base / "scratch").resolve())

    def test_env_var_expands_user(self):
        with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": "~/my-tmp"}):
            self.assertEqual(fhs.default_tmp_root(), pathlib.Path.home() / "my-tmp")

    def test_posix_and_windows_fallbacks(self):
        env: dict[str, str] = {}
        with mock.patch.object(fhs, "os", _fake_os("posix", env)):
            self.assertEqual(fhs.default_tmp_root(), pathlib.Path("/tmp"))
        with mock.patch.object(fhs, "os", _fake_os("nt", env)):
            self.assertEqual(fhs.default_tmp_root(), pathlib.Path.home() / ".umeros" / "tmp")

    def test_resolution_happens_at_call_time(self):
        with tempfile.TemporaryDirectory() as t:
            first = pathlib.Path(t) / "first"
            second = pathlib.Path(t) / "second"
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(first)}):
                m1, h1, r1 = TmpManager(), TmpHierarchy(), TmpReaper()
                l1 = ProcessLock("a")
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(second)}):
                m2, h2, r2 = TmpManager(), TmpHierarchy(), TmpReaper()
                l2 = ProcessLock("a")
        for a, b in ((m1, m2), (h1, h2), (r1, r2), (l1, l2)):
            self.assertEqual(a.root if hasattr(a, "root") else a.tmp_root, first.resolve())
            self.assertEqual(b.root if hasattr(b, "root") else b.tmp_root, second.resolve())

    def test_explicit_root_takes_precedence_over_env(self):
        with tempfile.TemporaryDirectory() as t:
            explicit = pathlib.Path(t) / "explicit"
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(pathlib.Path(t) / "env")}):
                self.assertEqual(TmpHierarchy(explicit).root, explicit.resolve())
                self.assertEqual(TmpManager(tmp_root=explicit).root, explicit.resolve())

    def test_validators_and_secure_io_use_runtime_root(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "configured-tmp"
            root.mkdir(parents=True)
            os.chmod(root, 0o1777)
            with mock.patch.dict(os.environ, {"UMEROS_TMP_ROOT": str(root)}):
                self.assertEqual(fhs.FHSValidator.validate_tmp_root(), fhs.FHSValidator.validate_tmp_root(root))
                self.assertTrue(fhs.FHSValidator.validate_tmp_root().is_compliant)
                self.assertTrue(TmpPermissionManager.audit_security().is_secure)
                created = SecureIO.create_temp_file(prefix="env_")
                self.assertEqual(created.parent, root.resolve())
                self.assertEqual(ProcessLock("p").tmp_root, root.resolve())

    def test_package_exports_resolvers(self):
        self.assertEqual(tmp.TMP_ROOT_ENV_VAR, fhs.TMP_ROOT_ENV_VAR)
        self.assertTrue(callable(tmp.default_tmp_root))
        self.assertEqual(tmp.default_tmp_root(), fhs.default_tmp_root())
        self.assertIsInstance(fhs.DEFAULT_TMP_ROOT, pathlib.Path)
        self.assertTrue(tmp._selftest())


class TestNoInitSideEffects(unittest.TestCase):

    def test_hierarchy_construction_creates_nothing_but_bootstrap_does(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "tmp"
            hier = TmpHierarchy(root)
            self.assertEqual(hier.root, root.resolve())
            self.assertFalse(root.exists())
            self.assertEqual(hier.list_entries(), [])
            self.assertEqual(hier.get_stats()["total_files"], 0)
            created = hier.bootstrap()
            self.assertTrue((root / ".X11-unix").is_dir())
            self.assertTrue((root / "user").is_dir())
            self.assertIn("root", created)

    def test_manager_construction_creates_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "tmp"
            mgr = TmpManager(tmp_root=root)
            self.assertEqual(mgr.root, root.resolve())
            self.assertFalse(root.exists())
            self.assertEqual(mgr.list_locks(), [])
            self.assertEqual(mgr.get_summary()["total_files"], 0)
            self.assertFalse(mgr.audit_all()["fhs_compliant"])

    def test_manager_creation_methods_create_at_point_of_use(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "tmp"
            mgr = TmpManager(tmp_root=root)
            f = mgr.create_temp_file(content="data")
            self.assertTrue(root.exists())
            self.assertEqual(f.read_text(encoding="utf-8"), "data")

    def test_manager_bootstrap_is_explicit(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "tmp"
            mgr = TmpManager(tmp_root=root)
            self.assertFalse(root.exists())
            mgr.hierarchy.bootstrap()
            self.assertTrue((root / ".ICE-unix").is_dir())
            self.assertTrue(mgr.audit_all()["fhs_compliant"])

    def test_cli_summary_does_not_create_default_trees(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as t:
            work = pathlib.Path(t) / "work"
            work.mkdir()
            root = pathlib.Path(t) / "configured-tmp"
            env["UMEROS_TMP_ROOT"] = str(root)
            proc = subprocess.run(
                [sys.executable, "-c", "from tmp.cli import main; assert main(['summary']) == 0"],
                cwd=str(work),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            self.assertFalse((work / "UmerOS").exists())
            self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
