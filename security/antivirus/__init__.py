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

# UmerOS /security/antivirus — Signature + Heuristic engine
# ==========================================================
# GPL-3.0 — see LICENSE and README for details.
"""
UmerOS /security/antivirus — Signature + Heuristic engine.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import logging

__version__ = "1.0.0"
__all__: list[str] = []

log = logging.getLogger("UmerOS.Security.Antivirus")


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
    ("engine", ("AntivirusEngine",)),
    ("signatures", ("SignatureDatabase",)),
    ("scanner", ("FileScanner",)),
    ("realtime", ("RealtimeMonitor",)),
    ("quarantine", ("QuarantineManager",)),
    ("heuristics", ("HeuristicAnalyzer",)),
):
    _try_import(_mod, _names)


_EXPECTED_EXPORTS = (
    "AntivirusEngine",
    "SignatureDatabase",
    "FileScanner",
    "RealtimeMonitor",
    "QuarantineManager",
    "HeuristicAnalyzer",
)


def _selftest() -> bool:
    """Verify the public surface and run the AntivirusEngine selftest."""
    import importlib
    import sys

    pkg = importlib.import_module(__name__)
    failures = [f"missing export {n}" for n in _EXPECTED_EXPORTS if not hasattr(pkg, n)]
    try:
        ok = bool(importlib.import_module(f"{__name__}.engine")._selftest())
    except Exception as exc:  # pragma: no cover - defensive
        ok = False
        print(f"{__name__}.engine selftest raised: {exc}", file=sys.stderr)
    if not ok:
        failures.append("engine selftest failed")
    if failures:
        print(f"security.antivirus selftest FAIL: {failures}", file=sys.stderr)
        return False
    return True


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
