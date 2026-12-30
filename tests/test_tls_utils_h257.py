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

"""H257 - tls_utils policy/doc mismatches and adjacent defects.

The row: ``create_ssl_context`` claimed TLS 1.3-first but defaulted to
``TLSv1_2``; ``run_uvicorn_secure`` defaulted to ``host="0.0.0.0"``.

Drift found three more defects in the same module: the deprecated
``ssl.OP_NO_TLSv1*`` flags raised ``DeprecationWarning``; ``SecureHTTPClient``
passed ``ssl=`` to ``httpx.AsyncHTTPTransport`` (httpx expects ``verify=``), so
it raised ``TypeError`` on enter; and every ``loguru`` call used printf ``%s``
placeholders, which loguru does not format.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import os
import pathlib
import ssl
import sys
import types
import unittest
import warnings
from unittest import mock

import httpx
from loguru import logger

import security.tls_utils as tls_utils
from security.tls_utils import (
    SecureHTTPClient,
    create_ssl_context,
    get_ssl_context,
    load_secret,
    run_uvicorn_secure,
)

MODULE_PATH = pathlib.Path(tls_utils.__file__)


class TestProtocolFloor(unittest.TestCase):

    def test_default_minimum_version_is_tls13(self):
        ctx = create_ssl_context()
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_tls12_is_opt_in(self):
        ctx = create_ssl_context(min_version=ssl.TLSVersion.TLSv1_2)
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)

    def test_legacy_alias_uses_tls13_floor(self):
        self.assertEqual(get_ssl_context().minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_no_deprecated_ssl_option_flags_are_used(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr.startswith("OP_NO_"):
                self.fail(f"deprecated ssl option flag used: {node.attr}")

    def test_creating_a_context_emits_no_deprecation_warning(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            create_ssl_context()
        deprecations = [w for w in caught if issubclass(w.category, DeprecationWarning)]
        self.assertEqual([str(w.message) for w in deprecations], [])


class TestVerificationPolicy(unittest.TestCase):

    def test_strict_default_requires_cert_and_hostname(self):
        ctx = create_ssl_context()
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

    def test_non_strict_skips_verification_but_keeps_protocol_floor(self):
        ctx = create_ssl_context(strict=False)
        self.assertFalse(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_NONE)
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_custom_ciphers_are_applied(self):
        ctx = create_ssl_context(
            min_version=ssl.TLSVersion.TLSv1_2,
            ciphers=["ECDHE-RSA-AES128-GCM-SHA256"],
        )
        names = {c["name"] for c in ctx.get_ciphers()}
        self.assertIn("ECDHE-RSA-AES128-GCM-SHA256", names)
        with self.assertRaises(ssl.SSLError):
            create_ssl_context(ciphers=["NOT-A-REAL-CIPHER"])


class TestUvicornBindDefault(unittest.TestCase):

    def test_host_default_is_loopback(self):
        default = inspect.signature(run_uvicorn_secure).parameters["host"].default
        self.assertEqual(default, "127.0.0.1")

    def test_default_bind_passes_loopback_to_uvicorn(self):
        calls = []
        fake_uvicorn = types.ModuleType("uvicorn")
        fake_uvicorn.run = lambda *a, **kw: calls.append((a, kw))
        with mock.patch.dict(sys.modules, {"uvicorn": fake_uvicorn}):
            run_uvicorn_secure(object(), ssl_certfile="cert.pem", ssl_keyfile="key.pem")
            run_uvicorn_secure(
                object(),
                host="0.0.0.0",
                port=9443,
                ssl_certfile="cert.pem",
                ssl_keyfile="key.pem",
            )
        self.assertEqual(calls[0][1]["host"], "127.0.0.1")
        self.assertEqual(calls[0][1]["port"], 8443)
        self.assertEqual(calls[1][1]["host"], "0.0.0.0")
        self.assertEqual(calls[1][1]["port"], 9443)


class TestSecureHTTPClient(unittest.TestCase):

    def test_transport_gets_verify_context_not_ssl_kwarg(self):
        captured = {}
        real_transport = httpx.AsyncHTTPTransport

        def recording_transport(**kwargs):
            captured.update(kwargs)
            return real_transport(**kwargs)

        async def run():
            async with SecureHTTPClient() as client:
                return client._client is not None

        with mock.patch.object(
            tls_utils.httpx, "AsyncHTTPTransport", side_effect=recording_transport
        ):
            entered = asyncio.run(run())
        self.assertTrue(entered)
        self.assertNotIn("ssl", captured)
        self.assertIn("verify", captured)
        self.assertIsInstance(captured["verify"], ssl.SSLContext)
        self.assertEqual(captured["verify"].minimum_version, ssl.TLSVersion.TLSv1_3)

    def test_request_outside_context_manager_raises(self):
        client = SecureHTTPClient()
        with self.assertRaises(RuntimeError):
            asyncio.run(client.get("https://example.invalid/"))


class TestLogging(unittest.TestCase):

    def test_loguru_messages_render_values(self):
        messages = []
        sink_id = logger.add(messages.append, level="DEBUG", format="{message}")
        try:
            create_ssl_context()
        finally:
            logger.remove(sink_id)
        joined = "\n".join(messages)
        self.assertIn("strict=True", joined)
        self.assertIn("min_version=TLSv1_3", joined)
        self.assertNotIn("%s", joined)

    def test_source_has_no_printf_placeholders_in_logger_calls(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                msg = node.args[0].value
                self.assertNotIn("%s", msg)
                self.assertNotIn("%d", msg)


class TestDocstrings(unittest.TestCase):

    def test_module_docstring_matches_the_implementation(self):
        doc = tls_utils.__doc__ or ""
        self.assertNotIn("TLS 1.3-first", doc)
        self.assertNotIn("HSTS", doc)
        self.assertNotIn("constant-time", doc)
        self.assertIn("TLS 1.3", doc)
        self.assertIn("127.0.0.1", doc)

    def test_create_ssl_context_docstring_states_the_tls13_default(self):
        doc = create_ssl_context.__doc__ or ""
        self.assertIn("TLSv1_3", doc)
        self.assertIn("TLSv1_2", doc)


class TestLoadSecret(unittest.TestCase):

    def test_env_var_wins(self):
        with mock.patch.dict(os.environ, {"UMEROS_H257_SECRET": "from-env"}):
            self.assertEqual(load_secret("UMEROS_H257_SECRET"), "from-env")

    def test_missing_secret_with_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UMEROS_H257_MISSING", None)
            self.assertEqual(load_secret("UMEROS_H257_MISSING", "fallback"), "fallback")

    def test_missing_secret_without_default_raises(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UMEROS_H257_MISSING2", None)
            with self.assertRaises(RuntimeError):
                load_secret("UMEROS_H257_MISSING2")

    def test_path_traversal_names_rejected(self):
        for bad in ("../etc/passwd", "a/b", "..", ".", "a\\b", ""):
            with self.subTest(name=bad):
                with self.assertRaises(ValueError):
                    load_secret(bad)


if __name__ == "__main__":
    unittest.main()
