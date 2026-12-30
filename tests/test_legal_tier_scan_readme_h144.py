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

"""H144 - every ``legal/`` module labelled; full-file licence scan; no import hack.

Drift-recon on the row's four claims:
  1. ``legal/licenses.py`` scanned only the first 2 KB and decoded with
     ``errors="ignore"`` — a declaration later in a file was invisible and
     corrupt bytes silently swallowed.  Now reads the whole file with strict
     UTF-8 (an unreadable file is reported missing, fail-closed).
  2. ``sys.path.insert`` lived only in ``legal/test_legal.py`` (the
     ``__init__.py`` self-injection had already been removed).  It is now
     limited to the ``__main__`` guard, so collecting the suite never mutates
     ``sys.path`` (same pattern as ``tmp/test_tmp.py`` / ``srv/test_srv.py``).
  3. 0/12 ``legal/`` modules carried a tier label — now all 12 do (``[TODAY]``).
  4. ``legal/README.md`` pointed pytest at a nonexistent ``tests/test_legal.py``;
     it now points at ``legal/test_legal.py`` (the real in-package suite).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import ast
import os
import re
import tempfile
import unittest
from pathlib import Path

from legal.licenses import LicenseManager

ROOT = Path(__file__).resolve().parents[1]
LEGAL = ROOT / "legal"
TIERS = ("[TODAY]", "[EXPERIMENTAL]", "[FUTURE]")


def _write(d: str, name: str, content: str) -> str:
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(content)
    return p


class TestLegalTierLabelsH144(unittest.TestCase):
    def test_every_legal_module_carries_a_tier_label(self) -> None:
        files = sorted(LEGAL.glob("*.py"))
        self.assertEqual(len(files), 12, [p.name for p in files])
        for p in files:
            with self.subTest(module=p.name):
                doc = ast.get_docstring(ast.parse(p.read_bytes().decode("utf-8")))
                self.assertIsNotNone(doc, p.name)
                title = (doc or "").splitlines()[0]
                self.assertTrue(any(t in title for t in TIERS), (p.name, title))

    def test_label_is_today_and_crlf_clean(self) -> None:
        for p in sorted(LEGAL.glob("*.py")):
            with self.subTest(module=p.name):
                raw = p.read_bytes()
                self.assertNotIn(b"\r\r\n", raw, p.name)
                doc = ast.get_docstring(ast.parse(raw.decode("utf-8"))) or ""
                self.assertIn("[TODAY]", doc.splitlines()[0], p.name)


class TestLicenseScanReadsWholeFileH144(unittest.TestCase):
    def test_declaration_past_2kb_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            body = "# " + "x" * 100 + "\n" + "a = 1\n" * 400
            body += "\n# SPDX-License-Identifier: GPL-3.0\n"
            self.assertGreater(len(body), 2048)
            _write(d, "late.py", body)
            res = LicenseManager.scan_directory(d)
            self.assertEqual(res.compliant_files, 1, res.missing_license_files)
            self.assertTrue(res.is_fully_compliant)

    def test_missing_declaration_still_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            _write(d, "plain.py", "print('hi')\n" * 400)
            res = LicenseManager.scan_directory(d)
            self.assertEqual(res.compliant_files, 0)
            self.assertFalse(res.is_fully_compliant)

    def test_invalid_utf8_is_not_silently_ignored(self) -> None:
        # errors="ignore" used to swallow corrupt bytes; strict decode now
        # reports the file as missing (fail-closed) instead of "compliant".
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bad.py")
            with open(p, "wb") as fh:
                fh.write(b'"""License: GPL-3.0"""\n\xff\xfe\n')
            res = LicenseManager.scan_directory(d)
            self.assertEqual(res.compliant_files, 0)
            self.assertIn("bad.py", [os.path.basename(x) for x in res.missing_license_files])

    def test_no_2048_read_cap_or_errors_ignore_in_source(self) -> None:
        src = (LEGAL / "licenses.py").read_bytes().decode("utf-8")
        self.assertNotIn("fo.read(2048)", src)
        self.assertNotIn('errors="ignore"', src)


class TestNoImportHackH144(unittest.TestCase):
    def test_test_legal_has_no_top_level_sys_path_mutation(self) -> None:
        src = (LEGAL / "test_legal.py").read_bytes().decode("utf-8")
        tree = ast.parse(src)
        # Top-level statements (outside the __main__ guard) must not insert
        # into sys.path.
        for node in tree.body:
            if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
                # skip the __main__ guard itself
                if isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__":
                    continue
            calls = [
                n for n in ast.walk(node)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "insert"
            ]
            self.assertEqual(calls, [], ast.unparse(node)[:80])

    def test_root_path_insert_is_inside_main_guard(self) -> None:
        src = (LEGAL / "test_legal.py").read_bytes().decode("utf-8")
        tree = ast.parse(src)
        main_guard = next(
            n for n in tree.body
            if isinstance(n, ast.If)
            and isinstance(n.test, ast.Compare)
            and isinstance(n.test.left, ast.Name)
            and n.test.left.id == "__name__"
        )
        inserts = [
            n for n in ast.walk(main_guard)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "insert"
        ]
        self.assertEqual(len(inserts), 1)

    def test_no_leg_dir_insert_remains(self) -> None:
        src = (LEGAL / "test_legal.py").read_bytes().decode("utf-8")
        self.assertNotIn("_leg_dir", src)


class TestReadmePointsAtRealSuiteH144(unittest.TestCase):
    def test_readme_pytest_target_exists(self) -> None:
        readme = (LEGAL / "README.md").read_text(encoding="utf-8")
        self.assertIn("pytest legal/test_legal.py", readme)
        self.assertNotIn("pytest tests/test_legal.py", readme)
        self.assertTrue((ROOT / "legal" / "test_legal.py").exists())

    def test_no_stale_reference_to_nonexistent_tests_file(self) -> None:
        # tests/test_legal.py does exist, but the README's own "testing"
        # section is about the in-package standalone suite; it must not
        # point at a path outside its own module table.
        readme = (LEGAL / "README.md").read_text(encoding="utf-8")
        m = re.search(r"pytest\s+(\S+)", readme)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "legal/test_legal.py")


class TestLicensesModuleHeaderH144(unittest.TestCase):
    def test_licenses_module_docstring_is_labelled(self) -> None:
        doc = ast.get_docstring(ast.parse((LEGAL / "licenses.py").read_bytes().decode("utf-8")))
        self.assertIn("[TODAY]", (doc or "").splitlines()[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
