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

"""H256 - dead commented-out implementations removed, unused imports dropped,
and the folder now has real ``_selftest()`` entry points for ``SecureBoot``,
``IPCAuthenticator`` and ``AntivirusEngine``.
"""
from __future__ import annotations

import ast
import contextlib
import io
import pathlib
import re
import unittest
from unittest import mock

import security
import security.antivirus
import security.antivirus.engine as engine_mod
import security.sandbox as sandbox_mod
import security.security as security_mod
from security.antivirus.engine import AntivirusEngine
from security.antivirus.scanner import FileScanner, ScanReport, ScanResult
from security.security import IPCAuthenticator, SecureBoot

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
SECURITY_DIR = PROJECT_ROOT / "security"
COMMENTED_CODE_RE = re.compile(r"^(class |def |async def |import |from \S+ import )")


def _modules() -> list[pathlib.Path]:
    return sorted(SECURITY_DIR.rglob("*.py"))


def _commented_out_code(path: pathlib.Path) -> list[tuple[int, str]]:
    """Return commented-out code lines (``# class ...``, ``# def ...``, ...)."""
    hits = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        body = stripped.lstrip("#").strip()
        if COMMENTED_CODE_RE.match(body):
            hits.append((lineno, stripped))
    return hits


def _unused_imports(path: pathlib.Path) -> list[tuple[str, int]]:
    """Return ``(name, lineno)`` for imports never referenced in the module.

    Names listed in ``__all__`` are intentional re-exports and are not
    reported (``security/star_shield/__init__.py``).
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported[alias.asname or alias.name.split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for alias in node.names:
                imported[alias.asname or alias.name] = node.lineno
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    exported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                exported.add(elt.value)
    return sorted(
        (name, lineno)
        for name, lineno in imported.items()
        if name not in used and name not in exported
    )


def _defined_top_level(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }


class TestDeadCodeRemoved(unittest.TestCase):

    def test_no_commented_out_code_in_security_or_sandbox(self):
        for rel in ("security.py", "sandbox.py"):
            path = SECURITY_DIR / rel
            hits = _commented_out_code(path)
            self.assertEqual(
                hits,
                [],
                f"{rel} still contains commented-out code: {hits[:5]}",
            )

    def test_dead_code_bulk_is_gone(self):
        # H256: security.py had ~665 lines of commented-out implementations and
        # sandbox.py ~190; both files are now mostly live code.
        sec_lines = (SECURITY_DIR / "security.py").read_text(encoding="utf-8").splitlines()
        sb_lines = (SECURITY_DIR / "sandbox.py").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(sec_lines), 700)
        self.assertLessEqual(len(sb_lines), 300)
        self.assertGreaterEqual(len(sec_lines), 400)
        self.assertGreaterEqual(len(sb_lines), 200)

    def test_no_long_comment_blocks_outside_the_licence_header(self):
        for rel in ("security.py", "sandbox.py"):
            lines = (SECURITY_DIR / rel).read_text(encoding="utf-8").splitlines()
            run = 0
            for lineno, line in enumerate(lines, 1):
                if lineno <= 12:  # canonical GPL-3.0 header
                    continue
                if line.strip().startswith("#"):
                    run += 1
                    self.assertLess(
                        run, 6, f"{rel}:{lineno} has a {run}-line comment block"
                    )
                else:
                    run = 0

    def test_live_api_still_present(self):
        sec = _defined_top_level(SECURITY_DIR / "security.py")
        self.assertTrue(
            {
                "SecureBoot",
                "IPCAuthenticator",
                "AIBehavioralMonitor",
                "compute_sha3_256",
                "compute_sha3_512",
            }.issubset(sec),
            sec,
        )
        sb = _defined_top_level(SECURITY_DIR / "sandbox.py")
        self.assertTrue({"ProcessRecord", "SecuritySandbox"}.issubset(sb), sb)

    def test_sandbox_has_only_one_logger_assignment(self):
        text = (SECURITY_DIR / "sandbox.py").read_text(encoding="utf-8")
        self.assertEqual(
            text.count('log = logging.getLogger("UmerOS.Security.Sandbox")'),
            1,
        )


class TestUnusedImportsRemoved(unittest.TestCase):

    def test_no_module_has_unused_imports(self):
        for path in _modules():
            self.assertEqual(
                _unused_imports(path),
                [],
                f"{path.relative_to(PROJECT_ROOT)} has unused imports",
            )

    def test_named_dead_imports_are_absent(self):
        cases = {
            "security/antivirus/quarantine.py": ("shutil", "base64", "stat"),
            "security/tls_utils.py": ("logging",),
            "security/antivirus/scanner.py": ("field", "Dict", "Signature"),
            "security/antivirus/api_server.py": ("asyncio", "json"),
            "security/antivirus/engine.py": ("asyncio", "os"),
            "security/star_shield/scoped_token.py": ("json",),
            "security/__init__.py": ("List",),
            "security/antivirus/__init__.py": ("List",),
        }
        for rel, names in cases.items():
            text = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(text)
            imported: set[str] = set()
            for node in tree.body:  # module-level imports only
                if isinstance(node, ast.Import):
                    imported.update(
                        alias.asname or alias.name.split(".")[0] for alias in node.names
                    )
                elif isinstance(node, ast.ImportFrom):
                    imported.update(
                        alias.asname or alias.name for alias in node.names
                    )
            for name in names:
                self.assertNotIn(name, imported, f"{rel} still imports {name}")


class TestSelftestSurface(unittest.TestCase):

    def test_selftest_functions_exist(self):
        expected = {
            "security/security.py",
            "security/sandbox.py",
            "security/antivirus/engine.py",
            "security/__init__.py",
            "security/antivirus/__init__.py",
        }
        for rel in expected:
            self.assertIn(
                "_selftest",
                _defined_top_level(PROJECT_ROOT / rel),
                f"{rel} has no _selftest()",
            )

    def test_module_selftests_pass(self):
        self.assertTrue(security_mod._selftest())
        self.assertTrue(sandbox_mod._selftest())
        self.assertTrue(engine_mod._selftest())

    def test_package_selftests_pass(self):
        self.assertTrue(security._selftest())
        self.assertTrue(security.antivirus._selftest())

    def test_security_selftest_exercises_secureboot(self):
        with mock.patch.object(SecureBoot, "verify_bytes", return_value=True):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(security_mod._selftest())

    def test_security_selftest_exercises_ipc_authenticator(self):
        with mock.patch.object(IPCAuthenticator, "verify_message", return_value=True):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(security_mod._selftest())

    def test_engine_selftest_exercises_antivirus_engine(self):
        clean = ScanReport(file_path="x", result=ScanResult.CLEAN)
        with mock.patch.object(FileScanner, "scan_file", return_value=clean):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(engine_mod._selftest())

    def test_package_selftest_fails_when_a_sub_selftest_fails(self):
        with mock.patch.object(security_mod, "_selftest", return_value=False):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(security._selftest())
        with mock.patch.object(engine_mod, "_selftest", return_value=False):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(security.antivirus._selftest())

    def test_engine_selftest_detects_eicar_and_clears_a_clean_file(self):
        self.assertTrue(engine_mod._selftest())


if __name__ == "__main__":
    unittest.main()
