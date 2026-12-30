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

"""
UmerOS /tmp Compliance and Specification
======================================================

specifications for the ``/tmp`` directory.

FHS Specification Summary:
--------------------------
1. Purpose:
   /tmp contains temporary files required by running programs. Programs
   and users must NOT assume that files or directories in /tmp are preserved
   between program invocations or system reboots.

2. /tmp vs /var/tmp Distinction:
   - /tmp: Short-lived transient files, cleared during boot/shutdown or by periodic
           reapers (e.g. files older than 10-30 days, or on every reboot).
   - /var/tmp: Preserved across reboots, for larger or multi-session temporary files.

3. Standard Protected Subdirectories:
   - /tmp/.X11-unix/     (X11 display sockets)
   - /tmp/.ICE-unix/     (Inter-Client Exchange sockets)
   - /tmp/.font-unix/    (Font server sockets)
   - /tmp/.rpc-unix/     (RPC sockets)
   - /tmp/.Test-unix/    (Test runtime sockets)

4. Security Requirements:
   - Directory permissions MUST be 01777 (drwxrwxrwt) with the Sticky Bit set.
   - Symlink/Hardlink attack prevention in world-writable spaces.
   - Secure random filename generation (O_EXCL | O_CREAT with 0600/0700).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Set


TMP_ROOT_ENV_VAR = "UMEROS_TMP_ROOT"


def default_tmp_root() -> Path:
    """Resolve the /tmp root at runtime (env override, per-user Windows path, /tmp)."""
    override = os.environ.get(TMP_ROOT_ENV_VAR)
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        return Path.home() / ".umeros" / "tmp"
    return Path("/tmp")


# Import-time snapshot for backwards compatibility; callers resolve
# ``default_tmp_root()`` at call time so environment changes are honoured.
DEFAULT_TMP_ROOT = default_tmp_root()

# Standard UNIX socket & system subdirectories reserved in /tmp
PROTECTED_SOCKET_DIRS: Set[str] = {
    ".X11-unix",
    ".ICE-unix",
    ".font-unix",
    ".rpc-unix",
    ".Test-unix",
    ".systemd-private",
}

# Standard temporary file prefixes
RECOMMENDED_PREFIXES: Set[str] = {
    "tmp",
    "umeros-",
    "tmp.",
    "temp_",
    "sess_",
    "lock_",
}


@dataclass
class FHSValidationResult:
    """Findings from an FHS compliance validation on /tmp."""
    is_compliant: bool
    warnings: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    def summary(self) -> str:
        status = "COMPLIANT" if self.is_compliant else "NON-COMPLIANT"
        lines = [f"FHS /tmp Status: {status}"]
        for v in self.violations:
            lines.append(f"  - [ERROR] {v}")
        for w in self.warnings:
            lines.append(f"  - [WARN] {w}")
        for r in self.recommendations:
            lines.append(f"  - [INFO] {r}")
        return "\n".join(lines)


class FHSValidator:
    """Validates /tmp files and directories against standards."""

    @staticmethod
    def validate_tmp_root(tmp_root: Path | str | None = None) -> FHSValidationResult:
        """
        Validates the root /tmp directory attributes.
        """
        root = default_tmp_root() if tmp_root is None else Path(tmp_root)
        tmp_root = root.expanduser().resolve()
        result = FHSValidationResult(is_compliant=True)

        if not tmp_root.exists():
            result.is_compliant = False
            result.violations.append(f"Directory '{tmp_root}' does not exist.")
            return result

        if not tmp_root.is_dir():
            result.is_compliant = False
            result.violations.append(f"Path '{tmp_root}' is not a directory.")
            return result

        # Check permissions on POSIX
        if os.name != "nt":
            st = tmp_root.stat()
            mode = stat.S_IMODE(st.st_mode)
            has_sticky = bool(st.st_mode & stat.S_ISVTX)

            if not has_sticky:
                result.is_compliant = False
                result.violations.append("Sticky Bit (+t) is NOT set on /tmp (required mode: 1777).")

            if mode != 0o1777 and mode != 0o777:
                result.warnings.append(f"Permissions are {oct(mode)}, standard FHS requires 01777.")

        return result

    @staticmethod
    def is_protected_directory(name: str) -> bool:
        """Checks if a subdirectory is a protected system socket directory."""
        return name in PROTECTED_SOCKET_DIRS
