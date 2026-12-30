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

"""
Umer OS Security Subsystem  [TODAY - zero-trust]
================================================
Implements the core security primitives for Umer OS:

  SecuritySandbox      - per-process capability isolation (sandbox.py).
  SecureBoot           - image hash verification at startup.
  IPCAuthenticator     - HMAC-SHA3-256 signing with anti-replay verification.
  AIBehavioralMonitor  - heuristic behavioural monitoring (rule-based; no model).

Zero-trust model:
  - No process is trusted by default.
  - Every operation requires a valid capability OR explicit kernel grant.
  - Every IPC message is signed; unsigned messages are dropped.
  - Every image loaded at boot is hash-verified against the trust store.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
# CRITICAL: __future__ imports must be at the very top
from __future__ import annotations
import hashlib
import hmac as _hmac
import json
import logging
import os
import secrets
import threading
import time
from typing import Dict, List, Optional, Set, Tuple

log = logging.getLogger("UmerOS.Security")

# ---------------------------------------------------------------------------
# SecureBoot (Upgraded with Strict Mode)
# ---------------------------------------------------------------------------
class SecureBoot:
    """Verifies kernel and service image integrity at boot time."""
    
    def __init__(self, strict_mode: bool = True):
        self._store: Dict[str, str] = {}
        self._strict_mode = strict_mode
        self._measurements: List[Dict] = []  # TPM-style measurement log
        self._lock: threading.Lock = threading.Lock()
        log.info("SecureBoot initialised (Strict Mode: %s)", strict_mode)

    # ------------------------------------------------------------------
    # Trust store
    # ------------------------------------------------------------------
    def register(self, name: str, expected_hash: str) -> None:
        """Add a component name and its expected SHA-3 hash to the trust store."""
        with self._lock:
            self._store[name] = expected_hash
        log.info("SecureBoot: registered '%s'.", name)

    def load_trust_store(self, path: str) -> bool:
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            with self._lock:
                self._store.update(data)
            log.info("Trust store loaded from '%s' (%d entries).", path, len(data))
            return True
        except (OSError, json.JSONDecodeError) as exc:
            log.error("Failed to load trust store '%s': %s", path, exc)
            return False

    # ------------------------------------------------------------------
    # Verification helpers
    # ------------------------------------------------------------------
    def _compute_file_hash(self, path: str) -> str:
        h = hashlib.sha3_256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def verify_image(self, path: str, expected_hash: Optional[str] = None) -> bool:
        name = os.path.basename(path)
        stored = expected_hash or self._store.get(name)

        # Zero-trust is FAIL-CLOSED. An unknown component (no
        # trust-store entry AND no caller-supplied expected_hash) has no basis
        # for trust and MUST be denied. The previous code returned True here
        # (fail-open), letting arbitrary, unverified images boot/load.
        if stored is None:
            if self._strict_mode:
                raise PermissionError(f"🚨 Zero-Trust Violation: Unknown component '{name}' blocked.")
            log.warning("Zero-Trust: denying unknown component '%s' (dev mode).", name)
            return False

        try:
            computed = self._compute_file_hash(path)
        except OSError as exc:
            log.error("SecureBoot: cannot read '%s': %s", path, exc)
            return False

        ok = _hmac.compare_digest(computed, stored.lower())
        self.record_measurement(name, computed)

        if not ok:
            log.critical("🚨 SecureBoot VIOLATION: '%s' hash mismatch!", path)
            return False

        log.debug("SecureBoot OK: '%s'.", name)
        return ok

    def verify_bytes(self, data: bytes, name: str, expected_hash: Optional[str] = None) -> bool:
        """Verify in-memory *data* against an expected SHA-3-256 hash."""
        stored = expected_hash or self._store.get(name)
        # Unknown component (no trust entry, no expected hash) is
        # denied in both strict and dev modes — fail-closed by default.
        if stored is None:
            if self._strict_mode:
                raise PermissionError(f"Zero-Trust Violation: Unknown component '{name}' blocked.")
            log.warning("Zero-Trust: denying unknown component '%s' (dev mode).", name)
            return False

        computed = hashlib.sha3_256(data).hexdigest()
        self.record_measurement(name, computed)
        return _hmac.compare_digest(computed, stored.lower())

    # ------------------------------------------------------------------
    # Measurement log
    # ------------------------------------------------------------------
    def record_measurement(self, component: str, hash_hex: str) -> None:
        entry = {"component": component, "hash": hash_hex, "ts": time.time()}
        with self._lock:
            self._measurements.append(entry)

    def get_measurement_log(self) -> List[Dict]:
        with self._lock:
            return list(self._measurements)

# ---------------------------------------------------------------------------
# IPCAuthenticator (Upgraded with Anti-Replay Protection)
# ---------------------------------------------------------------------------
class IPCAuthenticator:
    """Signs and verifies IPC messages with HMAC-SHA3-256 and blocks replays.

    Wire format: :meth:`sign_message` returns a 64-character hex MAC over the
    canonical JSON encoding of the payload, keyed with a 512-bit HMAC key.
    The MAC is deliberately deterministic - the same message always yields the
    same string - because callers cache and compare signatures.  That same
    property is exactly why replay detection is required: an attacker who
    captures a ``(message, MAC)`` pair can re-send it verbatim without ever
    learning the key.

    Replay defence therefore lives in the verifier, not in the MAC:

    * :meth:`verify_message` remembers every MAC it accepts for
      ``replay_window`` seconds and rejects a second presentation of the same
      MAC, so a captured IPC frame cannot be re-delivered to this instance.
    * The MAC is compared *before* anything is remembered.  An attacker must
      not be able to poison the replay cache with forged MACs and thereby lock
      legitimate traffic out of the accept path (a denial-of-service).
    * :meth:`sign_envelope` / :meth:`verify_envelope` are the opt-in form for
      callers that need replay protection to survive a restart or to hold
      across receiver instances: the envelope binds a timestamp and a random
      nonce into the signed bytes, so it is unique per call and valid only
      inside its ``ttl``.

    Both comparisons use :func:`hmac.compare_digest` (constant time).

    Args:
        key: Optional HMAC key.  64 random bytes are generated when omitted.
        replay_window: Seconds an accepted MAC is remembered.  ``0`` disables
            the per-instance cache (stateless callers only).
        max_entries: Hard cap on remembered MACs; the oldest half is dropped
            when a flood would otherwise exceed it.
        envelope_ttl: Default validity of a signed envelope, in seconds.
    """

    DEFAULT_REPLAY_WINDOW = 300.0
    DEFAULT_MAX_ENTRIES = 100_000
    DEFAULT_ENVELOPE_TTL = 60.0

    def __init__(
        self,
        key: Optional[bytes] = None,
        *,
        replay_window: float = DEFAULT_REPLAY_WINDOW,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        envelope_ttl: float = DEFAULT_ENVELOPE_TTL,
    ) -> None:
        # 64-byte key (512-bit) for quantum-resistant security margin
        self._key = key if key is not None else secrets.token_bytes(64)
        self._replay_window = max(0.0, float(replay_window))
        self._max_entries = max(1, int(max_entries))
        self._envelope_ttl = max(0.0, float(envelope_ttl))
        self._seen: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._last_prune = time.monotonic()

    # -- MAC ------------------------------------------------------------
    def _mac(self, payload: dict) -> str:
        """Return the hex HMAC-SHA3-256 of *payload*'s canonical JSON form."""
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return _hmac.new(self._key, raw, hashlib.sha3_256).hexdigest()

    # -- deterministic API (documented; signature kept stable) ----------
    def sign_message(self, msg: dict) -> str:
        """Return HMAC-SHA3-256 hex digest of the JSON-encoded message."""
        return self._mac(msg)

    def verify_message(self, msg: dict, signature: str) -> bool:
        """Return True when *signature* is authentic and not a replay."""
        if not isinstance(signature, str):
            return False
        expected = self._mac(msg)
        # Constant-time compare FIRST: never remember an unauthenticated MAC.
        if not _hmac.compare_digest(expected, signature):
            return False
        return self._remember(signature)

    # -- envelope API (nonce + timestamp; survives a restart) -----------
    def sign_envelope(self, msg: dict, *, ttl: Optional[float] = None) -> dict:
        """Return a copy of *msg* carrying ``timestamp``, ``nonce`` and ``mac``.

        The caller's dict is never mutated.  ``ttl`` defaults to
        ``envelope_ttl`` and travels inside the signed bytes, so the receiver
        validates against the sender's intent rather than its own default.
        """
        envelope = dict(msg)
        envelope["timestamp"] = time.time()
        envelope["nonce"] = secrets.token_hex(16)
        envelope["ttl"] = self._envelope_ttl if ttl is None else max(0.0, float(ttl))
        envelope["mac"] = self._mac(envelope)
        return envelope

    def verify_envelope(self, envelope: dict) -> bool:
        """Return True when *envelope* is authentic, fresh and unused.

        Total function: malformed input yields False rather than raising,
        because envelopes arrive from untrusted peers.
        """
        if not isinstance(envelope, dict):
            return False
        mac = envelope.get("mac")
        nonce = envelope.get("nonce")
        timestamp = envelope.get("timestamp")
        if not isinstance(mac, str) or not isinstance(nonce, str):
            return False
        if not isinstance(timestamp, (int, float)) or isinstance(timestamp, bool):
            return False
        try:
            body = {k: v for k, v in envelope.items() if k != "mac"}
            expected = self._mac(body)
        except (TypeError, ValueError):
            return False
        if not _hmac.compare_digest(expected, mac):
            return False
        ttl = body.get("ttl", self._envelope_ttl)
        if not isinstance(ttl, (int, float)) or isinstance(ttl, bool):
            return False
        age = time.time() - float(timestamp)
        # Reject stale envelopes *and* ones stamped implausibly far in the
        # future: otherwise a bad sender clock buys an attacker an unbounded
        # validity period.
        if age > float(ttl) or age < -float(ttl):
            log.warning("IPC replay blocked: envelope outside its validity window.")
            return False
        return self._remember(nonce)

    # -- shared replay cache --------------------------------------------
    def _remember(self, key: str) -> bool:
        """Record *key* as used; return False when it was already present."""
        if self._replay_window <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            if key in self._seen:
                log.warning("IPC replay blocked: duplicate frame rejected.")
                return False
            self._seen[key] = now
            return True

    def _prune(self, now: float) -> None:
        """Drop expired entries and enforce the hard cap.  Caller holds _lock."""
        if not self._seen:
            self._last_prune = now
            return
        overdue = now - self._last_prune >= self._replay_window
        if not overdue and len(self._seen) < self._max_entries:
            return
        cutoff = now - self._replay_window
        for key in [k for k, seen in self._seen.items() if seen <= cutoff]:
            del self._seen[key]
        if len(self._seen) >= self._max_entries:
            # Bounded-memory fallback under a flood: forget the oldest half.
            # Only ever reached once memory is already exhausted, and only
            # costs accuracy for MACs still inside the window.
            ordered = sorted(self._seen.items(), key=lambda item: item[1])
            for key, _ in ordered[: len(ordered) // 2]:
                del self._seen[key]
        self._last_prune = now

    def rotate_key(self) -> None:
        """Replace the current key with a fresh random one (invalidates old sigs)."""
        self._key = secrets.token_bytes(64)
        with self._lock:
            self._seen.clear()
            self._last_prune = time.monotonic()
        log.info("IPCAuthenticator: HMAC key rotated.")

# ---------------------------------------------------------------------------
# AIBehavioralMonitor (New Feature)
# ---------------------------------------------------------------------------
class AIBehavioralMonitor:
    """Heuristic, rule-based behavioural monitor - **not** a trained model.

    The historical name is kept because the GUI and the module docstring refer
    to it, but nothing here learns: the decision is a static deny-table of
    ``(process, capability)`` pairs.  It is documented that way so no caller
    mistakes it for anomaly detection with a model behind it.

    Three things make this an actual control rather than a log line:

    * **A quarantine that does something.**  :meth:`_trigger_quarantine`
      records the PID and revokes every capability the process holds in the
      ``SecuritySandbox`` it was constructed with, so
      ``sandbox.check_permission`` starts denying.  Without a sandbox the
      monitor still records and logs, and says in the reason that nothing was
      revoked.
    * **Sticky.**  Once quarantined, every later action for that PID is
      refused, including innocuous ones - a monitor that answers "safe" on the
      next call has not quarantined anything.
    * **Severity tiers.**  ``BLOCK`` pairs are impossible for that class of
      program and quarantine on the first hit; ``WARN`` pairs are merely
      unusual and need ``strike_threshold`` hits inside ``strike_window``, so
      ordinary behaviour cannot strip a process's capabilities on one event.

    Args:
        sandbox: Optional ``SecuritySandbox``.  When supplied, quarantine
            revokes the process's capabilities for real.
        strike_threshold: Hits on a ``WARN`` pair before quarantining.
        strike_window: Seconds after which a stale strike is forgotten, so a
            legitimate process cannot accumulate strikes over a long session
            while an attacker still cannot interleave clean actions to reset
            the count.
        rules: Optional rule table replacing :attr:`DEFAULT_RULES`.

    Note:
        ``process_name`` is supplied by the caller and is therefore spoofable.
        This is a defence-in-depth signal, **not** an authorization decision;
        the authoritative check remains ``SecuritySandbox.check_permission``.
    """

    BLOCK = "block"
    WARN = "warn"

    DEFAULT_RULES: Dict[Tuple[str, str], str] = {
        # Impossible for the program class -> quarantine immediately.
        ("text_editor", "network_access"): BLOCK,
        ("calculator", "kernel_module_load"): BLOCK,
        ("media_player", "process_injection"): BLOCK,
        # Unusual but legitimate (save games and configuration legitimately
        # land under a system path), so this warns and only quarantines on
        # repetition.  Downgraded from an unconditional block: that entry was
        # the false positive this row is about.
        ("game", "filesystem_write_system"): WARN,
    }

    STRIKE_WINDOW = 300.0

    def __init__(
        self,
        sandbox: Optional[object] = None,
        *,
        strike_threshold: int = 3,
        strike_window: float = STRIKE_WINDOW,
        rules: Optional[Dict[Tuple[str, str], str]] = None,
    ) -> None:
        self._sandbox = sandbox
        self._rules: Dict[Tuple[str, str], str] = dict(
            self.DEFAULT_RULES if rules is None else rules
        )
        self._strike_threshold = max(1, int(strike_threshold))
        self._strike_window = max(0.0, float(strike_window))
        self._strikes: Dict[int, Tuple[int, float]] = {}
        self._quarantined: Dict[int, str] = {}
        self._revoked: Dict[int, Set[str]] = {}
        # RLock: analyze_action holds it while calling _trigger_quarantine.
        self.lock = threading.RLock()

    # -- rule table -----------------------------------------------------
    @property
    def suspicious_patterns(self) -> frozenset:
        """The ``BLOCK``-severity pairs (read-only compatibility view)."""
        return frozenset(p for p, sev in self._rules.items() if sev == self.BLOCK)

    def add_rule(self, process_name: str, capability: str, severity: str = BLOCK) -> None:
        """Add or re-tune a rule.  *severity* is ``BLOCK`` or ``WARN``."""
        if severity not in (self.BLOCK, self.WARN):
            raise ValueError("severity must be BLOCK or WARN")
        with self.lock:
            self._rules[(str(process_name).lower(), str(capability))] = severity

    # -- evaluation -----------------------------------------------------
    def analyze_action(self, pid: int, process_name: str, action: str, resource: str) -> bool:
        """Return True when the action may proceed, False when it must not.

        A rule fires when either *action* or *resource* names the capability:
        in this API both are short capability identifiers (``network_access``,
        ``kernel_module_load``), not filesystem paths.

        A PID already under quarantine is refused unconditionally.
        """
        name = str(process_name).lower()
        with self.lock:
            if pid in self._quarantined:
                return False
            severity = None
            for key in ((name, action), (name, resource)):
                if key in self._rules:
                    severity = self._rules[key]
                    break
            if severity is None:
                return True
            if severity == self.BLOCK:
                self._trigger_quarantine(
                    pid, process_name, f"Blocked capability {action!r} on {resource!r}"
                )
                return False
            count, last = self._strikes.get(pid, (0, float("-inf")))
            if time.monotonic() - last > self._strike_window:
                count = 0
            count += 1
            self._strikes[pid] = (count, time.monotonic())
            if count < self._strike_threshold:
                log.warning(
                    "Behavioural monitor: PID %d (%s) %s on %s - strike %d/%d.",
                    pid, process_name, action, resource, count, self._strike_threshold,
                )
                return True
            self._trigger_quarantine(
                pid, process_name,
                f"Repeated suspicious capability {action!r} ({count} strikes)",
            )
            return False

    # -- quarantine -----------------------------------------------------
    def _trigger_quarantine(self, pid: int, process_name: str, reason: str) -> None:
        """Record the quarantine and revoke the process's sandbox capabilities.

        The stored reason carries the outcome, so ``quarantine_reason()`` says
        whether capabilities were actually revoked rather than leaving that
        fact in a log line nobody reads.
        """
        with self.lock:
            if pid in self._quarantined:
                return
            revoked, detail = self._revoke_capabilities(pid)
            record = f"{reason} [{detail}]"
            self._quarantined[pid] = record
        log.critical(
            "\U0001F6A8 [SECURITY] PID %d (%s) QUARANTINED: %s",
            pid, process_name, record,
        )

    def _revoke_capabilities(self, pid: int) -> Tuple[Set[str], str]:
        """Revoke every capability *pid* holds; return ``(revoked, detail)``."""
        sandbox = self._sandbox
        if sandbox is None:
            return set(), "no sandbox attached - capabilities NOT revoked"
        records = getattr(sandbox, "processes", None)
        if not isinstance(records, dict) or pid not in records:
            return set(), "PID not registered in sandbox - capabilities NOT revoked"
        held = set(getattr(records[pid], "permissions", ()) or ())
        for capability in held:
            try:
                sandbox.revoke_permission(pid, capability)
            except Exception:  # pragma: no cover - defensive
                log.warning("Failed to revoke %r from PID %d.", capability, pid)
        self._revoked[pid] = held
        return held, f"revoked {len(held)} capability/ies"

    def is_quarantined(self, pid: int) -> bool:
        """Return True when *pid* is under quarantine."""
        with self.lock:
            return pid in self._quarantined

    def quarantine_reason(self, pid: int) -> Optional[str]:
        """Return the recorded reason for *pid*, or None."""
        with self.lock:
            return self._quarantined.get(pid)

    @property
    def quarantined_pids(self) -> Tuple[int, ...]:
        """PIDs currently under quarantine, sorted."""
        with self.lock:
            return tuple(sorted(self._quarantined))

    def quarantine(self, pid: int, reason: str = "manual quarantine") -> None:
        """Quarantine *pid* explicitly; same effect as a rule hit."""
        self._trigger_quarantine(pid, f"pid:{pid}", reason)

    def release(self, pid: int) -> bool:
        """Lift a quarantine and restore the revoked capabilities.

        Returns True when *pid* had been quarantined.  Grants are restored
        additively, so a capability re-granted while the process was
        quarantined is not lost.
        """
        with self.lock:
            if pid not in self._quarantined:
                return False
            del self._quarantined[pid]
            self._strikes.pop(pid, None)
            revoked = self._revoked.pop(pid, set())
        for capability in revoked:
            try:
                self._sandbox.grant_permission(pid, capability)
            except Exception:  # pragma: no cover - defensive
                log.warning("Failed to restore %r to PID %d.", capability, pid)
        log.info("PID %d released from quarantine.", pid)
        return True

# ---------------------------------------------------------------------------
# Convenience functions
# ---------------------------------------------------------------------------

def compute_sha3_256(data: bytes) -> str:
    """Compute SHA3-256 hex digest.

    Args:
        data: Input bytes.

    Returns:
        64-character lowercase hex string.
    """
    return hashlib.sha3_256(data).hexdigest()


def compute_sha3_512(data: bytes) -> str:
    """Compute SHA3-512 hex digest.

    Args:
        data: Input bytes.

    Returns:
        128-character lowercase hex string.
    """
    return hashlib.sha3_512(data).hexdigest()


def _selftest() -> bool:
    """Exercise SecureBoot, IPCAuthenticator, AIBehavioralMonitor and the hash helpers."""
    import tempfile

    try:
        # SecureBoot: fail-closed default, bytes + file verification, mismatch denied.
        sb = SecureBoot()
        assert sb._strict_mode is True
        payload = b"umer-selftest-image"
        digest = hashlib.sha3_256(payload).hexdigest()
        assert sb.verify_bytes(payload, "kernel", expected_hash=digest) is True
        assert sb.verify_bytes(payload + b"!", "kernel", expected_hash=digest) is False
        try:
            sb.verify_bytes(payload, "unknown-component")
        except PermissionError:
            pass
        else:
            raise AssertionError("SecureBoot must deny unknown components in strict mode")
        sb.register("kernel", digest)
        assert sb.verify_bytes(payload, "kernel") is True
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(payload)
            image_path = fh.name
        try:
            assert sb.verify_image(image_path, expected_hash=digest) is True
            assert sb.verify_image(image_path, expected_hash="0" * 64) is False
        finally:
            os.unlink(image_path)
        assert any(m["component"] == "kernel" for m in sb.get_measurement_log())

        # IPCAuthenticator: deterministic MAC, tamper + replay rejected, envelope round-trip.
        ipc = IPCAuthenticator()
        msg = {"op": "ping", "n": 1}
        sig = ipc.sign_message(msg)
        assert isinstance(sig, str) and len(sig) == 64
        assert ipc.verify_message(msg, sig) is True
        assert ipc.verify_message(msg, sig) is False  # replay rejected
        assert ipc.verify_message({"op": "pong", "n": 1}, sig) is False  # tampered
        env = ipc.sign_envelope(msg)
        assert ipc.verify_envelope(env) is True
        assert ipc.verify_envelope(env) is False
        ipc.rotate_key()
        assert ipc.verify_message(msg, sig) is False

        # AIBehavioralMonitor: a BLOCK rule quarantines and stays sticky.
        mon = AIBehavioralMonitor()
        assert mon.analyze_action(1, "text_editor", "network_access", "socket") is False
        assert mon.is_quarantined(1) is True
        assert mon.analyze_action(1, "text_editor", "read_file", "doc") is False

        # Hash helpers.
        assert compute_sha3_256(payload) == digest
        assert len(compute_sha3_512(payload)) == 128
        return True
    except Exception as exc:
        import traceback

        traceback.print_exc()
        print(f"security.security _selftest FAILED: {exc}")
        return False
