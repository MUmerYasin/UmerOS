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

#!/usr/bin/env python3
"""UmerOS Security Sandbox — in-process, ADVISORY isolation.

This is NOT OS-level isolation: it does **not** create namespaces, seccomp
filters, or a real chroot. What it *does* provide, honestly:

  * a per-PID registry of granted capabilities (advisory, in-memory);
  * ``resolve_path`` — a real path-jail that rejects ``..``/symlink escapes
    via ``realpath`` + ``commonpath`` (fail-closed when the process has no
    ``fs_root`` configured);
  * ``check_permission`` — consults the real zero-trust
    ``core.capability_gate`` in addition to the local grant set;
  * ``verify_hash`` — SHA3-512 payload hash equality (integrity; no key,
    so it says nothing about *who* produced the payload);
  * ``verify_hmac`` — HMAC-SHA3-512 tag over the payload (authenticity via
    a shared secret - symmetric, not asymmetric code signing).

Real filesystem containment lives in ``kernel/umer_kernel.py``'s
``SecuritySandbox`` (which requires an explicit ``fs_root``); this module is
the user-space advisory layer. Callers MUST route through ``resolve_path``
for the jail to apply.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import logging
import os
import warnings
from dataclasses import dataclass, field
from typing import Dict, Optional, Set

log = logging.getLogger("UmerOS.Security.Sandbox")

# Zero-trust capability gate (H246): check_permission consults the real
# CapabilityManager-backed gate, not just the in-memory grant set.
try:
    from core.capability_gate import gate as _cap_gate
except Exception:  # pragma: no cover - standalone fallback
    import sys as _sys
    from pathlib import Path as _Path
    _proj = str(_Path(__file__).resolve().parents[1])
    if _proj not in _sys.path:
        _sys.path.insert(0, _proj)
    from core.capability_gate import gate as _cap_gate


@dataclass
class ProcessRecord:
    pid: int
    name: str
    permissions: Set[str] = field(default_factory=lambda: {"read"})
    fs_root: Optional[str] = None  # chroot-style jail; None = unconfined (fail-closed)

class SecuritySandbox:
    """
    Zero-trust process isolation manager.
    Compatible with UmerKernel's initialization sequence.
    """
    def __init__(self):
        self.processes: Dict[int, ProcessRecord] = {}
        log.info("Sandbox initialized with Zero-Trust defaults.")

    def register_process(self, pid: int, name: str, fs_root: Optional[str] = None):
        # fs_root deliberately has NO default of "/": a missing jail means the
        # process is unconfined and resolve_path fails closed for it.
        self.processes[pid] = ProcessRecord(pid=pid, name=name, fs_root=fs_root)
        log.info("Registered PID %d (%s) fs_root=%s", pid, name, fs_root)

    def grant_permission(self, pid: int, permission: str):
        if pid in self.processes:
            self.processes[pid].permissions.add(permission)

    def revoke_permission(self, pid: int, permission: str):
        if pid in self.processes:
            self.processes[pid].permissions.discard(permission)

    def check_permission(self, pid: int, permission: str) -> bool:
        if pid not in self.processes:
            log.warning("DENIED: PID %d is not registered.", pid)
            return False
        # Consult the real zero-trust gate first (H246): when a
        # CapabilityManager is wired and denies the capability, deny here too.
        try:
            _cap_gate.require(permission, pid=pid)
        except PermissionError:
            log.warning("DENIED: capability gate rejected %r for PID %d.", permission, pid)
            return False
        allowed = permission in self.processes[pid].permissions
        if not allowed:
            log.warning("DENIED: PID %d lacks %r.", pid, permission)
        return allowed

    def resolve_path(self, pid: int, path: str) -> str:
        """
        IMPROVED: Translates a process-relative path into its jailed absolute path.
        Uses os.path.realpath and os.path.commonpath to prevent ALL directory 
        traversal attacks (e.g., symlink escapes, complex '..' bypasses).
        """
        if pid not in self.processes:
            raise PermissionError(f"PID {pid} is not sandboxed.")
        
        fs_root = self.processes[pid].fs_root
        if not fs_root:
            # No jail configured -> fail closed (never treat "/" as a jail).
            raise PermissionError(f"PID {pid} has no fs_root jail configured.")
        jail = os.path.realpath(fs_root)
        # Join jail and requested path, then resolve all symlinks and '..' components
        target = os.path.realpath(os.path.join(jail, path.lstrip('/')))
        
        # Secure check: target MUST be strictly inside the jail
        try:
            common = os.path.commonpath([jail, target])
            if common != jail:
                raise PermissionError(f"Path traversal/jailbreak blocked: {path} resolved to {target}")
        except ValueError:
            # Occurs on Windows if paths resolve to different drives
            raise PermissionError(f"Invalid path resolution across drives: {path}")
        
        return target

    def verify_hash(self, pid: int, executable_payload: bytes, expected_hash: str) -> bool:
        """Return True when the payload's SHA3-512 digest matches *expected_hash*.

        This is an **integrity** check, not a signature: no key is involved, so
        anyone who can rewrite the payload can also rewrite the digest it is
        compared against. Use :meth:`verify_hmac` when you need to establish
        *who* produced the payload.
        """
        if not isinstance(expected_hash, str):
            return False
        computed_hash = hashlib.sha3_512(executable_payload).hexdigest()
        # Constant-time comparison to prevent timing attacks
        is_valid = _hmac.compare_digest(computed_hash, expected_hash)

        if not is_valid:
            log.critical("INTEGRITY CHECK FAILED: PID %d payload hash mismatch!", pid)
        else:
            log.info("Payload hash verified for PID %d.", pid)

        return is_valid

    def verify_hmac(
        self, pid: int, executable_payload: bytes, signature: str, key: bytes
    ) -> bool:
        """Verify an HMAC-SHA3-512 tag over *executable_payload*.

        Unlike :meth:`verify_hash`, this really does establish authenticity: an
        attacker who rewrites the payload cannot recompute the tag without the
        key. It is **symmetric** - sender and verifier hold the same secret -
        so it is not asymmetric code signing, and it is documented that way
        rather than called one.

        Args:
            pid: Process the payload belongs to (used for logging only).
            executable_payload: The bytes that were tagged.
            signature: Hex HMAC-SHA3-512 tag.
            key: Non-empty shared secret.

        Returns:
            True when the tag matches.

        Raises:
            ValueError: If *key* is empty or not bytes. A missing secret is a
                caller error, and returning False would hide it.
        """
        if not isinstance(key, (bytes, bytearray)) or not key:
            raise ValueError("verify_hmac requires a non-empty bytes key")
        if not isinstance(signature, str):
            return False
        expected = _hmac.new(bytes(key), executable_payload, hashlib.sha3_512).hexdigest()
        is_valid = _hmac.compare_digest(expected, signature)

        if not is_valid:
            log.critical("AUTHENTICITY CHECK FAILED: PID %d HMAC mismatch!", pid)
        else:
            log.info("HMAC verified for PID %d.", pid)

        return is_valid

    def verify_signature(self, pid: int, executable_payload: bytes, expected_hash: str) -> bool:
        """Deprecated alias of :meth:`verify_hash`. This is **not** signing.

        Kept so existing callers keep working. It performs the same keyless
        digest comparison, which proves nothing about who produced the payload;
        use :meth:`verify_hmac` for that.
        """
        warnings.warn(
            "SecuritySandbox.verify_signature() is a keyless hash comparison, "
            "not signature verification; use verify_hash() for integrity or "
            "verify_hmac() for authenticity.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.verify_hash(pid, executable_payload, expected_hash)

# ---------------------------------------------------------------------------
# Selftest
# ---------------------------------------------------------------------------


def _selftest() -> bool:
    """Exercise SecuritySandbox: capabilities, path jail, hash and HMAC checks."""
    import hashlib as _hashlib
    import hmac as _hmac_mod
    import tempfile

    try:
        sb = SecuritySandbox()
        sb.register_process(1, "selftest", fs_root=None)
        assert sb.check_permission(1, "read") is True
        assert sb.check_permission(1, "write") is False
        sb.grant_permission(1, "write")
        assert sb.check_permission(1, "write") is True
        sb.revoke_permission(1, "write")
        assert sb.check_permission(1, "write") is False
        try:
            sb.resolve_path(1, "etc/passwd")
        except PermissionError:
            pass
        else:
            raise AssertionError("resolve_path must fail closed without an fs_root jail")
        with tempfile.TemporaryDirectory() as jail:
            sb.register_process(2, "jailed", fs_root=jail)
            inside = sb.resolve_path(2, "sub/file.txt")
            assert os.path.commonpath([os.path.realpath(jail), inside]) == os.path.realpath(jail)
            try:
                sb.resolve_path(2, "../escape.txt")
            except PermissionError:
                pass
            else:
                raise AssertionError("resolve_path must block traversal outside the jail")
        payload = b"sandbox-selftest"
        digest = _hashlib.sha3_512(payload).hexdigest()
        assert sb.verify_hash(1, payload, digest) is True
        assert sb.verify_hash(1, payload, "0" * 128) is False
        key = b"k" * 32
        tag = _hmac_mod.new(key, payload, _hashlib.sha3_512).hexdigest()
        assert sb.verify_hmac(1, payload, tag, key) is True
        assert sb.verify_hmac(1, payload, "0" * 128, key) is False
        return True
    except Exception as exc:
        import traceback

        traceback.print_exc()
        print(f"security.sandbox _selftest FAILED: {exc}")
        return False
