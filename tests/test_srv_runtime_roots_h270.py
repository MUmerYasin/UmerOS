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

"""H270 - srv roots are resolved at runtime and constructors do not mutate disk.

Drift-recon: ``fhs.py``, ``backup.py`` and ``manager.py`` hardcoded cwd-relative
Windows paths; ``SrvHierarchy.__init__``, ``SrvBackupManager.__init__`` and
``SrvManager.__init__`` all created directories (the latter also ran
``auto_discover``).  Defaults now come from env vars at call time, directory
creation is explicit, and discovery is an explicit call.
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

import srv
from srv import backup as backup_mod
from srv import fhs, manager
from srv.backup import SrvBackupManager
from srv.hierarchy import SrvHierarchy
from srv.manager import SrvManager

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _fake_os(name: str, environ: dict[str, str]) -> types.SimpleNamespace:
    return types.SimpleNamespace(name=name, environ=environ)


class TestRuntimeRoots(unittest.TestCase):

    def test_no_hardcoded_workstation_paths(self):
        for name in ("fhs.py", "backup.py", "manager.py"):
            text = (ROOT / "srv" / name).read_text(encoding="utf-8")
            for bad in ("UmerOS/srv", "UmerOS/var/backups/srv", "UmerOS/srv/registry.json"):
                self.assertNotIn(bad, text, f"{name}: {bad}")

    def test_env_vars_override_all_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            env = {
                "UMEROS_SRV_ROOT": str(base / "srv"),
                "UMEROS_SRV_BACKUP_DIR": str(base / "backups"),
                "UMEROS_SRV_REGISTRY": str(base / "registry.json"),
            }
            with mock.patch.dict(os.environ, env):
                self.assertEqual(fhs.default_srv_root(), base / "srv")
                self.assertEqual(backup_mod.default_backup_dir(), base / "backups")
                self.assertEqual(manager.default_registry_path(), base / "registry.json")

    def test_env_vars_expand_user(self):
        with mock.patch.dict(os.environ, {"UMEROS_SRV_ROOT": "~/my-srv"}):
            self.assertEqual(fhs.default_srv_root(), pathlib.Path.home() / "my-srv")

    def test_posix_and_windows_fallbacks(self):
        env: dict[str, str] = {}
        with mock.patch.object(fhs, "os", _fake_os("posix", env)):
            self.assertEqual(fhs.default_srv_root(), pathlib.Path("/srv"))
        with mock.patch.object(backup_mod, "os", _fake_os("posix", env)):
            self.assertEqual(backup_mod.default_backup_dir(), pathlib.Path("/var/backups/srv"))
        with mock.patch.object(manager, "os", _fake_os("posix", env)), mock.patch.object(
            fhs, "os", _fake_os("posix", env)
        ):
            self.assertEqual(manager.default_registry_path(), pathlib.Path("/srv/registry.json"))

        with mock.patch.object(fhs, "os", _fake_os("nt", env)):
            self.assertEqual(fhs.default_srv_root(), pathlib.Path.home() / ".umeros" / "srv")
        with mock.patch.object(backup_mod, "os", _fake_os("nt", env)):
            self.assertEqual(
                backup_mod.default_backup_dir(),
                pathlib.Path.home() / ".umeros" / "var" / "backups" / "srv",
            )
        with mock.patch.object(manager, "os", _fake_os("nt", env)), mock.patch.object(
            fhs, "os", _fake_os("nt", env)
        ):
            self.assertEqual(
                manager.default_registry_path(),
                pathlib.Path.home() / ".umeros" / "srv" / "registry.json",
            )

    def test_resolution_happens_at_construction_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = pathlib.Path(tmp) / "first"
            second = pathlib.Path(tmp) / "second"
            with mock.patch.dict(os.environ, {"UMEROS_SRV_ROOT": str(first)}):
                m1 = SrvManager()
                h1 = SrvHierarchy()
                b1 = SrvBackupManager()
            with mock.patch.dict(os.environ, {"UMEROS_SRV_ROOT": str(second)}):
                m2 = SrvManager()
                h2 = SrvHierarchy()
                b2 = SrvBackupManager()
        for a, b in ((m1, m2), (h1, h2), (b1, b2)):
            self.assertEqual(a.root if hasattr(a, "root") else a.srv_root, first.resolve())
            self.assertEqual(b.root if hasattr(b, "root") else b.srv_root, second.resolve())

    def test_validators_use_runtime_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "srv"
            inside = root / "www" / "html"
            with mock.patch.dict(os.environ, {"UMEROS_SRV_ROOT": str(root)}):
                result = fhs.FHSValidator.validate_service_path(inside)
                scheme, proto = fhs.FHSValidator.classify_path(inside)
            self.assertTrue(result.is_compliant, result.violations)
            self.assertEqual(proto, "www")

    def test_package_exports_resolvers(self):
        self.assertTrue(callable(srv.default_srv_root))
        self.assertTrue(callable(srv.default_backup_dir))
        self.assertTrue(callable(srv.default_registry_path))
        self.assertTrue(srv._selftest())


class TestNoInitSideEffects(unittest.TestCase):

    def test_hierarchy_construction_creates_nothing_but_bootstrap_does(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "srv"
            hier = SrvHierarchy(root)
            self.assertEqual(hier.root, root.resolve())
            self.assertFalse(root.exists())
            hier.bootstrap()
            self.assertTrue((root / "www" / "html").is_dir())

    def test_backup_construction_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            backup_dir = pathlib.Path(tmp) / "backups"
            srv_root = pathlib.Path(tmp) / "srv"
            mgr = SrvBackupManager(backup_dir=backup_dir, srv_root=srv_root)
            self.assertFalse(backup_dir.exists())
            self.assertFalse(srv_root.exists())

    def test_backup_creation_creates_its_directory_explicitly(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            source = base / "www"
            source.mkdir()
            (source / "index.html").write_text("ok", encoding="utf-8")
            backup_dir = base / "backups"
            mgr = SrvBackupManager(backup_dir=backup_dir, srv_root=base / "srv")
            self.assertFalse(backup_dir.exists())
            archive = mgr.create_backup(source, "www")
            self.assertTrue(backup_dir.exists())
            self.assertTrue(archive.exists())

    def test_manager_construction_creates_nothing_and_defers_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "srv"
            (root / "www").mkdir(parents=True)
            mgr = SrvManager(srv_root=root, registry_path=root / "registry.json")
            self.assertEqual(list(mgr.list_services()), [])
            self.assertFalse((root / "registry.json").exists())
            self.assertFalse((root / ".backups").exists())
            discovered = mgr.auto_discover()
            self.assertIn("www", discovered)
            self.assertIn("www", mgr.list_services())

    def test_cli_summary_does_not_create_default_trees(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp) / "work"
            work.mkdir()
            root = pathlib.Path(tmp) / "configured-srv"
            env["UMEROS_SRV_ROOT"] = str(root)
            proc = subprocess.run(
                [sys.executable, "-c", "from srv.cli import main; assert main(['summary']) == 0"],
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
