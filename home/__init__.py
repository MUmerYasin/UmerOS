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

# UmerOS /home — User home-directory management
# ==============================================
# GPL-3.0 — see LICENSE and README for details.
#
# /home: each user has a subdirectory under /home; ~/.local/
# is the user-local install prefix; ~/.ssh is the per-user SSH
# directory.  This package covers the full spec plus operations
# like backup / restore, quota tracking, and dotfile templating.
# [REFERENCE-ONLY] Not reachable from main.py — see docs/reference_corpus.md

"""
UmerOS /home — User home-directory management.  [TODAY]

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import logging
from typing import List

__version__ = "1.0.0"
__all__: list[str] = []

log = logging.getLogger("UmerOS.Home")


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
    ("home_manager", ("HomeManager",)),
    ("dotfiles", ("DotfilesManager",)),
    ("user_profile", ("UserProfileManager",)),
    ("home_mail", ("HomeMailManager",)),
    ("home_dirs", ("HomeDirsManager",)),
    ("home_local", ("HomeLocalManager",)),
    ("home_ssh", ("HomeSSHManager",)),
    ("home_quota", ("HomeQuotaManager",)),
    ("home_backup", ("HomeBackupManager",)),
):
    _try_import(_mod, _names)


def _selftest() -> bool:
    """Verify the public surface is importable."""
    import importlib
    import sys

    pkg = importlib.import_module(__name__)
    missing = [n for n in __all__ if not hasattr(pkg, n)]
    if missing:
        print(f"home selftest FAIL: missing {missing}", file=sys.stderr)
        return False
    return True


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
