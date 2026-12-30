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

"""H298 - surface fail-open broad ``except Exception`` around privileged ops.

Eleven ``usr/`` manager modules wrapped privileged symlink/unlink/write/rmtree
mutations in ``except Exception: return False/None``, silently swallowing
security-relevant failures (e.g. a failed unlink or permission error).  This
pins the remedy across all 27 privileged mutator handlers:
* ``except`` is narrowed to ``(OSError, shutil.Error, ValueError)`` so
  programming errors (``RuntimeError``, ``TypeError``, ...) propagate.
* Expected OS failures are logged at ERROR level and return the typed result
  the caller must check (observability, no silent swallow).
* ``CAP_FS_ADMIN`` remains fail-closed on every privileged method (including
  the six drift sibling managers whose mutators previously had no gate).
"""
from __future__ import annotations

import ast
import importlib
import pathlib
import tempfile
import unittest
from unittest import mock

from core.capability_gate import gate

# module -> (class, [(method, expected_return_on_os_error), ...])
MODULES = {
    "sendmail_manager": ("SendmailManager", [
        ("create_sendmail_symlink", False), ("remove_sendmail_symlink", False),
    ]),
    "misc_data_manager": ("MiscDataManager", [
        ("create_misc_file", None), ("create_magic_symlink", False),
        ("delete_misc_file", False), ("add_entry", False),
    ]),
    "bsd_compat_manager": ("BSDCompatManager", [
        ("add_header", False), ("remove_entry", False),
    ]),
    "games_data_manager": ("GamesDataManager", [
        ("add_game_data", False), ("remove_game_data", False),
    ]),
    "xml_manager": ("XMLManager", [
        ("add_directory", False), ("add_file", False), ("remove_entry", False),
    ]),
    "dict_manager": ("DictManager", [
        ("add_word_list", False), ("remove_word_list", False), ("add_words", False),
    ]),
    "icc_profile_manager": ("ICCProfileManager", [
        ("add_profile", False), ("remove_profile", False),
    ]),
    "nls_manager": ("NLSManager", [
        ("add_locale", False), ("add_entry", False), ("remove_entry", False),
    ]),
    "ppd_manager": ("PPDManager", [
        ("add_ppd", False), ("remove_ppd", False),
    ]),
    "terminfo_manager": ("TerminfoManager", [
        ("add_entry", False), ("remove_entry", False),
    ]),
    "tmac_manager": ("TmacManager", [
        ("add_tmac", False), ("remove_tmac", False),
    ]),
}

EXPECTED_EXCEPT = "(OSError, shutil.Error, ValueError)"
ARGS = {
    "create_sendmail_symlink": ("/usr/sbin/sendmail",),
    "remove_sendmail_symlink": (),
    "create_misc_file": ("terminfo",),
    "create_magic_symlink": (),
    "delete_misc_file": ("terminfo",),
    "add_entry": ("sample",),
    "add_header": ("sample.h",),
    "remove_entry": ("sample",),
    "add_game_data": ("chess", "board.txt"),
    "remove_game_data": ("chess/board.txt",),
    "add_directory": ("sample",),
    "add_file": ("sample.xml",),
    "add_word_list": ("words",),
    "remove_word_list": ("words",),
    "add_words": ("words", ["alpha"]),
    "add_profile": ("sample.icc",),
    "remove_profile": ("sample.icc",),
    "add_locale": ("en_US",),
    "add_ppd": ("sample.ppd",),
    "remove_ppd": ("sample.ppd",),
    "add_tmac": ("sample.tmac",),
    "remove_tmac": ("sample.tmac",),
}
# Per-module attribute names pointing at the privileged directory root.
ARGS_BY_MODULE = {
    ("nls_manager", "add_entry"): ("en_US", "sample"),
}

DIR_ATTRS = {
    "sendmail_manager": ["LIB_SENDMAIL"],
    "misc_data_manager": ["BASE_DIR", "MAGIC_REAL", "MAGIC_SYMLINK"],
    "bsd_compat_manager": ["BASE_DIR"],
    "games_data_manager": ["BASE_DIR", "SCORES_DIR"],
    "xml_manager": ["BASE_DIR"],
    "dict_manager": ["BASE_DIR"],
    "icc_profile_manager": ["BASE_DIR", "ICC_DIR"],
    "nls_manager": ["BASE_DIR"],
    "ppd_manager": ["BASE_DIR"],
    "terminfo_manager": ["BASE_DIR"],
    "tmac_manager": ["BASE_DIR"],
}


class _AllowAll:
    def query(self, pid: int, cap: str) -> bool:
        return True


def _module_class(stem: str, cls_name: str) -> ast.ClassDef:
    tree = ast.parse((pathlib.Path("usr") / f"{stem}.py").read_text(encoding="utf-8"))
    return next(n for n in tree.body
                if isinstance(n, ast.ClassDef) and n.name == cls_name)


def _handlers(method: ast.FunctionDef) -> list[ast.ExceptHandler]:
    return [h for t in ast.walk(method) if isinstance(t, ast.Try)
            for h in t.handlers]


def _redirect_dirs(obj, stem: str, root: pathlib.Path) -> None:
    for attr in DIR_ATTRS[stem]:
        setattr(obj, attr, root / attr)


class TestUsrPrivilegedOpsH298(unittest.TestCase):
    def setUp(self) -> None:
        self._gate_state = gate.snapshot()

    def tearDown(self) -> None:
        gate.restore(self._gate_state)

    def test_every_privileged_mutator_narrows_and_logs(self) -> None:
        """AST: all 27 privileged mutator handlers are narrowed and log at ERROR."""
        total = 0
        for stem, (cls_name, methods) in MODULES.items():
            cls_node = _module_class(stem, cls_name)
            nodes = {n.name: n for n in cls_node.body if isinstance(n, ast.FunctionDef)}
            for name, ret in methods:
                with self.subTest(module=stem, method=name):
                    self.assertIn(name, nodes)
                    ret_stmt = "return False" if ret is False else "return None"
                    matches = [
                        h for h in _handlers(nodes[name])
                        if ast.unparse(h.type) == EXPECTED_EXCEPT
                        and ast.unparse(h).strip().splitlines()[-1].strip() == ret_stmt
                    ]
                    self.assertEqual(len(matches), 1, f"{stem}.{name}: narrowed handler missing")
                    self.assertTrue(
                        any(
                            isinstance(s, ast.Call)
                            and isinstance(s.func, ast.Attribute)
                            and s.func.attr == "error"
                            and "log" in ast.unparse(s.func.value)
                            for s in ast.walk(matches[0])
                        ),
                        f"{stem}.{name}: missing log.error",
                    )
                    total += 1
        self.assertEqual(total, 27)

    def test_no_broad_except_exception_on_privileged_mutators(self) -> None:
        """AST: no privileged mutator still uses bare ``except Exception``."""
        for stem, (cls_name, methods) in MODULES.items():
            cls_node = _module_class(stem, cls_name)
            nodes = {n.name: n for n in cls_node.body if isinstance(n, ast.FunctionDef)}
            for name, _ret in methods:
                with self.subTest(module=stem, method=name):
                    self.assertFalse(
                        any(ast.unparse(h.type) == "Exception" for h in _handlers(nodes[name])),
                        f"{stem}.{name}: still has broad except Exception",
                    )

    def test_os_failure_is_logged_and_returns_typed_result(self) -> None:
        """A permission/OSError from a privileged op is logged at ERROR, not silent."""
        gate.wire(_AllowAll())
        # One representative public method per module that calls builtins.open
        # (or os.symlink for sendmail) inside its privileged try block.
        # (module, method, patch target) - one open/symlink/touch call per method.
        samples = [
            ("sendmail_manager", "create_sendmail_symlink", "os.symlink"),
            ("misc_data_manager", "add_entry", "builtins.open"),
            ("bsd_compat_manager", "add_header", "builtins.open"),
            ("games_data_manager", "add_game_data", "builtins.open"),
            ("xml_manager", "add_file", "builtins.open"),
            ("dict_manager", "add_words", "builtins.open"),
            ("icc_profile_manager", "add_profile", "builtins.open"),
            ("nls_manager", "add_entry", "pathlib.Path.touch"),
            ("ppd_manager", "add_ppd", "builtins.open"),
            ("terminfo_manager", "add_entry", "pathlib.Path.touch"),
            ("tmac_manager", "add_tmac", "builtins.open"),
        ]
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for stem, method, target in samples:
                with self.subTest(module=stem, method=method):
                    mod = importlib.import_module(f"usr.{stem}")
                    obj = getattr(mod, MODULES[stem][0])()
                    _redirect_dirs(obj, stem, root)
                    args = ARGS_BY_MODULE.get((stem, method), ARGS[method])
                    with mock.patch(target, side_effect=PermissionError("denied")), \
                         self.assertLogs(mod.log, level="ERROR") as cm:
                        result = getattr(obj, method)(*args)
                    expected = dict(MODULES[stem][1])[method]
                    self.assertEqual(result, expected)
                    self.assertTrue(any("Privileged" in m for m in cm.output), cm.output)

    def test_unexpected_exception_propagates(self) -> None:
        """A programming error (RuntimeError) is no longer silently swallowed."""
        gate.wire(_AllowAll())
        mod = importlib.import_module("usr.sendmail_manager")
        obj = mod.SendmailManager()
        with mock.patch("os.symlink", side_effect=RuntimeError("bug")):
            with self.assertRaises(RuntimeError):
                obj.create_sendmail_symlink("/usr/sbin/sendmail")

    def test_capability_gate_still_fail_closed(self) -> None:
        """Strict gate denies privileged mutators before the try block."""
        gate.unwire()
        gate.set_strict(True)
        for stem, (cls_name, methods) in MODULES.items():
            mod = importlib.import_module(f"usr.{stem}")
            obj = getattr(mod, cls_name)()
            for method, _ret in methods:
                with self.subTest(module=stem, method=method):
                    with self.assertRaises(PermissionError):
                        getattr(obj, method)(*ARGS_BY_MODULE.get((stem, method), ARGS[method]))


if __name__ == "__main__":
    unittest.main()
