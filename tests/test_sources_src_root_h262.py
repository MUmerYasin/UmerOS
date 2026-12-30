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

"""H262 - the source-tree root is resolved at runtime and constructing a
manager never creates directories on disk.

Drift-recon: ``source_tree.py`` hardcoded ``Path("UmerOS/usr/src")`` on
Windows (a cwd-relative path tied to one workstation) and
``SourceTreeManager.__init__`` unconditionally ran ``mkdir(parents=True,
exist_ok=True)``, so merely building ``SourcesManager()`` silently created
that tree.  The default now resolves from ``UMEROS_SRC_ROOT`` (then a per-user
Windows path, then ``/usr/src``) at construction time, and directory creation
happens only in an explicit ``bootstrap()`` call.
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

from sources import SRC_ROOT_ENV_VAR, SourcesManager, default_src_root
from sources import source_tree
from sources.source_tree import SourceTreeManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_TREE = ROOT / "sources" / "source_tree.py"


def _fake_os(name: str, environ: dict[str, str]) -> types.SimpleNamespace:
    return types.SimpleNamespace(name=name, environ=environ)


class TestRuntimeSrcRoot(unittest.TestCase):

    def test_no_hardcoded_workstation_path(self):
        text = SOURCE_TREE.read_text(encoding="utf-8")
        self.assertNotIn("UmerOS/usr/src", text)
        self.assertNotIn('Path("UmerOS', text)
        self.assertNotIn("Path('UmerOS", text)

    def test_package_exports_env_var_name_and_resolver(self):
        self.assertEqual(SRC_ROOT_ENV_VAR, "UMEROS_SRC_ROOT")
        self.assertTrue(callable(default_src_root))

    def test_env_var_overrides_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "custom-src"
            with mock.patch.dict(os.environ, {SRC_ROOT_ENV_VAR: str(target)}):
                self.assertEqual(default_src_root(), target)

    def test_env_var_expands_user(self):
        with mock.patch.dict(os.environ, {SRC_ROOT_ENV_VAR: "~/umeros-src"}):
            self.assertEqual(default_src_root(), pathlib.Path.home() / "umeros-src")

    def test_posix_fallback_is_usr_src(self):
        env: dict[str, str] = {}
        with mock.patch.object(source_tree, "os", _fake_os("posix", env)):
            self.assertEqual(default_src_root(), pathlib.Path("/usr/src"))

    def test_windows_fallback_is_per_user_not_cwd_relative(self):
        env: dict[str, str] = {}
        with mock.patch.object(source_tree, "os", _fake_os("nt", env)):
            resolved = default_src_root()
        self.assertTrue(resolved.is_absolute(), resolved)
        self.assertEqual(resolved, pathlib.Path.home() / ".umeros" / "usr" / "src")
        self.assertNotEqual(resolved, pathlib.Path("UmerOS/usr/src"))

    def test_src_root_resolved_at_call_time_not_import_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = pathlib.Path(tmp) / "first"
            second = pathlib.Path(tmp) / "second"
            with mock.patch.dict(os.environ, {SRC_ROOT_ENV_VAR: str(first)}):
                m1 = SourceTreeManager()
            with mock.patch.dict(os.environ, {SRC_ROOT_ENV_VAR: str(second)}):
                m2 = SourceTreeManager()
        self.assertEqual(m1.root, first.resolve())
        self.assertEqual(m2.root, second.resolve())
        self.assertNotEqual(m1.root, m2.root)

    def test_explicit_argument_overrides_env_var(self):
        with tempfile.TemporaryDirectory() as tmp:
            explicit = pathlib.Path(tmp) / "explicit"
            env_dir = pathlib.Path(tmp) / "env"
            with mock.patch.dict(os.environ, {SRC_ROOT_ENV_VAR: str(env_dir)}):
                mgr = SourceTreeManager(src_root=explicit)
        self.assertEqual(mgr.root, explicit.resolve())


class TestNoInitSideEffects(unittest.TestCase):

    def test_source_tree_init_does_not_create_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "does" / "not" / "exist"
            mgr = SourceTreeManager(src_root=missing)
            self.assertEqual(mgr.root, missing.resolve())
            self.assertFalse(missing.exists())
            self.assertEqual(mgr.list_source_packages(), [])
            self.assertEqual(mgr.search_source_code("anything"), [])

    def test_sources_manager_init_does_not_create_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "manager-root"
            mgr = SourcesManager(src_root=missing)
            self.assertEqual(mgr.source_tree.root, missing.resolve())
            self.assertFalse(missing.exists())
            summary = mgr.get_summary()
            self.assertEqual(summary["source_tree_packages"], 0)
            self.assertGreaterEqual(summary["total_bibliography_sources"], 15)
            self.assertFalse(missing.exists())

    def test_bootstrap_creates_skeleton_explicitly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "src"
            mgr = SourceTreeManager(src_root=root)
            self.assertFalse(root.exists())
            created = mgr.bootstrap()
            self.assertTrue((root / "linux" / "Documentation").is_dir())
            self.assertTrue((root / "linux" / "drivers").is_dir())
            self.assertTrue((root / "packages" / "SPECS").is_dir())
            self.assertTrue((root / "debug").is_dir())
            self.assertEqual(created["root"], root.resolve())

    def test_cli_construction_leaves_no_tree_in_cwd_or_root(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            work = tmp_path / "work"
            work.mkdir()
            root = tmp_path / "configured-root"
            env[SRC_ROOT_ENV_VAR] = str(root)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from sources.cli import main; assert main(['summary']) == 0",
                ],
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
