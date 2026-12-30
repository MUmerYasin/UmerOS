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

"""H96 - every ``initrd/`` module carries a §4.4 ``[TODAY]`` tier label.

H95 already normalized all 17 license headers to the canonical GPL-3.0 form;
the remaining §4.4 gap was that 0/17 docstring title lines carried a tier label.
This pins the label on every module (with ``[TODAY]`` on ``linuxrc``,
``ramdisk``, ``phase_machine`` and ``cpio`` per the row), clean CRLF, canonical
license, and package importability.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
INITRD = ROOT / "initrd"
TIERS = ("[TODAY]", "[EXPERIMENTAL]", "[FUTURE]")
CORE = ("linuxrc.py", "ramdisk.py", "phase_machine.py", "cpio.py")
CANONICAL_LICENSE = "License: GPL-3.0 (GNU General Public License v3)"


class TestInitrdTierLabelsH96(unittest.TestCase):
    def test_folder_has_17_modules(self) -> None:
        files = sorted(INITRD.glob("*.py"))
        self.assertEqual(len(files), 17, [p.name for p in files])

    def test_every_docstring_title_line_has_tier_label(self) -> None:
        for p in sorted(INITRD.glob("*.py")):
            with self.subTest(module=p.name):
                raw = p.read_bytes()
                self.assertNotIn(b"\r\r\n", raw)
                text = raw.decode("utf-8")
                tree = ast.parse(text)
                doc = ast.get_docstring(tree)
                self.assertIsNotNone(doc, p.name)
                title = (doc or "").splitlines()[0]
                self.assertTrue(any(t in title for t in TIERS), (p.name, title))
                self.assertIn("[TODAY]", title, p.name)
                self.assertIn(CANONICAL_LICENSE, text, p.name)

    def test_core_boot_modules_are_today(self) -> None:
        for name in CORE:
            with self.subTest(module=name):
                p = INITRD / name
                doc = ast.get_docstring(ast.parse(p.read_bytes().decode("utf-8")))
                self.assertIn("[TODAY]", (doc or "").splitlines()[0])

    def test_package_importable(self) -> None:
        import initrd
        self.assertTrue(hasattr(initrd, "__doc__"))


if __name__ == "__main__":
    unittest.main()
