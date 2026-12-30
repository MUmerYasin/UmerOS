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

"""H259 - sources/ modules use the canonical H7 GPL-3.0 docstring trailer.

Drift-recon: the row said the 8 module docstrings declare
``Licence: GPL-3.0 (GNU General Public License Version 3)``.  In fact the
12-line GPL-3.0 header block was already present in all 9 modules and the
stray line was the American-spelled verbose ``License: ... Version 3`` with a
trailing space, paired with ``Author: UmerOS Project`` (single space, wrong
name) instead of the §1 baseline ``Author:  Umer OS Project`` /
``License: GPL-3.0 (GNU General Public License v3)``.  ``test_sources.py`` is
H260's scope (missing trailer + future import) and is not touched here.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

from legal.licenses import LicenseManager

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"

MODULES = [
    "__init__.py",
    "bibliography.py",
    "cli.py",
    "glossary.py",
    "manager.py",
    "signals.py",
    "source_tree.py",
    "specs_parser.py",
]

CANONICAL_LICENSE = "License: GPL-3.0 (GNU General Public License v3)"
NON_CANONICAL = "GNU General Public License Version 3"
CANONICAL_AUTHOR = "Author:  Umer OS Project"
BAD_AUTHOR = "Author: UmerOS Project"

GPL_BLOCK = "\n".join(
    [
        "# This program is free software: you can redistribute it and/or modify",
        "# it under the terms of the GNU General Public License as published by",
        "# the Free Software Foundation, either version 3 of the License, or",
        "# (at your option) any later version.",
        "#",
        "# This program is distributed in the hope that it will be useful,",
        "# but WITHOUT ANY WARRANTY; without even the implied warranty of",
        "# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the",
        "# GNU General Public License for more details.",
        "#",
        "# You should have received a copy of the GNU General Public License",
        "# along with this program.  If not, see <https://www.gnu.org/licenses/>.",
    ]
)


def _text(name: str) -> str:
    return (SOURCES / name).read_text(encoding="utf-8")


def _module_texts() -> dict[str, str]:
    return {name: _text(name) for name in MODULES}


class TestSourcesLicenseTrailers(unittest.TestCase):

    def test_exactly_eight_modules_in_scope(self):
        for name in MODULES:
            self.assertTrue((SOURCES / name).is_file(), name)
        self.assertEqual(len(MODULES), 8)

    def test_no_verbose_version3_license_line(self):
        offenders = [n for n, t in _module_texts().items() if NON_CANONICAL in t]
        self.assertEqual(offenders, [])

    def test_every_module_has_canonical_license_line(self):
        missing = [n for n, t in _module_texts().items() if CANONICAL_LICENSE not in t]
        self.assertEqual(missing, [])

    def test_every_module_has_canonical_author_line(self):
        for name, text in _module_texts().items():
            self.assertIn(CANONICAL_AUTHOR, text, name)
            self.assertNotIn(BAD_AUTHOR, text, name)

    def test_no_trailing_whitespace_on_license_line(self):
        for name, text in _module_texts().items():
            lines = [l for l in text.splitlines() if l.startswith("License:")]
            self.assertEqual(lines, [CANONICAL_LICENSE], name)

    def test_docstring_ends_with_canonical_trailer(self):
        expected = f"{CANONICAL_AUTHOR}\n{CANONICAL_LICENSE}"
        for name in MODULES:
            tree = ast.parse(_text(name))
            doc = ast.get_docstring(tree)
            self.assertIsNotNone(doc, name)
            self.assertTrue(doc.rstrip().endswith(expected), f"{name}: {doc!r}")

    def test_canonical_gpl_block_is_present(self):
        for name, text in _module_texts().items():
            self.assertTrue(text.startswith(GPL_BLOCK + "\n"), name)

    def test_no_british_licence_declaration(self):
        offenders = [n for n, t in _module_texts().items() if "Licence: GPL" in t]
        self.assertEqual(offenders, [])

    def test_future_import_first_statement_after_docstring(self):
        for name in MODULES:
            tree = ast.parse(_text(name))
            body = [
                node
                for node in tree.body
                if not (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                )
            ]
            self.assertIsInstance(body[0], ast.ImportFrom, name)
            self.assertEqual(body[0].module, "__future__", name)
            self.assertEqual(body[0].names[0].name, "annotations", name)

    def test_license_manager_audit_is_fully_compliant(self):
        result = LicenseManager().scan_directory("sources")
        self.assertEqual(result.total_files_scanned, 9)
        self.assertEqual(result.compliant_files, 9)
        self.assertTrue(result.is_fully_compliant)

    def test_sources_package_still_works(self):
        import sources

        self.assertTrue(sources._selftest())
        self.assertTrue(hasattr(sources, "SourcesManager"))
        self.assertTrue(hasattr(sources, "SignalDispatcher"))


if __name__ == "__main__":
    unittest.main()
