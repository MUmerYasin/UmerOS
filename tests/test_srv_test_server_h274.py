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

"""H274 - the loopback test HTTP server requires explicit opt-in and warns.

Drift-recon: ``WWWServiceHandler.start_test_server`` bound 127.0.0.1 (good)
but started an unauthenticated file server with no opt-in and no warning.
Its ``-> Tuple[...]`` annotation also referenced an unimported name.
"""
from __future__ import annotations

import http.client
import pathlib
import tempfile
import threading
import typing
import unittest
from unittest import mock

from srv import protocols
from srv.protocols import WWWServiceHandler


def _stop(thread: threading.Thread, server) -> None:
    server.shutdown()
    thread.join(timeout=3)
    server.server_close()


class TestTestServerOptIn(unittest.TestCase):

    def test_default_refuses_and_never_binds(self):
        with mock.patch.object(protocols.socketserver, "TCPServer") as fake:
            with self.assertRaisesRegex(PermissionError, "allow_unauthenticated=True"):
                WWWServiceHandler.start_test_server("/tmp")
        fake.assert_not_called()

    def test_truthy_non_bool_is_not_an_explicit_opt_in(self):
        with mock.patch.object(protocols.socketserver, "TCPServer") as fake:
            with self.assertRaises(PermissionError):
                WWWServiceHandler.start_test_server("/tmp", allow_unauthenticated="yes")
        fake.assert_not_called()

    def test_explicit_opt_in_stays_on_loopback_and_serves_doc_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "hello.txt").write_text("hello from docroot", encoding="utf-8")
            with mock.patch.object(protocols, "log") as logger:
                thread, server = WWWServiceHandler.start_test_server(
                    root, port=0, allow_unauthenticated=True
                )
            try:
                self.assertEqual(server.server_address[0], "127.0.0.1")
                self.assertTrue(thread.daemon)
                conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=3)
                conn.request("GET", "/hello.txt")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read().decode("utf-8"), "hello from docroot")
                conn.close()
                logger.warning.assert_called_once()
                message = logger.warning.call_args.args[0]
                self.assertIn("UNAUTHENTICATED", message)
                self.assertIn("127.0.0.1", message)
            finally:
                _stop(thread, server)

    def test_docstring_states_no_authentication(self):
        doc = WWWServiceHandler.start_test_server.__doc__ or ""
        self.assertIn("NO authentication", doc)
        self.assertIn("allow_unauthenticated=True", doc)

    def test_return_annotation_resolves(self):
        hints = typing.get_type_hints(WWWServiceHandler.start_test_server)
        self.assertIn("return", hints)
        self.assertEqual(hints["allow_unauthenticated"], bool)
        self.assertEqual(hints["port"], int)


if __name__ == "__main__":
    unittest.main()
