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

"""UmerOS /examples end-to-end zero-trust demo script.  [EXPERIMENTAL]

Reference starter wiring the zero-trust capability gate, HMAC-signed IPC,
HAL, quantum simulation and the hybrid scheduler together.  Privileged
surfaces are gated and IPC messages are authenticated -- both are required
in real code (§4.2).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging

from core.capability_gate import gate, CAP_SYS_ADMIN, CAP_NET_SEND
from kernel.ipc import SynchronousIPCFastpath
from kernel.hal import HAL

log = logging.getLogger("UmerOS.Examples.RunDemo")

# Demo-only symmetric key; real code MUST load a provisioned key from a
# secure store and never hardcode it (§4.2).
_DEMO_IPC_KEY = b"umeros-demo-ipc-key"


def sign_ipc_message(payload: bytes, key: bytes = _DEMO_IPC_KEY) -> str:
    """Return an HMAC-SHA3-512 tag authenticating an IPC payload (§4.2).

    Args:
        payload: Raw IPC message bytes to authenticate.
        key: Symmetric MAC key (demo default only).

    Returns:
        Hex-encoded HMAC-SHA3-512 tag.
    """
    return hmac.new(key, payload, hashlib.sha3_512).hexdigest()


def verify_ipc_message(payload: bytes, tag: str,
                       key: bytes = _DEMO_IPC_KEY) -> bool:
    """Verify an HMAC-SHA3-512 IPC tag in constant time (§4.2).

    Args:
        payload: Raw IPC message bytes received.
        tag: Hex-encoded HMAC tag supplied with the message.
        key: Symmetric MAC key (demo default only).

    Returns:
        True iff the tag matches the payload under ``key``.
    """
    return hmac.compare_digest(sign_ipc_message(payload, key), tag)


async def demo() -> None:
    """Run a zero-trust demo of capability-gated HAL and HMAC-signed IPC.

    HAL and IPC access are gated by the zero-trust capability bridge and IPC
    messages are HMAC-authenticated -- both are required in real code.

    Raises:
        PermissionError: If the caller lacks ``CAP_SYS_ADMIN`` or
            ``CAP_NET_SEND`` under a wired/strict capability gate.
    """
    # Zero-trust: privileged hardware access requires CAP_SYS_ADMIN (§4.2).
    gate.require(CAP_SYS_ADMIN)
    try:
        hal = HAL()
        log.info("[demo] HAL init device 1: %s", hal.init_device(1))
        log.info("[demo] HAL read reg: %s", hal.read_register(1, 10))
    except OSError as exc:
        log.info("[demo] HAL native library unavailable (%s); skipping HW", exc)

    # Zero-trust: IPC requires CAP_NET_SEND and HMAC-signed messages (§4.2).
    gate.require(CAP_NET_SEND)
    ipc = SynchronousIPCFastpath()
    payload = b"q_orchestrator:ready"
    tag = sign_ipc_message(payload)
    log.info("[demo] signed IPC verified: %s", verify_ipc_message(payload, tag))
    log.info("[demo] tampered IPC rejected: %s",
             not verify_ipc_message(b"q_orchestrator:bogus", tag))
    ipc.register_handler(1, lambda *args, **kwargs: "ok")
    log.info("[demo] zero-trust demo complete")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(demo())
