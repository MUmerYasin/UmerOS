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

"""H89 - ``HostFiles/`` non-code assets consolidated and accurately named.

Drift-recon: ``welcome_copy.txt`` was a byte-for-byte duplicate of
``welcome.txt`` and ``chat_log.txt`` was a philosophy paragraph, not a log.
The folder's only consumer is ``ui/umer_de.py`` (retired Tkinter DE, H25), and
it is still listed in ``scripts/check_layer_reachability.py`` SKIP_DIRS and
``README.md``, so the folder is retained with two clean assets: the duplicate
deleted and the blurb renamed to ``philosophy.txt``.  The banner version is
cross-checked against the canonical project version and the kernel VFS banner.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOSTFILES = ROOT / "HostFiles"
WELCOME = HOSTFILES / "welcome.txt"
PHILOSOPHY = HOSTFILES / "philosophy.txt"


class TestHostFilesAssetsH89(unittest.TestCase):
    def test_consolidated_asset_set(self) -> None:
        names = sorted(p.name for p in HOSTFILES.iterdir() if p.is_file())
        self.assertEqual(names, ["philosophy.txt", "welcome.txt"])
        self.assertFalse((HOSTFILES / "welcome_copy.txt").exists())
        self.assertFalse((HOSTFILES / "chat_log.txt").exists())
        blobs = [p.read_bytes() for p in sorted(HOSTFILES.iterdir()) if p.is_file()]
        self.assertEqual(len(blobs), len(set(blobs)), "duplicate assets remain")

    def test_welcome_version_matches_canonical(self) -> None:
        banner = WELCOME.read_text(encoding="utf-8").strip()
        setup = (ROOT / "setup.py").read_text(encoding="utf-8")
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        m_setup = re.search(r'version="([^"]+)"', setup)
        m_proj = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.M)
        self.assertIsNotNone(m_setup)
        self.assertIsNotNone(m_proj)
        self.assertEqual(m_setup.group(1), m_proj.group(1))
        expected = f"Welcome to Umer OS v{m_setup.group(1)}-Quantum"
        self.assertEqual(banner, expected)
        kernel = (ROOT / "kernel" / "umer_kernel.py").read_text(encoding="utf-8")
        self.assertIn(expected, kernel)

    def test_philosophy_content_and_no_secrets(self) -> None:
        text = PHILOSOPHY.read_text(encoding="utf-8").strip()
        self.assertIn("zero-trust", text)
        self.assertIn("quantum", text)
        self.assertNotIn("\n", text)
        lowered = text.lower()
        for marker in ("password", "secret", "private key", "@gmail.com", "iban"):
            self.assertNotIn(marker, lowered)

    def test_folder_still_declared_in_reachability_skip(self) -> None:
        src = (ROOT / "scripts" / "check_layer_reachability.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('"HostFiles"', src)


if __name__ == "__main__":
    unittest.main()
