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
Terminfo Manager — Terminal Capability Database (/usr/share/terminfo)

FHS 3.0 Section 4.11.3: Terminal capability database.

Manages:
- terminfo database directories (by first letter)
- Terminal capability entries
- Compiled terminfo files
- Terminal type lookup

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

from core.usr_root import apply_usr_root, usr_path


import os
import logging
import shutil
from enum import Enum, IntEnum
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Any, Set
from pathlib import Path

from core.capability_gate import gate, CAP_FS_ADMIN


log = logging.getLogger("UmerOS.Usr.TerminalCategory")


class TerminalCategory(Enum):
    """Terminal categories."""
    UNKNOWN = "unknown"
    VT100 = "vt100"
    VT220 = "vt220"
    VT320 = "vt320"
    VT420 = "vt420"
    VT520 = "vt520"
    XTERM = "xterm"
    XTERM_COLOR = "xterm-color"
    XTERM_256COLOR = "xterm-256color"
    LINUX = "linux"
    ANSI = "ansi"
    DUMB = "dumb"
    rxvt = "rxvt"
    SCREEN = "screen"
    TMUX = "tmux"
    PUTTY = "putty"
    CONSOLE = "console"
    CUSTOM = "custom"


class TerminfoStatus(IntEnum):
    """Status of terminfo entries."""
    MISSING = 0
    PRESENT = 1
    COMPILED = 2
    CORRUPTED = 3


@dataclass
class TerminfoEntry:
    """Represents a terminfo entry."""
    name: str
    path: Path
    category: TerminalCategory = TerminalCategory.UNKNOWN
    status: TerminfoStatus = TerminfoStatus.MISSING
    file_size: int = 0
    is_compiled: bool = False
    is_directory: bool = False
    aliases: List[str] = field(default_factory=list)
    capabilities: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "category": self.category.value,
            "status": self.status.value,
            "file_size": self.file_size,
            "is_compiled": self.is_compiled,
            "is_directory": self.is_directory,
            "aliases": self.aliases,
            "capabilities": self.capabilities
        }


class TerminfoManager:
    """Manages /usr/share/terminfo database per FHS 3.0."""

    BASE_DIR = usr_path("share/terminfo")

    # Common terminal names
    COMMON_TERMINALS = {
        "xterm": TerminalCategory.XTERM,
        "xterm-color": TerminalCategory.XTERM_COLOR,
        "xterm-256color": TerminalCategory.XTERM_256COLOR,
        "vt100": TerminalCategory.VT100,
        "vt220": TerminalCategory.VT220,
        "vt320": TerminalCategory.VT320,
        "vt420": TerminalCategory.VT420,
        "vt520": TerminalCategory.VT520,
        "linux": TerminalCategory.LINUX,
        "ansi": TerminalCategory.ANSI,
        "dumb": TerminalCategory.DUMB,
        "rxvt": TerminalCategory.rxvt,
        "screen": TerminalCategory.SCREEN,
        "tmux": TerminalCategory.TMUX,
        "putty": TerminalCategory.PUTTY,
        "console": TerminalCategory.CONSOLE,
    }

    # Runtime /usr root rebasing map (H300).
    _USR_REL_PATHS = {
            "BASE_DIR": "share/terminfo",
    }

    def __init__(self, usr_root: str | Path | None = None):
        apply_usr_root(self, self._USR_REL_PATHS, usr_root)
        self._entries: Dict[str, TerminfoEntry] = {}
        self._categories: Dict[str, Set[str]] = {}
        self._refresh()

    def bootstrap(self) -> None:
        """Explicitly provision this manager's /usr directory skeleton.
    
        Requires the ``fs.admin`` capability and is never called by
        ``__init__`` or ``_refresh`` (H297).
        """
        gate.require(CAP_FS_ADMIN)
        self.BASE_DIR.mkdir(parents=True, exist_ok=True)

    def _refresh(self):
        """Refresh terminfo database cache."""
        self._entries.clear()
        self._categories.clear()
        # Read-only refresh: never provision /usr dirs on construction (H297).

        for letter_dir in (sorted(self.BASE_DIR.iterdir()) if self.BASE_DIR.is_dir() else []):
            if letter_dir.is_dir() and len(letter_dir.name) == 1:
                self._scan_letter_directory(letter_dir)

    def _scan_letter_directory(self, letter_dir: Path):
        """Scan a letter directory for terminfo entries."""
        letter = letter_dir.name.lower()
        if letter not in self._categories:
            self._categories[letter] = set()

        for entry_path in sorted(letter_dir.iterdir()):
            if entry_path.is_file() or entry_path.is_symlink():
                entry = self._create_entry(entry_path)
                self._entries[entry.name] = entry
                self._categories[letter].add(entry.name)

    def _create_entry(self, path: Path) -> TerminfoEntry:
        """Create a TerminfoEntry for a path."""
        name = path.name
        category = self.COMMON_TERMINALS.get(name, TerminalCategory.CUSTOM)

        status = TerminfoStatus.MISSING
        is_compiled = False
        file_size = 0

        if path.is_symlink():
            status = TerminfoStatus.PRESENT
        elif path.exists():
            file_size = path.stat().st_size
            if file_size > 0:
                try:
                    with open(path, 'rb') as f:
                        magic = f.read(2)
                    if magic == b'\x1a\x01':
                        status = TerminfoStatus.COMPILED
                        is_compiled = True
                    else:
                        status = TerminfoStatus.PRESENT
                except Exception:
                    status = TerminfoStatus.CORRUPTED

        return TerminfoEntry(
            name=name,
            path=path,
            category=category,
            status=status,
            file_size=file_size,
            is_compiled=is_compiled,
            is_directory=path.is_dir()
        )

    def list_entries(self) -> List[TerminfoEntry]:
        """List all terminfo entries."""
        return list(self._entries.values())

    def get_entry(self, name: str) -> Optional[TerminfoEntry]:
        """Get a specific terminfo entry."""
        return self._entries.get(name)

    def has_entry(self, name: str) -> bool:
        """Check if a terminfo entry exists."""
        return name in self._entries

    def get_entries_by_category(self, category: TerminalCategory) -> List[TerminfoEntry]:
        """Get all entries in a category."""
        return [e for e in self._entries.values()
                if e.category == category]

    def get_entries_by_letter(self, letter: str) -> List[TerminfoEntry]:
        """Get all entries starting with a letter."""
        names = self._categories.get(letter.lower(), set())
        return [self._entries[n] for n in names if n in self._entries]

    def get_letters(self) -> List[str]:
        """Get all letter directories."""
        return sorted(self._categories.keys())

    def add_entry(self, name: str) -> bool:
        """Add a new terminfo entry."""
        # Privileged FS mutation -> requires fs.admin (H298/H296 family).
        gate.require(CAP_FS_ADMIN)
        try:
            first_letter = name[0].lower() if name else '_'
            letter_dir = self.BASE_DIR / first_letter
            letter_dir.mkdir(parents=True, exist_ok=True)
            entry_path = letter_dir / name
            entry_path.touch()
            self._refresh()
            return True
        except (OSError, shutil.Error, ValueError) as exc:
            log.error("Privileged %s failed: %s", "add_entry", exc)
            return False

    def remove_entry(self, name: str) -> bool:
        """Remove a terminfo entry."""
        # Privileged FS mutation -> requires fs.admin (H298/H296 family).
        gate.require(CAP_FS_ADMIN)
        try:
            entry = self.get_entry(name)
            if entry and entry.path.exists():
                entry.path.unlink()
            self._refresh()
            return True
        except (OSError, shutil.Error, ValueError) as exc:
            log.error("Privileged %s failed: %s", "remove_entry", exc)
            return False

    def get_status(self) -> Dict[str, Any]:
        """Get terminfo manager status."""
        present = sum(1 for e in self._entries.values()
                      if e.status == TerminfoStatus.PRESENT)
        compiled = sum(1 for e in self._entries.values()
                       if e.status == TerminfoStatus.COMPILED)
        corrupted = sum(1 for e in self._entries.values()
                        if e.status == TerminfoStatus.CORRUPTED)
        total_size = sum(e.file_size for e in self._entries.values())

        return {
            "base_dir": str(self.BASE_DIR),
            "exists": self.BASE_DIR.exists(),
            "total_entries": len(self._entries),
            "present": present,
            "compiled": compiled,
            "corrupted": corrupted,
            "total_size": total_size,
            "letters": self.get_letters(),
            "categories": {cat: len(entries)
                           for cat, entries in self._categories.items()}
        }


# Singleton instance
terminfo_manager = TerminfoManager()


__all__ = [
    "TerminalCategory",
    "TerminfoEntry",
    "TerminfoManager",
    "TerminfoStatus",
    "log",
    "terminfo_manager",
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
