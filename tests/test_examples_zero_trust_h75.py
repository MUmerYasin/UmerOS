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

"""H75 - ``examples/run_demo.py`` models the §4.2 zero-trust pattern.

Drift-recon: the demo called ``HAL.init_device``/``read_register`` and
``IPCBroker.register`` with no capability gate and no HMAC-signed IPC; drift
also showed ``IPCBroker`` no longer exists and ``HybridScheduler``'s API
changed, so the demo did not even import.  Rewrote it to gate HAL behind
``CAP_SYS_ADMIN`` and IPC behind ``CAP_NET_SEND``, authenticate IPC payloads
with HMAC-SHA3-512, and note that both are required in real code.  This pins
the fail-closed gate, HMAC sign/verify (including tamper rejection), and the
preserved H74 baseline.
"""
from __future__ import annotations

import ast
import asyncio
import pathlib
import unittest
from unittest import mock

from core.capability_gate import gate

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO = ROOT / "examples" / "run_demo.py"


class _AllowAll:
    def query(self, pid: int, cap: str) -> bool:
        return True


class _DenyAll:
    def query(self, pid: int, cap: str) -> bool:
        return False


class TestExamplesZeroTrustH75(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = gate.snapshot()

    def tearDown(self) -> None:
        gate.restore(self._saved)

    def test_source_gates_and_hmac(self) -> None:
        import examples.run_demo as rd
        src = DEMO.read_bytes().decode("utf-8")
        tree = ast.parse(src)
        calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)]
        self.assertTrue(any("gate.require(CAP_SYS_ADMIN)" in c for c in calls))
        self.assertTrue(any("gate.require(CAP_NET_SEND)" in c for c in calls))
        self.assertIn("hmac.new", src)
        self.assertIn("hmac.compare_digest", src)
        self.assertIn("required in real code", src)
        self.assertNotIn("IPCBroker", src)
        self.assertNotIn("success_prob", src)
        self.assertIn("SynchronousIPCFastpath", src)
        self.assertTrue(callable(rd.sign_ipc_message))
        self.assertTrue(callable(rd.verify_ipc_message))

    def test_hmac_sign_verify_and_tamper(self) -> None:
        import examples.run_demo as rd
        payload = b"q_orchestrator:ready"
        tag = rd.sign_ipc_message(payload)
        self.assertTrue(rd.verify_ipc_message(payload, tag))
        self.assertFalse(rd.verify_ipc_message(payload + b"!", tag))
        self.assertFalse(rd.verify_ipc_message(payload, "0" * len(tag)))
        # wrong key fails
        self.assertFalse(rd.verify_ipc_message(payload, tag, key=b"other-key"))

    def test_demo_fail_closed_without_capability(self) -> None:
        import examples.run_demo as rd
        gate.wire(_DenyAll())
        with mock.patch("examples.run_demo.HAL") as hal:
            with self.assertRaises(PermissionError):
                asyncio.run(rd.demo())
            hal.assert_not_called()

    def test_demo_runs_with_capability(self) -> None:
        import examples.run_demo as rd
        gate.wire(_AllowAll())
        with mock.patch("examples.run_demo.HAL") as hal:
            hal.return_value.init_device.return_value = True
            hal.return_value.read_register.return_value = 42
            asyncio.run(rd.demo())
            hal.return_value.init_device.assert_called_once_with(1)
            hal.return_value.read_register.assert_called_once_with(1, 10)

    def test_h74_baseline_preserved(self) -> None:
        raw = DEMO.read_bytes()
        self.assertNotIn(b"\r\r\n", raw)
        src = raw.decode("utf-8")
        self.assertIn("[EXPERIMENTAL]", src)
        self.assertIn("from __future__ import annotations", src)
        self.assertIn("Author:  Umer OS Project", src)
        self.assertIn("License: GPL-3.0 (GNU General Public License v3)", src)


if __name__ == "__main__":
    unittest.main()
