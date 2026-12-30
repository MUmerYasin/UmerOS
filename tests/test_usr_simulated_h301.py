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

"""H301 - explicitly label simulated privileged/kernel-surface modules.

Seventeen row-named ``usr/`` modules (plus three drift siblings making the same
"kernel interface" claim) are in-memory models with no real syscall wiring, yet
their docstrings implied live kernel/OS access.  ``docs/reference_corpus.md``
declares ``usr/`` reference corpus, so the honest remedy is explicit labelling
rather than fake syscall wiring.  This pins a prominent ``# [SIMULATED]``
banner, a ``Status: SIMULATED / EXPERIMENTAL`` docstring line, and
machine-readable ``SIMULATED = True`` / ``SIMULATION_NOTE`` flags on every
module, and asserts the label stays truthful (no ctypes/libc syscall wiring).
"""
from __future__ import annotations

import ast
import importlib
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
USR = ROOT / "usr"
BANNER = "# [SIMULATED]"
STATUS = "Status: SIMULATED / EXPERIMENTAL"
TRUTH = "No real kernel syscalls, ioctls, or privileged OS access"

NAMED = [
    "lib_manager", "sbin_manager", "rpm_manager", "gcc_manager", "x11_manager",
    "io_uring", "landlock", "seccomp", "ntsync", "iommufd", "dmabuf", "vduse",
    "tee", "netlink", "procfs", "sysfs", "syscalls",
]
DRIFT_SIBLINGS = ["elf_loader", "filedesc", "perf"]
MODULES = NAMED + DRIFT_SIBLINGS


class TestUsrSimulatedH301(unittest.TestCase):
    def test_banner_after_gpl_block(self) -> None:
        for name in MODULES:
            with self.subTest(module=name):
                lines = (USR / f"{name}.py").read_bytes().decode("utf-8").splitlines()
                self.assertTrue(lines[11].startswith("# along with this program"))
                self.assertEqual(lines[12], "")
                self.assertTrue(lines[13].startswith(BANNER), lines[13])
                self.assertIn(H301_TAG, lines[13])

    def test_docstring_status_marker(self) -> None:
        for name in MODULES:
            with self.subTest(module=name):
                tree = ast.parse((USR / f"{name}.py").read_bytes().decode("utf-8"))
                doc = tree.body[0].value.value
                lines = doc.splitlines()
                status = next(i for i, l in enumerate(lines) if l.startswith(STATUS))
                underline = next(i for i, l in enumerate(lines)
                                 if l.strip() and set(l.strip()) == {"="})
                self.assertGreater(status, underline, f"{name}: status before title")
                self.assertTrue(any(TRUTH in l for l in lines),
                                f"{name}: missing truthful scope statement")
                self.assertTrue(doc.rstrip().endswith(
                    "License: GPL-3.0 (GNU General Public License v3)"))

    def test_machine_readable_flags(self) -> None:
        for name in MODULES:
            with self.subTest(module=name):
                mod = importlib.import_module(f"usr.{name}")
                self.assertIs(mod.SIMULATED, True)
                self.assertIn("no real kernel syscalls", mod.SIMULATION_NOTE)

    def test_label_remains_truthful(self) -> None:
        """No module claiming SIMULATED may gain real ctypes/libc syscall wiring."""
        for name in MODULES:
            with self.subTest(module=name):
                tree = ast.parse((USR / f"{name}.py").read_bytes().decode("utf-8"))
                ctypes_imports = [
                    n for n in ast.walk(tree)
                    if isinstance(n, (ast.Import, ast.ImportFrom))
                    and "ctypes" in ast.unparse(n)
                ]
                self.assertEqual(ctypes_imports, [], f"{name}: gained ctypes wiring")
                src = ast.unparse(tree)
                self.assertNotIn("libc.syscall", src)
                self.assertNotIn("syscall(", src)
                self.assertNotIn("ctypes.CDLL", src)
                # In-memory wrappers like io_uring_setup() exist, but must not
                # delegate to a real kernel syscall via ctypes/libc.
                for call in ast.walk(tree):
                    if isinstance(call, ast.Call):
                        self.assertNotIn("syscall", ast.unparse(call.func))


H301_TAG = "(H301)"


if __name__ == "__main__":
    unittest.main()
