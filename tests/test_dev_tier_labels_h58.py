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

"""H58 - mandatory §4.4 tier label on every ``dev/`` module.

Drift-recon: the row said "0 of 43 modules"; live tree has 49 modules, all
unlabelled.  Following the ``bin/`` (H40) and ``boot/`` (H31) convention, every
``dev/`` module now carries a ``[TODAY]`` tier label in its module docstring
title line (the ``DeviceManager``/``DeviceNode`` core is ``[TODAY]`` per the
row).  This pins the label via AST on the first docstring line so unlabelled
modules are rejected at review, with CRLF/LF preserved per file.
"""
from __future__ import annotations

import ast
import pathlib
import re
import unittest

DEV = pathlib.Path(__file__).resolve().parent.parent / "dev"
TIER = re.compile(r"\[(TODAY|EXPERIMENTAL|FUTURE)\]")


class TestDevTierLabelsH58(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.modules = sorted(DEV.glob("*.py"))

    def test_module_count(self) -> None:
        self.assertEqual(len(self.modules), 49)

    def test_every_module_has_tier_label_in_docstring(self) -> None:
        for path in self.modules:
            with self.subTest(module=path.name):
                raw = path.read_bytes().decode("utf-8")
                self.assertNotIn("\r\r\n", raw)
                tree = ast.parse(raw)
                doc = tree.body[0]
                self.assertIsInstance(doc, ast.Expr)
                self.assertIsInstance(doc.value, ast.Constant)
                self.assertIsInstance(doc.value.value, str)
                title_line = doc.value.value.splitlines()[1]
                self.assertTrue(
                    TIER.search(title_line),
                    f"{path.name}: missing tier label on docstring title",
                )

    def test_core_is_today(self) -> None:
        for name in ("core.py", "__init__.py"):
            with self.subTest(module=name):
                src = (DEV / name).read_bytes().decode("utf-8")
                self.assertIn("[TODAY]", ast.parse(src).body[0].value.value)

    def test_dev_package_importable(self) -> None:
        import dev
        self.assertIsInstance(dev, object)


if __name__ == "__main__":
    unittest.main()
