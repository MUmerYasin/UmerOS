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

"""H288-H295 - holistic remediation of ``tools/installer.py``.

All eight findings in the ``tools`` cluster target this single module, so they
are fixed together and pinned here:
* H288: ``CAP_INSTALL`` gate + explicit confirmation + target containment on
  destructive deletes (both ``_remove_existing`` and ``uninstall_umer_os``).
* H289: runtime ``UMEROS_INSTALL_ROOT`` / per-user default (no ``/umer_os``).
* H290: source subtrees resolved from the script's own directory, never cwd.
* H291: canonical GPL-3.0 block + docstring trailer + future import.
* H292: GPL-aligned EULA with non-interactive ``--accept-eula``.
* H293: missing required source subtrees surfaced as errors (not silent skips).
* H294: configured module logger (no dropped records).
* H295: module docstring, ``__all__`` and type hints.
"""
from __future__ import annotations

import ast
import io
import logging
import os
import pathlib
import subprocess
import sys
import tempfile
import typing
import unittest
from unittest import mock

import tools.installer as installer
from core.capability_gate import CAP_INSTALL, gate
from tools.installer import (
    EULA_TEXT,
    INSTALL_ROOT_ENV_VAR,
    install_umer_os,
    main,
    show_license,
    uninstall_umer_os,
)

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "tools" / "installer.py"
CANON = "Author:  Umer OS Project\nLicense: GPL-3.0 (GNU General Public License v3)"


class TestInstallerBaseline(unittest.TestCase):
    """H291 + H295: canonical GPL baseline and per-file API hygiene."""

    def test_canonical_gpl_block_and_docstring_trailer(self):
        text = TARGET.read_text(encoding="utf-8")
        self.assertIn("# along with this program.  If not, see <https://www.gnu.org/licenses/>.", text)
        doc = ast.get_docstring(ast.parse(text))
        self.assertIsNotNone(doc)
        self.assertTrue(doc.rstrip().endswith(CANON))
        self.assertNotIn("Author: UmerOS Project", text)
        self.assertNotIn("GNU General Public License Version 3", text)

    def test_future_import_first_statement(self):
        tree = ast.parse(TARGET.read_text(encoding="utf-8"))
        body = [
            n for n in tree.body
            if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str))
        ]
        self.assertIsInstance(body[0], ast.ImportFrom)
        self.assertEqual(body[0].module, "__future__")
        self.assertEqual(body[0].names[0].name, "annotations")

    def test_all_and_type_hints(self):
        self.assertIn("__all__", installer.__dict__)
        for name in ("install_umer_os", "show_license", "verify_installation",
                     "uninstall_umer_os", "get_install_info", "default_install_root", "main"):
            self.assertIn(name, installer.__all__)
            self.assertTrue(typing.get_type_hints(getattr(installer, name)), name)


class TestInstallerRootAndSource(unittest.TestCase):
    """H289 + H290: runtime root + cwd-independent source resolution."""

    def test_no_hardcoded_system_root_default(self):
        text = TARGET.read_text(encoding="utf-8")
        self.assertNotIn('"/umer_os"', text)
        self.assertNotIn("'/umer_os'", text)

    def test_default_install_root_env_and_fallback(self):
        self.assertEqual(INSTALL_ROOT_ENV_VAR, "UMEROS_INSTALL_ROOT")
        with mock.patch.dict(os.environ, {"UMEROS_INSTALL_ROOT": "~/custominstall"}):
            self.assertEqual(installer.default_install_root(), pathlib.Path.home() / "custominstall")
        with mock.patch.dict(os.environ):
            os.environ.pop("UMEROS_INSTALL_ROOT", None)
            self.assertEqual(installer.default_install_root(), pathlib.Path.home() / ".umeros" / "install")

    def test_all_public_functions_use_runtime_default(self):
        with tempfile.TemporaryDirectory() as t:
            root = pathlib.Path(t) / "configured"
            with mock.patch.dict(os.environ, {"UMEROS_INSTALL_ROOT": str(root)}):
                self.assertFalse(installer.get_install_info()["exists"])
                self.assertEqual(installer.get_install_info()["path"], str(root.resolve()))
                self.assertFalse(installer.verify_installation().valid)
                self.assertFalse(uninstall_umer_os(confirm=False))

    def test_install_uses_script_dir_not_cwd(self):
        with tempfile.TemporaryDirectory() as t:
            work = pathlib.Path(t) / "work"
            work.mkdir()
            decoy = work / "kernel"
            decoy.mkdir()
            (decoy / "DECOY.txt").write_text("wrong tree", encoding="utf-8")
            target = pathlib.Path(t) / "target"
            with mock.patch.dict(os.environ, {"UMEROS_INSTALL_ROOT": str(target)}):
                old_cwd = os.getcwd()
                try:
                    os.chdir(work)
                    result = install_umer_os(dry_run=True)
                finally:
                    os.chdir(old_cwd)
            self.assertTrue(result.success, result.errors)
            self.assertIn("kernel (dry-run)", result.installed_dirs)
            self.assertFalse((target / "kernel" / "DECOY.txt").exists())


class TestInstallerCapabilityAndContainment(unittest.TestCase):
    """H288: capability gate + explicit confirmation + target containment."""

    def setUp(self):
        self._posture = gate.snapshot()

    def tearDown(self):
        gate.restore(self._posture)

    def test_destructive_delete_is_gated(self):
        with tempfile.TemporaryDirectory() as t:
            target = pathlib.Path(t) / "target"
            (target / "kernel").mkdir(parents=True)
            (target / "kernel" / "old.txt").write_text("old", encoding="utf-8")
            source = pathlib.Path(t) / "src"
            (source / "kernel").mkdir(parents=True)
            (source / "kernel" / "new.txt").write_text("new", encoding="utf-8")
            gate.set_strict(True)
            with mock.patch.object(installer, "CAP_INSTALL", CAP_INSTALL):
                result = install_umer_os(target_dir=target, source_dir=source, force=True)
            self.assertFalse(result.success)
            self.assertTrue((target / "kernel" / "old.txt").exists())

    def test_force_is_required_to_replace_existing_destination(self):
        with tempfile.TemporaryDirectory() as t:
            target = pathlib.Path(t) / "target"
            (target / "kernel").mkdir(parents=True)
            (target / "kernel" / "old.txt").write_text("old", encoding="utf-8")
            source = pathlib.Path(t) / "src"
            (source / "kernel").mkdir(parents=True)
            (source / "kernel" / "new.txt").write_text("new", encoding="utf-8")
            result = install_umer_os(target_dir=target, source_dir=source, force=False)
            self.assertIn("kernel (exists)", result.skipped)
            self.assertTrue((target / "kernel" / "old.txt").exists())
            result2 = install_umer_os(target_dir=target, source_dir=source, force=True)
            self.assertIn("kernel", result2.installed_dirs)
            self.assertFalse((target / "kernel" / "old.txt").exists())
            self.assertTrue((target / "kernel" / "new.txt").exists())

    def test_contained_child_refuses_traversal_and_symlink_escape(self):
        with tempfile.TemporaryDirectory() as t:
            base = pathlib.Path(t) / "root"
            base.mkdir()
            outside = pathlib.Path(t) / "outside"
            outside.mkdir()
            (base / "link").symlink_to(outside, target_is_directory=True)
            self.assertIsNone(installer._contained_child(base, "../escape"))
            self.assertIsNone(installer._contained_child(base, "link"))
            self.assertEqual(installer._contained_child(base, "kernel"), (base / "kernel").resolve())

    def test_remove_existing_refuses_symlink_escape(self):
        with tempfile.TemporaryDirectory() as t:
            target = pathlib.Path(t) / "target"
            target.mkdir()
            outside = pathlib.Path(t) / "outside"
            outside.mkdir()
            victim = outside / "precious.txt"
            victim.write_text("keep", encoding="utf-8")
            (target / "kernel").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(PermissionError):
                installer._remove_existing(target / "kernel", "kernel", target)
            self.assertEqual(victim.read_text(encoding="utf-8"), "keep")

    def test_uninstall_requires_capability_and_confirmation(self):
        with tempfile.TemporaryDirectory() as t:
            target = pathlib.Path(t) / "target"
            target.mkdir()
            gate.set_strict(True)
            self.assertFalse(uninstall_umer_os(target_dir=target, confirm=True))
            self.assertTrue(target.exists())
            gate.set_strict(False)
            self.assertFalse(uninstall_umer_os(target_dir=target, confirm=False))
            self.assertTrue(target.exists())
            self.assertTrue(uninstall_umer_os(target_dir=target, confirm=True))
            self.assertFalse(target.exists())

    def test_uninstall_refuses_protected_roots(self):
        for bad in (pathlib.Path.home(), pathlib.Path(pathlib.Path.home().anchor)):
            self.assertFalse(uninstall_umer_os(target_dir=bad, confirm=True))


class TestInstallerEulaLoggingAndErrors(unittest.TestCase):
    """H292 + H293 + H294: EULA, missing sources, configured logger."""

    def test_eula_mentions_gpl_and_accept_flag_skips_prompt(self):
        self.assertIn("GNU General Public License", EULA_TEXT)
        self.assertIn("version 3", EULA_TEXT.lower())
        with mock.patch("builtins.input", side_effect=AssertionError("should not prompt")):
            self.assertTrue(show_license(accept=True))

    def test_cli_accept_eula_runs_headless_without_blocking(self):
        with tempfile.TemporaryDirectory() as t:
            target = pathlib.Path(t) / "target"
            code = main(["--accept-eula", "--dry-run", "--target-dir", str(target)])
            self.assertEqual(code, 0)
            self.assertFalse(target.exists())

    def test_cli_without_accept_eula_refuses_noninteractively(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=False):
            self.assertEqual(main(["--dry-run"]), 2)

    def test_missing_required_source_is_surfaced(self):
        with tempfile.TemporaryDirectory() as t:
            source = pathlib.Path(t) / "src"
            source.mkdir()
            (source / "README.md").write_text("only a file", encoding="utf-8")
            target = pathlib.Path(t) / "target"
            with self.assertLogs("UmerOS.Tools.Installer", level="ERROR") as captured:
                result = install_umer_os(target_dir=target, source_dir=source, dry_run=True)
            self.assertFalse(result.success)
            self.assertTrue(any("Missing required source directory" in e for e in result.errors))
            self.assertTrue(any("Missing required source directory" in m for m in captured.output))

    def test_logging_is_configured_and_emits_info(self):
        with tempfile.TemporaryDirectory() as t:
            source = pathlib.Path(t) / "src"
            source.mkdir()
            (source / "kernel").mkdir()
            (source / "README.md").write_text("x", encoding="utf-8")
            target = pathlib.Path(t) / "target"
            installer.log.handlers.clear()
            with self.assertLogs("UmerOS.Tools.Installer", level="INFO") as captured:
                install_umer_os(target_dir=target, source_dir=source)
            self.assertTrue(any("Installed directory: kernel" in m for m in captured.output))
            installer._ensure_logging()
            self.assertTrue(installer.log.handlers)


if __name__ == "__main__":
    unittest.main()
