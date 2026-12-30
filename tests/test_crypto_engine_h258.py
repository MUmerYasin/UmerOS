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

"""H258 - CryptoEngine: persisted master key (0600), optional liboqs Dilithium3,
honest HMAC-SHA512 fallback, logging instead of print.
"""
from __future__ import annotations

import ast
import contextlib
import hashlib
import hmac
import io
import os
import pathlib
import stat
import tempfile
import types
import unittest
from unittest import mock

import security.crypto_engine as crypto_engine
from security.crypto_engine import CryptoEngine, CryptoKeyError, default_key_path

MODULE_PATH = pathlib.Path(crypto_engine.__file__)


class _FakeSignature:
    """Minimal stand-in for ``oqs.Signature`` used to exercise the liboqs path."""

    def __init__(self, alg, secret_key=None):
        if alg != "Dilithium3":
            raise ValueError(f"unsupported algorithm {alg!r}")
        self._sk = bytes(secret_key) if secret_key is not None else None
        self._pk = self._derive_pk(self._sk) if self._sk is not None else None

    @staticmethod
    def _derive_pk(sk: bytes) -> bytes:
        return hashlib.sha256(b"pk:" + sk).digest()

    def generate_keypair(self):
        self._sk = os.urandom(32)
        self._pk = self._derive_pk(self._sk)
        return self._pk

    def export_secret_key(self):
        return self._sk

    def export_public_key(self):
        return self._pk

    def sign(self, message):
        return hashlib.sha256(b"sig:" + self._pk + b":" + message).digest()

    def verify(self, message, signature, public_key):
        expected = hashlib.sha256(b"sig:" + public_key + b":" + message).digest()
        return hmac.compare_digest(expected, bytes(signature))


@contextlib.contextmanager
def _fake_liboqs():
    fake = types.ModuleType("oqs")
    fake.Signature = _FakeSignature
    with mock.patch.object(crypto_engine, "_LIBOQS_AVAILABLE", True), mock.patch.object(
        crypto_engine, "oqs", fake, create=True
    ):
        yield fake


class TestMasterKeyPersistence(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.key_path = self.tmp / "keys" / "crypto.key"

    def tearDown(self):
        self._tmp.cleanup()

    def test_key_file_created_with_32_bytes_and_0600(self):
        eng = CryptoEngine(key_file=self.key_path)
        self.assertEqual(eng.key_file, self.key_path)
        self.assertTrue(self.key_path.is_file())
        self.assertEqual(len(self.key_path.read_bytes()), 32)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.key_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(self.key_path.parent.stat().st_mode), 0o700)

    def test_restart_preserves_key_and_cross_verifies(self):
        eng1 = CryptoEngine(key_file=self.key_path)
        key_bytes = self.key_path.read_bytes()
        nonce, ciphertext = eng1.encrypt(b"top secret payload")
        signature = eng1.sign(b"message one")

        eng2 = CryptoEngine(key_file=self.key_path)
        self.assertEqual(self.key_path.read_bytes(), key_bytes, "key must not be regenerated")
        self.assertEqual(eng2.decrypt(nonce, ciphertext), b"top secret payload")
        self.assertTrue(eng2.verify(b"message one", signature))
        self.assertFalse(eng2.verify(b"message two", signature))
        # the second instance signs and the first verifies
        sig2 = eng2.sign(b"message two")
        self.assertTrue(eng1.verify(b"message two", sig2))

    def test_malformed_key_file_is_refused_not_replaced(self):
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path.write_bytes(b"too-short")
        with self.assertLogs("UmerOS.Crypto", level="ERROR"):
            with self.assertRaises(CryptoKeyError):
                CryptoEngine(key_file=self.key_path)
        self.assertEqual(self.key_path.read_bytes(), b"too-short")

    def test_injected_master_key_interoperates_without_files(self):
        key = b"k" * 32
        eng_a = CryptoEngine(master_key=key)
        eng_b = CryptoEngine(master_key=key)
        self.assertIsNone(eng_a.key_file)
        nonce, ct = eng_a.encrypt(b"injected key data")
        self.assertEqual(eng_b.decrypt(nonce, ct), b"injected key data")
        self.assertTrue(eng_b.verify(b"x", eng_a.sign(b"x")))
        self.assertFalse(eng_b.verify(b"x", eng_a.sign(b"y")))

    def test_invalid_master_key_length_rejected(self):
        with self.assertRaises(CryptoKeyError):
            CryptoEngine(master_key=b"short")
        with self.assertRaises(CryptoKeyError):
            CryptoEngine(master_key="not-bytes")  # type: ignore[arg-type]

    def test_env_var_overrides_default_key_path(self):
        env_path = self.tmp / "env" / "master.key"
        with mock.patch.dict(os.environ, {"UMEROS_CRYPTO_KEY_FILE": str(env_path)}):
            self.assertEqual(default_key_path(), env_path)
            eng = CryptoEngine()
        self.assertEqual(eng.key_file, env_path)
        self.assertTrue(env_path.is_file())
        self.assertEqual(len(env_path.read_bytes()), 32)


class TestSignatureBackends(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.key_path = self.tmp / "keys" / "crypto.key"

    def tearDown(self):
        self._tmp.cleanup()

    @unittest.skipIf(
        crypto_engine._LIBOQS_AVAILABLE,
        "liboqs is installed; the fallback backend is not active",
    )
    def test_fallback_backend_is_honestly_labelled(self):
        eng = CryptoEngine(key_file=self.key_path)
        self.assertEqual(eng.backend, "hmac-sha512-fallback")
        self.assertFalse(eng.is_post_quantum)
        self.assertIsNone(eng.public_key)
        sig = eng.sign(b"data")
        self.assertEqual(len(sig), 128)
        int(sig, 16)  # hex
        self.assertTrue(eng.verify(b"data", sig))
        self.assertFalse(eng.verify(b"other", sig))
        for bad in (None, b"bytes", 123, "", "zz" * 64):
            self.assertFalse(eng.verify(b"data", bad))

    def test_liboqs_backend_when_available(self):
        with _fake_liboqs():
            eng = CryptoEngine(key_file=self.key_path)
            self.assertEqual(eng.backend, "liboqs-dilithium3")
            self.assertTrue(eng.is_post_quantum)
            self.assertIsInstance(eng.public_key, bytes)
            self.assertTrue(eng.public_key)
            sig = eng.sign(b"quantum message")
            self.assertTrue(eng.verify(b"quantum message", sig))
            self.assertFalse(eng.verify(b"tampered", sig))
            self.assertFalse(eng.verify(b"quantum message", "not-hex"))
            self.assertFalse(eng.verify(b"quantum message", ""))

    def test_dilithium_keypair_persisted_and_reloaded(self):
        with _fake_liboqs():
            eng1 = CryptoEngine(key_file=self.key_path)
            sk_path = self.key_path.with_name(self.key_path.name + ".dilithium_sk")
            pk_path = self.key_path.with_name(self.key_path.name + ".dilithium_pk")
            self.assertTrue(sk_path.is_file() and pk_path.is_file())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(sk_path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(pk_path.stat().st_mode), 0o600)
            sig1 = eng1.sign(b"persisted")
            eng2 = CryptoEngine(key_file=self.key_path)
            self.assertEqual(eng2.public_key, eng1.public_key)
            self.assertTrue(eng2.verify(b"persisted", sig1))
            sig2 = eng2.sign(b"second")
            self.assertTrue(eng1.verify(b"second", sig2))

    def test_incomplete_dilithium_keypair_refused(self):
        with _fake_liboqs():
            CryptoEngine(key_file=self.key_path)
            pk_path = self.key_path.with_name(self.key_path.name + ".dilithium_pk")
            pk_path.unlink()
            with self.assertLogs("UmerOS.Crypto", level="ERROR"):
                with self.assertRaises(CryptoKeyError):
                    CryptoEngine(key_file=self.key_path)

    def test_malformed_dilithium_keypair_refused(self):
        with _fake_liboqs():
            CryptoEngine(key_file=self.key_path)
            sk_path = self.key_path.with_name(self.key_path.name + ".dilithium_sk")
            sk_path.write_bytes(b"")
            with self.assertLogs("UmerOS.Crypto", level="ERROR"):
                with self.assertRaises(CryptoKeyError):
                    CryptoEngine(key_file=self.key_path)


class TestEncryptionAndHelpers(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.eng = CryptoEngine(key_file=pathlib.Path(self._tmp.name) / "k.key")

    def tearDown(self):
        self._tmp.cleanup()

    def test_encrypt_decrypt_roundtrip(self):
        nonce, ct = self.eng.encrypt(b"secret")
        self.assertEqual(len(nonce), 12)
        self.assertEqual(self.eng.decrypt(nonce, ct), b"secret")

    def test_tampered_ciphertext_rejected(self):
        nonce, ct = self.eng.encrypt(b"secret")
        tampered = bytearray(ct)
        tampered[-1] ^= 0x01
        with self.assertRaises(Exception):
            self.eng.decrypt(nonce, bytes(tampered))

    def test_random_bytes(self):
        self.assertEqual(len(self.eng.random_bytes(16)), 16)
        self.assertEqual(len(self.eng.random_bytes()), 32)
        self.assertNotEqual(self.eng.random_bytes(16), self.eng.random_bytes(16))

    def test_derive_key_deterministic(self):
        salt = b"s" * 16
        k1 = self.eng.derive_key("password", salt, iterations=1000)
        k2 = self.eng.derive_key("password", salt, iterations=1000)
        self.assertEqual(k1, k2)
        self.assertEqual(len(k1), 64)
        self.assertNotEqual(k1, self.eng.derive_key("other", salt, iterations=1000))


class TestLoggingNotPrint(unittest.TestCase):

    def test_init_logs_and_does_not_print(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_path = pathlib.Path(tmp) / "k.key"
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                with self.assertLogs("UmerOS.Crypto", level="INFO") as logs:
                    CryptoEngine(key_file=key_path)
            self.assertEqual(out.getvalue(), "")
            joined = "\n".join(logs.output)
            self.assertIn("CryptoEngine initialised", joined)
            self.assertIn("backend=", joined)

    def test_source_has_no_print_calls(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                self.fail(f"print() call remains at line {node.lineno}")

    def test_source_uses_logging_and_no_ephemeral_master_key(self):
        text = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('log = logging.getLogger("UmerOS.Crypto")', text)
        self.assertNotIn("self._master_key = os.urandom", text)


if __name__ == "__main__":
    unittest.main()
