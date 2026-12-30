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
"""
Post-Quantum Cryptography Engine

Provides key generation, encryption, decryption, and digital signatures
using algorithms resistant to quantum-computer attacks.

Current implementation:
  * Symmetric encryption: AES-256-GCM (``cryptography`` is required; there is
    no insecure fallback).
  * Master key: 32 bytes loaded from ``UMEROS_CRYPTO_KEY_FILE`` / an explicit
    key file (created with mode 0600 on first use), or injected directly via
    ``master_key=`` (e.g. derived from a KMS).  The key is persisted, so
    ciphertext survives a restart and separate engine instances sharing the
    key file interoperate.
  * Digital signatures: CRYSTALS-Dilithium3 via ``liboqs-python`` when that
    library is installed (``backend == "liboqs-dilithium3"``); otherwise an
    honestly-labelled HMAC-SHA512 placeholder (a symmetric MAC, not a
    signature; ``backend == "hmac-sha512-fallback"``).  Check
    ``is_post_quantum`` before relying on quantum-safe properties.

The public API is designed so swapping in Kyber/Dilithium from liboqs-python
requires zero call-site changes.

Equivalent to crypto/ subsystem.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from pathlib import Path

log = logging.getLogger("UmerOS.Crypto")

_KEY_BYTES = 32
_DILITHIUM_ALG = "Dilithium3"
_KEY_DIR_MODE = 0o700
_KEY_FILE_MODE = 0o600

# Optional post-quantum backend.  The guard catches BaseException-derived
# failures too: broken liboqs wheels call sys.exit(1) from their own module
# import when the native shared library is missing, and a plain
# ``except ImportError`` would let that SystemExit escape.
try:  # pragma: no cover - depends on the optional native library
    import oqs  # type: ignore

    _LIBOQS_AVAILABLE = True
except BaseException as exc:  # noqa: BLE001 - optional dependency must degrade
    oqs = None  # type: ignore[assignment]
    _LIBOQS_AVAILABLE = False
    if isinstance(exc, SystemExit):
        log.warning(
            "liboqs import attempted to exit the process (broken wheel or "
            "missing native library) - using the HMAC-SHA512 placeholder."
        )
    else:
        log.info(
            "liboqs not installed - using the HMAC-SHA512 placeholder for "
            "signatures (symmetric MAC, not post-quantum)."
        )


class CryptoKeyError(ValueError):
    """Raised when a persisted crypto key file is missing, malformed or unreadable."""


def default_key_path() -> Path:
    """Return the default master-key path (``UMEROS_CRYPTO_KEY_FILE`` overrides)."""
    override = os.environ.get("UMEROS_CRYPTO_KEY_FILE")
    if override:
        return Path(override)
    return Path.home() / ".umeros" / "keys" / "crypto_engine.key"


def _chmod_strict(path: Path, mode: int) -> None:
    """Best-effort chmod; POSIX semantics only (no-op-ish on Windows)."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _ensure_parent_dir(path: Path) -> None:
    parent = path.parent
    existed = parent.exists()
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.error("Unable to create key directory %s: %s", parent, exc)
        raise CryptoKeyError(f"Unable to create key directory {parent}") from exc
    if not existed:
        _chmod_strict(parent, _KEY_DIR_MODE)


def _write_private_file(path: Path, data: bytes) -> None:
    """Atomically write *data* to *path* with mode 0600."""
    _ensure_parent_dir(path)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, _KEY_FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)
    _chmod_strict(path, _KEY_FILE_MODE)


def _read_key_file(path: Path) -> bytes:
    """Read a 32-byte master key; malformed files are refused, not replaced."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        log.error("Unable to read crypto key file %s: %s", path, exc)
        raise CryptoKeyError(f"Unable to read crypto key file {path}") from exc
    if len(data) != _KEY_BYTES:
        log.error(
            "Malformed crypto key file %s: expected %d bytes, got %d",
            path,
            _KEY_BYTES,
            len(data),
        )
        raise CryptoKeyError(
            f"Malformed crypto key file {path}: expected {_KEY_BYTES} bytes, got {len(data)}"
        )
    return data


class CryptoEngine:
    """
    Post-Quantum Cryptography service for Umer OS.

    Provides:
        - Symmetric encryption (AES-256-GCM)
        - Key derivation (PBKDF2-HMAC-SHA512)
        - Digital signatures (Dilithium3 via liboqs when available; otherwise
          an HMAC-SHA512 placeholder - a symmetric MAC, not a signature)
        - Quantum-safe random bytes

    Args:
        key_file: Master-key file path (created with mode 0600 on first use).
            Defaults to ``UMEROS_CRYPTO_KEY_FILE`` or
            ``~/.umeros/keys/crypto_engine.key``.
        master_key: Optional 32-byte key injected directly (e.g. from a KMS).
            When supplied, no key file is read or created.
    """

    def __init__(
        self,
        key_file: str | os.PathLike[str] | None = None,
        *,
        master_key: bytes | None = None,
    ):
        # Require cryptography library - no insecure fallbacks
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise RuntimeError(
                "cryptography library is required for secure operation. "
                "Install with: pip install cryptography>=42.0.0"
            ) from exc

        self._key_path: Path | None
        if master_key is not None:
            if not isinstance(master_key, (bytes, bytearray)) or len(master_key) != _KEY_BYTES:
                raise CryptoKeyError(
                    f"master_key must be {_KEY_BYTES} bytes, got "
                    f"{len(master_key) if isinstance(master_key, (bytes, bytearray)) else type(master_key).__name__}"
                )
            self._master_key = bytes(master_key)
            self._key_path = None
        else:
            path = Path(key_file) if key_file is not None else default_key_path()
            self._master_key = self._load_or_create_master_key(path)
            self._key_path = path

        self._aesgcm = AESGCM(self._master_key)

        self._dilithium_signer = None
        self._dilithium_public_key: bytes | None = None
        self._dilithium_key_files: tuple[Path, Path] | None = None
        if _LIBOQS_AVAILABLE:
            self._init_dilithium(
                self._key_path.parent if self._key_path is not None else None,
                self._key_path.name if self._key_path is not None else None,
            )

        log.info(
            "CryptoEngine initialised: backend=%s, key_file=%s",
            self.backend,
            self._key_path if self._key_path is not None else "<injected>",
        )

    # ------------------------------------------------------------------
    # Master key persistence
    # ------------------------------------------------------------------
    @staticmethod
    def _load_or_create_master_key(path: Path) -> bytes:
        if path.exists():
            return _read_key_file(path)

        key = os.urandom(_KEY_BYTES)
        _ensure_parent_dir(path)
        try:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, _KEY_FILE_MODE)
        except FileExistsError:
            # Another process created the key first - use theirs.
            return _read_key_file(path)
        except OSError as exc:
            log.error("Unable to create crypto key file %s: %s", path, exc)
            raise CryptoKeyError(f"Unable to create crypto key file {path}") from exc
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(key)
        except BaseException:
            try:
                os.unlink(path)
            except OSError:
                pass
            raise
        _chmod_strict(path, _KEY_FILE_MODE)
        log.info("Generated new 256-bit master key at %s (mode 0600).", path)
        return key

    # ------------------------------------------------------------------
    # Optional Dilithium3 keypair (liboqs)
    # ------------------------------------------------------------------
    def _init_dilithium(self, key_dir: Path | None, key_stem: str | None) -> None:
        sk_path = pk_path = None
        if key_dir is not None and key_stem is not None:
            sk_path = key_dir / f"{key_stem}.dilithium_sk"
            pk_path = key_dir / f"{key_stem}.dilithium_pk"

        if sk_path is not None and sk_path.exists() and pk_path.exists():
            try:
                sk = sk_path.read_bytes()
                pk = pk_path.read_bytes()
            except OSError as exc:
                log.error("Unable to read Dilithium key files under %s: %s", key_dir, exc)
                raise CryptoKeyError("Unable to read Dilithium key files") from exc
            if not sk or not pk:
                log.error("Malformed Dilithium key files under %s.", key_dir)
                raise CryptoKeyError("Malformed Dilithium key files")
            try:
                self._dilithium_signer = oqs.Signature(_DILITHIUM_ALG, secret_key=sk)
            except Exception as exc:
                log.error("Unable to load Dilithium signing key: %s", exc)
                raise CryptoKeyError("Unable to load Dilithium signing key") from exc
            self._dilithium_public_key = pk
            self._dilithium_key_files = (sk_path, pk_path)
            log.info("Loaded Dilithium3 keypair from %s.", key_dir)
            return

        if sk_path is not None and (sk_path.exists() or pk_path.exists()):
            log.error(
                "Incomplete Dilithium keypair under %s (both .dilithium_sk and .dilithium_pk required).",
                key_dir,
            )
            raise CryptoKeyError("Incomplete Dilithium keypair")

        try:
            signer = oqs.Signature(_DILITHIUM_ALG)
            pk = bytes(signer.generate_keypair())
            sk = bytes(signer.export_secret_key())
        except Exception as exc:
            log.error("Unable to generate Dilithium3 keypair: %s", exc)
            raise CryptoKeyError("Unable to generate Dilithium3 keypair") from exc

        self._dilithium_signer = signer
        self._dilithium_public_key = pk
        if sk_path is not None and pk_path is not None:
            try:
                _write_private_file(sk_path, sk)
                _write_private_file(pk_path, pk)
                self._dilithium_key_files = (sk_path, pk_path)
                log.info("Generated and persisted Dilithium3 keypair under %s.", key_dir)
            except OSError as exc:
                log.warning(
                    "Could not persist Dilithium3 keypair under %s: %s (ephemeral pair in use).",
                    key_dir,
                    exc,
                )
        else:
            log.info("Generated ephemeral Dilithium3 keypair (no key file configured).")

    # ------------------------------------------------------------------
    # Backend reporting
    # ------------------------------------------------------------------
    @property
    def backend(self) -> str:
        """Active signature backend (``liboqs-dilithium3`` or ``hmac-sha512-fallback``)."""
        if self._dilithium_signer is not None:
            return "liboqs-dilithium3"
        return "hmac-sha512-fallback"

    @property
    def is_post_quantum(self) -> bool:
        """True only when real Dilithium3 (liboqs) is backing signatures."""
        return self._dilithium_signer is not None

    @property
    def public_key(self) -> bytes | None:
        """Dilithium public key bytes when liboqs is active, else ``None``."""
        return self._dilithium_public_key

    @property
    def key_file(self) -> Path | None:
        """Path of the persisted master-key file, or ``None`` when injected."""
        return self._key_path

    # ------------------------------------------------------------------
    # Key derivation
    # ------------------------------------------------------------------
    def derive_key(self, password: str, salt: bytes | None = None, iterations: int = 100_000) -> bytes:
        if salt is None:
            salt = os.urandom(16)
        key = hashlib.pbkdf2_hmac('sha512', password.encode(), salt, iterations)
        return key

    # ------------------------------------------------------------------
    # Symmetric encryption / decryption
    # ------------------------------------------------------------------
    def encrypt(self, plaintext: bytes) -> tuple[bytes, bytes]:
        """Returns (nonce, ciphertext) using AES-256-GCM authenticated encryption."""
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, plaintext, None)
        return nonce, ciphertext

    def decrypt(self, nonce: bytes, ciphertext: bytes) -> bytes:
        """Decrypt and verify ciphertext using AES-256-GCM."""
        return self._aesgcm.decrypt(nonce, ciphertext, None)

    # ------------------------------------------------------------------
    # Digital signatures (Dilithium3 via liboqs, else HMAC-SHA512 placeholder)
    # ------------------------------------------------------------------
    def sign(self, data: bytes) -> str:
        """Sign *data* and return a hex-encoded signature.

        With liboqs this is a real CRYSTALS-Dilithium3 signature (asymmetric:
        verification needs only :attr:`public_key`).  Without liboqs it falls
        back to an HMAC-SHA512 tag keyed with the master key - a symmetric MAC,
        not a signature; :attr:`backend` and :attr:`is_post_quantum` say which
        one is active.
        """
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("data must be bytes")
        if self._dilithium_signer is not None:
            raw = self._dilithium_signer.sign(bytes(data))
            return bytes(raw).hex()
        return hmac.new(self._master_key, bytes(data), hashlib.sha512).hexdigest()

    def verify(self, data: bytes, signature: str) -> bool:
        """Verify a hex signature produced by :meth:`sign`.

        Returns ``False`` (never raises) for a non-string, non-hex or invalid
        signature.  With liboqs only the public key is needed; the HMAC
        fallback compares in constant time against the shared-key tag.
        """
        if not isinstance(signature, str) or not isinstance(data, (bytes, bytearray)):
            return False
        if self._dilithium_public_key is not None:
            try:
                sig_bytes = bytes.fromhex(signature)
            except ValueError:
                return False
            if not sig_bytes:
                return False
            try:
                verifier = oqs.Signature(_DILITHIUM_ALG)
                return bool(verifier.verify(bytes(data), sig_bytes, self._dilithium_public_key))
            except Exception as exc:
                log.error("Dilithium verification failed: %s", exc)
                return False
        expected = self.sign(bytes(data))
        return hmac.compare_digest(expected, signature)

    # ------------------------------------------------------------------
    # Quantum-safe random
    # ------------------------------------------------------------------
    def random_bytes(self, length: int = 32) -> bytes:
        return os.urandom(length)
