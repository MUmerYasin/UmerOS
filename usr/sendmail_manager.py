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
Sendmail Manager — Sendmail Symlink Management (/usr/lib/sendmail)

FHS 3.0 Section 4.6: /usr/lib/sendmail symlink.

Manages:
- /usr/lib/sendmail symlink
- /usr/sbin/sendmail symlink
- Mail transfer agent symlinks
- Postfix/Exim/other MTA symlinks

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

from core.usr_root import apply_usr_root, usr_path, usr_str


import os
import logging
import shutil
from enum import Enum, IntEnum
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Any
from pathlib import Path

# Gate privileged /usr/lib/sendmail symlink mutation behind the
# zero-trust capability bridge. Creating/removing the FHS sendmail symlink is a
# privileged filesystem-admin operation that must require the `fs.admin`
# capability when a CapabilityManager is wired (fail-closed); when no manager is
# wired the gate stays permissive (warning) so existing flows keep working.
try:
    from core.capability_gate import gate, CAP_FS_ADMIN
except Exception:  # pragma: no cover - standalone fallback
    import sys
    _proj = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if _proj not in sys.path:
        sys.path.insert(0, _proj)
    from core.capability_gate import gate, CAP_FS_ADMIN


log = logging.getLogger("UmerOS.Usr.MTAType")


class MTAType(Enum):
    """Mail Transfer Agent types."""
    SENDMAIL = "sendmail"
    POSTFIX = "postfix"
    EXIM = "exim"
    QMAIL = "qmail"
    SSMTP = "ssmtp"
    MSMTP = "msmtp"
    CUSTOM = "custom"


class SendmailStatus(IntEnum):
    """Status of sendmail symlinks."""
    MISSING = 0
    PRESENT = 1
    VALID_SYMLINK = 2
    BROKEN_SYMLINK = 3
    NOT_SYMLINK = 4
    FILE_EXISTS = 5


@dataclass
class SendmailEntry:
    """Represents a sendmail symlink."""
    name: str
    path: Path
    mta_type: MTAType = MTAType.SENDMAIL
    status: SendmailStatus = SendmailStatus.MISSING
    target_path: Optional[str] = None
    is_symlink: bool = False
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "mta_type": self.mta_type.value,
            "status": self.status.value,
            "target_path": self.target_path,
            "is_symlink": self.is_symlink,
            "description": self.description
        }


class SendmailManager:
    """Manages /usr/lib/sendmail symlinks per FHS 3.0.

    FHS 3.0 Section 4.6 requires /usr/lib/sendmail to be a symlink
    pointing to the actual mail transfer agent binary.
    """

    # /usr/lib/sendmail (FHS 3.0 required)
    LIB_SENDMAIL = usr_path("lib/sendmail")

    # /usr/sbin/sendmail (common location)
    SBIN_SENDMAIL = usr_path("sbin/sendmail")

    # Common MTA paths
    MTA_PATHS = {
        MTAType.SENDMAIL: [usr_str("sbin/sendmail"), usr_str("lib/sendmail")],
        MTAType.POSTFIX: [usr_str("sbin/sendmail"), usr_str("lib/sendmail")],
        MTAType.EXIM: [usr_str("sbin/sendmail"), usr_str("lib/sendmail")],
        MTAType.QMAIL: [usr_str("sbin/sendmail"), "/var/qmail/bin/sendmail"],
        MTAType.SSMTP: [usr_str("sbin/ssmtp"), usr_str("lib/sendmail")],
        MTAType.MSMTP: [usr_str("bin/msmtp"), usr_str("lib/sendmail")],
    }

    # Runtime /usr root rebasing map (H300).
    _USR_REL_PATHS = {
            "LIB_SENDMAIL": "lib/sendmail",
            "SBIN_SENDMAIL": "sbin/sendmail",
    }

    def __init__(self, usr_root: str | Path | None = None):
        apply_usr_root(self, self._USR_REL_PATHS, usr_root)
        self._entries: Dict[str, SendmailEntry] = {}
        self._refresh()

    def _refresh(self):
        """Refresh sendmail symlink cache."""
        self._entries.clear()

        entries = [
            ("sendmail_lib", self.LIB_SENDMAIL),
            ("sendmail_sbin", self.SBIN_SENDMAIL),
        ]

        for name, path in entries:
            entry = self._create_entry(path, name)
            self._entries[name] = entry

    def _create_entry(self, path: Path, name: str) -> SendmailEntry:
        """Create a SendmailEntry for a path."""
        mta_type = self._detect_mta(path)
        status = SendmailStatus.MISSING
        target_path = None
        is_symlink = path.is_symlink()

        if is_symlink:
            try:
                target = os.readlink(path)
                target_path = str(Path(path).parent / target)
                if os.path.exists(target_path):
                    status = SendmailStatus.VALID_SYMLINK
                else:
                    status = SendmailStatus.BROKEN_SYMLINK
            except OSError:
                status = SendmailStatus.BROKEN_SYMLINK
        elif path.exists():
            status = SendmailStatus.FILE_EXISTS

        descriptions = {
            "sendmail_lib": "FHS 3.0 required /usr/lib/sendmail symlink",
            "sendmail_sbin": "Mail transfer agent in /usr/sbin",
        }

        return SendmailEntry(
            name=name,
            path=path,
            mta_type=mta_type,
            status=status,
            target_path=target_path,
            is_symlink=is_symlink,
            description=descriptions.get(name, "")
        )

    def _detect_mta(self, path: Path) -> MTAType:
        """Detect MTA type from symlink target."""
        if not path.is_symlink():
            return MTAType.SENDMAIL
        try:
            target = os.readlink(path)
            target_lower = str(target).lower()
            if "postfix" in target_lower:
                return MTAType.POSTFIX
            if "exim" in target_lower:
                return MTAType.EXIM
            if "qmail" in target_lower:
                return MTAType.QMAIL
            if "ssmtp" in target_lower:
                return MTAType.SSMTP
            if "msmtp" in target_lower:
                return MTAType.MSMTP
            return MTAType.SENDMAIL
        except OSError:
            return MTAType.SENDMAIL

    def list_entries(self) -> List[SendmailEntry]:
        """List all sendmail entries."""
        return list(self._entries.values())

    def get_entry(self, name: str) -> Optional[SendmailEntry]:
        """Get a specific sendmail entry."""
        return self._entries.get(name)

    def has_entry(self, name: str) -> bool:
        """Check if a sendmail entry exists."""
        return name in self._entries

    def get_lib_sendmail(self) -> Optional[SendmailEntry]:
        """Get /usr/lib/sendmail entry."""
        return self._entries.get("sendmail_lib")

    def has_lib_sendmail(self) -> bool:
        """Check if /usr/lib/sendmail exists."""
        return self.LIB_SENDMAIL.exists()

    def create_sendmail_symlink(self, target: str) -> bool:
        """Create /usr/lib/sendmail symlink."""
        #  privileged symlink creation -> requires fs.admin.
        gate.require(CAP_FS_ADMIN)
        try:
            if self.LIB_SENDMAIL.exists() or self.LIB_SENDMAIL.is_symlink():
                return False
            os.symlink(target, self.LIB_SENDMAIL)
            self._refresh()
            return True
        except (OSError, shutil.Error, ValueError) as exc:
            log.error("Privileged %s failed: %s", "create_sendmail_symlink", exc)
            return False

    def remove_sendmail_symlink(self) -> bool:
        """Remove /usr/lib/sendmail symlink."""
        #  privileged symlink removal -> requires fs.admin.
        gate.require(CAP_FS_ADMIN)
        try:
            if self.LIB_SENDMAIL.is_symlink():
                self.LIB_SENDMAIL.unlink()
            self._refresh()
            return True
        except (OSError, shutil.Error, ValueError) as exc:
            log.error("Privileged %s failed: %s", "remove_sendmail_symlink", exc)
            return False

    def get_status(self) -> Dict[str, Any]:
        """Get sendmail manager status."""
        valid = sum(1 for e in self._entries.values()
                    if e.status == SendmailStatus.VALID_SYMLINK)
        broken = sum(1 for e in self._entries.values()
                     if e.status == SendmailStatus.BROKEN_SYMLINK)

        return {
            "lib_sendmail": str(self.LIB_SENDMAIL),
            "sbin_sendmail": str(self.SBIN_SENDMAIL),
            "lib_sendmail_exists": self.LIB_SENDMAIL.exists(),
            "lib_sendmail_is_symlink": self.LIB_SENDMAIL.is_symlink(),
            "sbin_sendmail_exists": self.SBIN_SENDMAIL.exists(),
            "sbin_sendmail_is_symlink": self.SBIN_SENDMAIL.is_symlink(),
            "total_entries": len(self._entries),
            "valid_symlinks": valid,
            "broken_symlinks": broken,
            "entries": {name: e.to_dict() for name, e in self._entries.items()}
        }


# Singleton instance
sendmail_manager = SendmailManager()


__all__ = [
    "MTAType",
    "SendmailEntry",
    "SendmailManager",
    "SendmailStatus",
    "log",
    "sendmail_manager",
]


def _selftest() -> bool:
    """Verify every public name in ``__all__`` resolves on this module."""
    import sys as _sys
    me = _sys.modules.get(__name__)
    missing = [n for n in __all__ if me is None or not hasattr(me, n)]
    if missing:
        print(f"{__name__} selftest FAIL: missing {missing}", file=_sys.stderr)
        return False
    return True


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(0 if _selftest() else 1)
