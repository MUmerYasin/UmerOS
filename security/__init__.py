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

# UmerOS /security — Zero-trust, crypto, and AV subsystems
# ==========================================================
# GPL-3.0 — see LICENSE and README for details.
#
# The ``security`` package is the **root of the zero-trust boundary**:
#
#   * ``sandbox``       - SecuritySandbox, process-isolation primitives.
#   * ``crypto_engine`` - CryptoEngine (signed payloads, Kyber, Dilithium).
#   * ``antivirus``     - AntivirusEngine (signature + heuristic).
#
# Subpackage:
#   * ``security.antivirus``  - signature DB, scanner, real-time monitor,
#                              quarantine, heuristics.
#
# [REFERENCE-ONLY] Not reachable from main.py — see docs/reference_corpus.md

"""
UmerOS /security — Zero-trust, crypto, and AV subsystems.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import logging

__version__ = "1.0.0"
__all__: list[str] = []

log = logging.getLogger("UmerOS.Security")


def _try_import(module_name: str, names: tuple[str, ...]) -> None:
    """Import optional helpers and add the names to ``__all__``."""
    global __all__
    try:
        mod = __import__(f"{__name__}.{module_name}", fromlist=names)
    except ImportError:
        return
    for n in names:
        if hasattr(mod, n):
            globals()[n] = getattr(mod, n)
            __all__ = list(__all__) + [n]


for _mod, _names in (
    ("sandbox", ("SecuritySandbox",)),
    ("crypto_engine", ("CryptoEngine",)),
    ("antivirus", ("AntivirusEngine",)),
    ("capability", ("Capability",)),
    ("tls_utils", ("TLSContext",)),
    ("hmac_utils", ("hmac_sign", "hmac_verify")),
    ("audit", ("SecurityAudit",)),
):
    _try_import(_mod, _names)


_CORE_EXPORTS = ("SecuritySandbox", "CryptoEngine", "AntivirusEngine")
_SELFTEST_MODULES = (
    "security.security",
    "security.sandbox",
    "security.antivirus.engine",
)


def _selftest() -> bool:
    """Exercise the public surface and the core security primitives.

    Imports the package, checks the expected core exports, then runs the
    module-level selftests for ``SecureBoot``/``IPCAuthenticator``
    (``security.security``), ``SecuritySandbox`` (``security.sandbox``) and
    ``AntivirusEngine`` (``security.antivirus.engine``).  A missing export or
    a failing sub-selftest makes the whole selftest fail.
    """
    import importlib
    import sys

    pkg = importlib.import_module(__name__)
    failures: list[str] = []
    for name in _CORE_EXPORTS:
        if not hasattr(pkg, name):
            failures.append(f"missing export {name}")
    for module_name in _SELFTEST_MODULES:
        try:
            module = importlib.import_module(module_name)
            ok = bool(module._selftest())
        except Exception as exc:  # pragma: no cover - defensive
            ok = False
            print(f"{module_name} selftest raised: {exc}", file=sys.stderr)
        if not ok:
            failures.append(f"{module_name} selftest failed")
    if failures:
        print(f"security selftest FAIL: {failures}", file=sys.stderr)
        return False
    return True


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
