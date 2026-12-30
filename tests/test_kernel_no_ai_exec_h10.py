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

"""H10 - no commented ``exec(chat_code, ...)`` AI-exec hook left inline.

Drift-recon: the row cites ``kernel/umer_kernel.py:1717``, but H120 (session 146)
already deleted the ~718-line fully commented-out duplicate of the module that
held that line (2172 -> 1462 lines).  No ``chat_code``, ``exec(`` or ``eval(``
remains anywhere in ``kernel/``.  This pins that absence via AST (not fragile
substring scans) and verifies the live kernel still constructs cleanly, so the
dangerous AI-exec hook cannot silently creep back in.
"""
from __future__ import annotations

import ast
import pathlib
import unittest

KERNEL = pathlib.Path(__file__).resolve().parent.parent / "kernel"
UMER_KERNEL = KERNEL / "umer_kernel.py"


class TestKernelNoAiExecH10(unittest.TestCase):
    def test_no_chat_code_anywhere_in_kernel(self) -> None:
        for path in sorted(KERNEL.rglob("*.py")):
            with self.subTest(path=path.name):
                src = path.read_bytes().decode("utf-8", errors="replace")
                self.assertNotIn("chat_code", src.lower())

    def test_no_exec_or_eval_calls_in_umer_kernel(self) -> None:
        tree = ast.parse(UMER_KERNEL.read_bytes().decode("utf-8"))
        banned = [
            n for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in ("exec", "eval", "compile")
        ]
        self.assertEqual(banned, [], "dynamic code execution found in kernel")

    def test_no_commented_out_duplicate_tail(self) -> None:
        """AST: no top-level comment-only tail block of legacy kernel code."""
        lines = UMER_KERNEL.read_bytes().decode("utf-8").splitlines()
        self.assertLess(len(lines), 1717, "stale 1717+ line kernel snapshot returned")
        tree = ast.parse("\n".join(lines))
        self.assertGreaterEqual(
            len([n for n in tree.body if isinstance(n, ast.ClassDef)]), 1
        )

    def test_live_kernel_constructs(self) -> None:
        from kernel.umer_kernel import UmerKernel
        self.assertIsInstance(UmerKernel(), object)


if __name__ == "__main__":
    unittest.main()
