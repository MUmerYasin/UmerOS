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

"""H286 - documented, hardened query-only PID liveness probe in ``tmp/lockfile.py``.

The row flagged the lazy Win32 ``ctypes`` shim on the dangerous-call watchlist
and asked to prefer ``psutil`` or keep the narrow shim while documenting that it
only queries.  ``psutil`` is not installed, so we keep the narrow lazy shim and
harden it: explicit ``argtypes``/``restype`` (avoid 64-bit HANDLE truncation),
``CloseHandle`` in ``finally``, ``ERROR_ACCESS_DENIED`` treated as alive, and
POSIX EPERM treated as alive.  No DLL/code loading from caller input.
"""
from __future__ import annotations

import ast
import errno
import os
import pathlib
import types
import unittest
from unittest import mock

from tmp import lockfile
from tmp.lockfile import is_pid_alive

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "tmp" / "lockfile.py"


def _fake_ctypes(handle: int, last_error: int = 0, *, broken: bool = False):
    """Stand-in for the Windows ``ctypes`` module (only query APIs)."""
    calls: list[tuple] = []
    last_error_box = [last_error]

    class _Func:
        def __init__(self, name: str):
            self.name = name
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            calls.append((self.name, args))
            if self.name == "OpenProcess":
                return handle
            return 1

    open_process = _Func("OpenProcess")
    close_handle = _Func("CloseHandle")

    if broken:
        windll = types.SimpleNamespace()  # no kernel32 attribute
    else:
        windll = types.SimpleNamespace(
            kernel32=types.SimpleNamespace(OpenProcess=open_process, CloseHandle=close_handle)
        )
    fake = types.SimpleNamespace(
        windll=windll,
        c_uint32="c_uint32",
        c_int="c_int",
        c_void_p="c_void_p",
        # Simulate OpenProcess setting the last error on failure; the initial
        # ``last_error`` stands for the GetLastError value after the call.
        set_last_error=lambda code: None,
        get_last_error=lambda: last_error_box[0],
    )
    return fake, calls, (open_process, close_handle)


class TestPidLiveness(unittest.TestCase):

    def test_documents_query_only_shim_and_no_code_loading(self):
        text = TARGET.read_text(encoding="utf-8")
        self.assertIn("query", text.lower())
        self.assertIn("never executes code", text)
        self.assertIn("PROCESS_QUERY_LIMITED_INFORMATION", text)
        self.assertIn("psutil", text)

    def test_ast_shows_narrow_lazy_shim_without_dangerous_calls(self):
        tree = ast.parse(TARGET.read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "is_pid_alive")
        calls = []
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                calls.append(ast.unparse(node.func))
            elif isinstance(node, ast.Attribute):
                calls.append(node.attr)
        joined = "\n".join(calls)
        self.assertIn("OpenProcess", joined)
        self.assertIn("CloseHandle", joined)
        self.assertNotIn("LoadLibrary", joined)
        self.assertNotIn("GetProcAddress", joined)
        self.assertNotIn("system", joined)
        # ctypes is imported lazily *inside* the function, never at module level.
        module_imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        self.assertFalse(any("ctypes" in ast.unparse(n) or "psutil" in ast.unparse(n) for n in module_imports))
        inner_imports = [n for n in ast.walk(fn) if isinstance(n, ast.Import)]
        self.assertEqual(len(inner_imports), 1)
        self.assertEqual(inner_imports[0].names[0].name, "ctypes")

    def test_nonpositive_pid_is_dead(self):
        for pid in (0, -1, -999):
            self.assertFalse(is_pid_alive(pid), pid)

    def test_posix_live_and_dead_and_eperm(self):
        self.assertTrue(is_pid_alive(os.getpid()))
        fake_os = types.SimpleNamespace(name="posix", kill=mock.Mock())
        with mock.patch.object(lockfile, "os", fake_os):
            fake_os.kill.side_effect = None
            self.assertTrue(is_pid_alive(4242))
            fake_os.kill.assert_called_with(4242, 0)
            fake_os.kill.side_effect = ProcessLookupError(errno.ESRCH, "No such process")
            self.assertFalse(is_pid_alive(4242))
            fake_os.kill.side_effect = PermissionError(errno.EPERM, "Operation not permitted")
            self.assertTrue(is_pid_alive(4242))

    def test_win32_query_handle_closed_and_types_set(self):
        fake_ctypes, calls, (open_fn, close_fn) = _fake_ctypes(handle=0x1_0000_0000_1234)
        fake_os = types.SimpleNamespace(name="nt")
        with mock.patch.object(lockfile, "os", fake_os), mock.patch.dict(
            "sys.modules", {"ctypes": fake_ctypes}
        ):
            self.assertTrue(is_pid_alive(4242))
        self.assertEqual(open_fn.argtypes, ["c_uint32", "c_int", "c_uint32"])
        self.assertEqual(open_fn.restype, "c_void_p")
        self.assertEqual(close_fn.argtypes, ["c_void_p"])
        self.assertEqual(("OpenProcess", (0x1000, 0, 4242)), calls[0])
        self.assertEqual(("CloseHandle", (0x1_0000_0000_1234,)), calls[1])

    def test_win32_access_denied_means_alive_and_other_errors_dead(self):
        for err, expected in ((5, True), (87, False)):
            fake_ctypes, calls, _ = _fake_ctypes(handle=0, last_error=err)
            fake_os = types.SimpleNamespace(name="nt")
            with mock.patch.object(lockfile, "os", fake_os), mock.patch.dict(
                "sys.modules", {"ctypes": fake_ctypes}
            ), self.subTest(err=err):
                self.assertEqual(is_pid_alive(4242), expected)
            self.assertEqual(len(calls), 1)  # no handle to close

    def test_win32_missing_windll_fails_closed(self):
        fake_ctypes, _, _ = _fake_ctypes(handle=0, broken=True)
        fake_os = types.SimpleNamespace(name="nt")
        with mock.patch.object(lockfile, "os", fake_os), mock.patch.dict(
            "sys.modules", {"ctypes": fake_ctypes}
        ):
            self.assertFalse(is_pid_alive(4242))


if __name__ == "__main__":
    unittest.main()
