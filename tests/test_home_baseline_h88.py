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

"""H88 - ``home/`` full per-file baseline, surfaced chmod failures, bounded scans.

Drift-recon: 9/10 modules had the 12-line GPL block (``__init__.py`` did not),
0/10 had the canonical docstring trailer, 9/10 lacked ``from __future__ import
annotations``, 6/10 had no ``logging``, 6 chmod ``except ... pass`` blocks
swallowed permission errors, ``user_profile.py`` had an unused ``import os``,
and 5 managers used unbounded ``rglob('*')`` scans that follow symlinks.  This
pins the canonical baseline on all 11 ``home/*.py`` modules (including the new
``_scan`` helper), symlink-safe bounded scanning, and live manager usage.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import ast
import importlib.util
import os
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = ROOT / "home"

TIERS = ("[TODAY]", "[EXPERIMENTAL]", "[FUTURE]")
TRAILER_A = "Author:  Umer OS Project"
TRAILER_L = "License: GPL-3.0 (GNU General Public License v3)"


def _load(name: str, path: pathlib.Path):
    """Load a ``home/`` module by file path (collision-free with bin/root home)."""
    key = f"umeros_h88_{name}"
    spec = importlib.util.spec_from_file_location(key, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


class TestHomeBaselineH88(unittest.TestCase):
    def test_canonical_baseline_all_modules(self) -> None:
        mods = sorted(HOME.glob("*.py"))
        self.assertEqual(len(mods), 11, [p.name for p in mods])
        for p in mods:
            with self.subTest(module=p.name):
                raw = p.read_bytes()
                self.assertNotIn(b"\r\r\n", raw)
                text = raw.decode("utf-8")
                self.assertIn("GNU General Public License", text[:700], p.name)
                tree = ast.parse(text)
                doc = ast.get_docstring(tree)
                self.assertIsNotNone(doc, p.name)
                title = (doc or "").splitlines()[0]
                self.assertTrue(any(t in title for t in TIERS), (p.name, title))
                self.assertIn(TRAILER_A, doc or "", p.name)
                self.assertIn(TRAILER_L, doc or "", p.name)
                first = tree.body[1]
                self.assertIsInstance(first, ast.ImportFrom, p.name)
                self.assertEqual(getattr(first, "module", None), "__future__", p.name)
                self.assertIn("annotations", [a.name for a in first.names])
                self.assertTrue(
                    any(
                        isinstance(n, ast.Import)
                        and any(a.name == "logging" for a in n.names)
                        for n in tree.body
                    ),
                    p.name,
                )
                self.assertTrue(
                    any(
                        isinstance(n, ast.Assign)
                        and isinstance(n.value, ast.Call)
                        and isinstance(n.value.func, ast.Attribute)
                        and n.value.func.attr == "getLogger"
                        for n in tree.body
                    ),
                    p.name,
                )

    def test_no_silent_chmod_pass_no_rglob_no_unused_os(self) -> None:
        for p in sorted(HOME.glob("*.py")):
            with self.subTest(module=p.name):
                text = p.read_bytes().decode("utf-8")
                tree = ast.parse(text)
                # no `except ...: pass` anywhere in home/
                for node in ast.walk(tree):
                    if isinstance(node, ast.ExceptHandler):
                        self.assertNotEqual(
                            [type(s) for s in node.body], [ast.Pass],
                            (p.name, node.lineno),
                        )
                # no live rglob calls (the _scan helper only mentions it in prose)
                rglob_calls = [
                    n for n in ast.walk(tree)
                    if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "rglob"
                ]
                self.assertEqual(rglob_calls, [], p.name)
        uprof = (HOME / "user_profile.py").read_bytes().decode("utf-8")
        self.assertNotIn("\nimport os\n", uprof.replace("\r\n", "\n"))

    def test_scan_helper_skips_symlinks_cycles_and_bounds(self) -> None:
        scan = _load("scan", HOME / "_scan.py")
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            inside = base / "inside"
            outside = base / "outside"
            inside.mkdir()
            outside.mkdir()
            (inside / "a.txt").write_bytes(b"abc")  # 3 bytes
            (inside / "sub").mkdir()
            (inside / "sub" / "b.txt").write_bytes(b"de")  # 2 bytes
            (outside / "secret.txt").write_bytes(b"X" * 100)
            # symlinked file pointing outside
            (inside / "link.txt").symlink_to(outside / "secret.txt")
            # symlinked directory cycle + escape
            (inside / "loop").symlink_to(inside)
            (inside / "escape").symlink_to(outside)

            found = sorted(p.name for p in scan.iter_regular_files(inside))
            self.assertEqual(found, ["a.txt", "b.txt"])
            self.assertEqual(scan.directory_size(inside), 5)
            self.assertEqual(scan.count_regular_files(inside), 2)
            # bound enforced (at most one entry inspected before stopping)
            with self.assertLogs("UmerOS.Home.Scan", level="WARNING"):
                self.assertLessEqual(scan.count_regular_files(inside, max_entries=1), 1)
            with self.assertRaises(ValueError):
                list(scan.iter_regular_files(inside, max_entries=0))
            # missing or symlinked root yields nothing
            self.assertEqual(scan.directory_size(base / "missing"), 0)
            self.assertEqual(scan.count_regular_files(inside / "loop"), 0)
            self.assertTrue(scan._selftest())

    def test_live_managers_use_bounded_scan(self) -> None:
        scan = _load("scan_live", HOME / "_scan.py")
        quota_mod = _load("quota", HOME / "home_quota.py")
        mgr_mod = _load("manager", HOME / "home_manager.py")
        dirs_mod = _load("dirs", HOME / "home_dirs.py")
        local_mod = _load("local", HOME / "home_local.py")

        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            home_u = base / "alice"
            sub = home_u / "docs"
            sub.mkdir(parents=True)
            (home_u / "top.txt").write_bytes(b"1234")
            (sub / "deep.txt").write_bytes(b"56789")
            outside = base / "outside"
            outside.mkdir()
            (outside / "secret.txt").write_bytes(b"Z" * 50)
            (sub / "escape").symlink_to(outside)

            q = quota_mod.HomeQuotaManager(home_path=str(base))
            used = q.scan_usage("alice")
            self.assertEqual(used.used_bytes, 9)
            self.assertEqual(used.inodes_used, 2)

            hm = mgr_mod.HomeManager(home_path=str(base))
            self.assertEqual(hm.get_disk_usage("alice"), 9)

            dm = dirs_mod.HomeDirsManager(home_path=str(base))
            self.assertEqual(dm.get_disk_usage("alice"), {"docs": 5})

            lm = local_mod.HomeLocalManager(home_path=str(base))
            local_dir = home_u / ".local" / "share"
            local_dir.mkdir(parents=True)
            (local_dir / "x.dat").write_bytes(b"1234567")
            self.assertEqual(lm.get_disk_usage("alice"), {"share": 7})

            # helpers are actually imported by the manager modules
            for mod in (quota_mod, mgr_mod, dirs_mod, local_mod):
                self.assertTrue(hasattr(mod, "iter_regular_files")
                                or hasattr(mod, "directory_size"))


if __name__ == "__main__":
    unittest.main()
