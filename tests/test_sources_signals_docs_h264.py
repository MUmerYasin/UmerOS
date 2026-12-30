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

"""H264 - sources documentation must not claim real inter-process dispatch.

Drift-recon: the row pointed at ``signals.py:88-89`` (which are signal-table
entries).  The actual overclaims were the *module* docstring ("Complete
implementation of ... dispatching engine"), ``send_signal``'s docstring
("Delivers a signal to a process"), and ``README.md:18`` ("inter-process
dispatching").  All now describe an in-process simulation with a cosmetic
``pid``; the tests also pin that the code really behaves that way.
"""
from __future__ import annotations

import ast
import os
import pathlib
import unittest

from sources.signals import SignalDispatcher

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIGNALS = ROOT / "sources" / "signals.py"
README = ROOT / "sources" / "README.md"


def _tree() -> ast.Module:
    return ast.parse(SIGNALS.read_text(encoding="utf-8"))


def _class(tree: ast.Module, name: str) -> ast.ClassDef:
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)


def _method(cls: ast.ClassDef, name: str) -> ast.FunctionDef:
    return next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)


class TestSignalsDocumentation(unittest.TestCase):

    def test_module_docstring_describes_in_process_simulation(self):
        doc = ast.get_docstring(_tree()) or ""
        self.assertIn("in-process simulation", doc)
        self.assertIn("no signal is delivered to another process", doc)
        self.assertNotIn("Complete implementation", doc)
        self.assertNotIn("inter-process", doc.lower())
        self.assertTrue(doc.rstrip().endswith(
            "Author:  Umer OS Project\n"
            "License: GPL-3.0 (GNU General Public License v3)"
        ))

    def test_class_and_send_signal_docstrings_are_honest(self):
        tree = _tree()
        cls = _class(tree, "SignalDispatcher")
        self.assertIn("in-process", ast.get_docstring(cls) or "")
        send_doc = ast.get_docstring(_method(cls, "send_signal")) or ""
        self.assertIn("in-process", send_doc)
        self.assertIn("``pid``", send_doc)
        self.assertIn("no cross-process signal is sent", send_doc)
        self.assertNotIn("Delivers a signal to a process", send_doc)

    def test_readme_drops_inter_process_claim(self):
        text = README.read_text(encoding="utf-8")
        self.assertNotIn("inter-process dispatching", text.lower())
        self.assertIn("in-process simulated signal dispatch (no cross-process delivery)", text)
        self.assertIn("in-process simulated handler dispatch", text)
        self.assertNotIn("Complete System V & POSIX signals", text)

    def test_code_has_no_real_ipc_calls(self):
        tree = _tree()
        forbidden: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module.split(".")[0]] if node.module else []
            else:
                continue
            forbidden.extend(n for n in names if n in {"os", "signal", "subprocess", "multiprocessing"})
        self.assertEqual(forbidden, [], f"real IPC imports in signals.py: {forbidden}")
        calls = {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        }
        self.assertNotIn("kill", calls)

    def test_docs_match_actual_behaviour(self):
        recorded: list[tuple[int, int]] = []
        dispatcher = SignalDispatcher()
        dispatcher.register_handler("SIGUSR1", lambda signum, ctx: recorded.append((os.getpid(), signum)))
        result = dispatcher.send_signal(pid=987654, signum="SIGUSR1")
        # The callback ran here, synchronously; the supplied pid is only data.
        self.assertEqual(recorded, [(os.getpid(), 10)])
        self.assertEqual(result["pid"], 987654)
        self.assertEqual(result["action"], "handled_by_custom_callback")


if __name__ == "__main__":
    unittest.main()
