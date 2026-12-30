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
UmerOS Home Directories Manager  [TODAY]
Manages standard XDG and FHS subdirectories in user homes.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

try:
    from ._scan import count_regular_files, directory_size, iter_regular_files
except ImportError:  # pragma: no cover - standalone / file-path loading
    import os as _os
    import sys as _sys
    _here = _os.path.dirname(_os.path.abspath(__file__))
    if _here not in _sys.path:
        _sys.path.insert(0, _here)
    from _scan import count_regular_files, directory_size, iter_regular_files

import logging
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, field
import shutil

log = logging.getLogger(__name__)

# [FIX H84] Fail-closed path-traversal containment (CWE-22): every caller-supplied
# name (username / message id / subdir / filename) is validated as a single safe
# path segment -- or a contained multi-segment join -- before any home path is built.
try:
    from core.path_guard import PathTraversalError, safe_child, safe_join
except Exception:  # pragma: no cover - standalone fallback
    import os as _os
    import sys as _sys
    _proj = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if _proj not in _sys.path:
        _sys.path.insert(0, _proj)
    from core.path_guard import PathTraversalError, safe_child, safe_join


@dataclass
class DirTemplate:
    """Defines a standard user directory."""
    name: str
    description: str
    icon: str = ""
    permissions: int = 0o755


class HomeDirsManager:
    """Manages standard subdirectories in user homes."""

    XDG_USER_DIRS = [
        DirTemplate("Desktop", "Desktop items", "user-desktop"),
        DirTemplate("Documents", "Documents", "user-documents"),
        DirTemplate("Downloads", "Downloaded files", "user-download"),
        DirTemplate("Music", "Music files", "user-music"),
        DirTemplate("Pictures", "Pictures and images", "user-pictures"),
        DirTemplate("Public", "Publicly shared files", "user-publicshare"),
        DirTemplate("Templates", "File templates", "user-templates"),
        DirTemplate("Videos", "Video files", "user-videos"),
    ]

    HIDDEN_DIRS = [
        DirTemplate(".cache", "Cache data"),
        DirTemplate(".config", "Configuration files"),
        DirTemplate(".local", "Local data and binaries"),
        DirTemplate(".ssh", "SSH keys and config"),
        DirTemplate(".gnupg", "GnuPG keys"),
    ]

    def __init__(self, home_path: str = "/home"):
        self.home_path = Path(home_path)

    def _user_home(self, username: str) -> Path:
        """Return the validated ``<home_path>/<username>`` path.

        [FIX H84] Fail-closed (CWE-22): ``username`` must be a single safe path
        segment -- a traversal attempt (``..``/separators/absolute) raises
        :class:`~core.path_guard.PathTraversalError` instead of touching disk.
        """
        return safe_child(self.home_path, username)

    def setup_user_dirs(self, username: str) -> List[str]:
        """Create all standard directories for a user."""
        user_home = self._user_home(username)
        created = []

        for d in self.XDG_USER_DIRS:
            path = user_home / d.name
            if not path.exists():
                path.mkdir(parents=True, exist_ok=True)
                path.chmod(d.permissions)
                created.append(d.name)

        for d in self.HIDDEN_DIRS:
            path = user_home / d.name
            if not path.exists():
                path.mkdir(parents=True, exist_ok=True)
                created.append(d.name)

        return created

    def list_user_dirs(self, username: str) -> List[Dict]:
        """List all directories in a user's home."""
        user_home = self._user_home(username)
        if not user_home.exists():
            return []
        dirs = []
        for item in sorted(user_home.iterdir()):
            if item.is_dir():
                dirs.append({
                    "name": item.name,
                    "path": str(item),
                    "hidden": item.name.startswith('.'),
                })
        return dirs

    def get_xdg_dir(self, username: str, dir_name: str) -> Optional[Path]:
        """Get a specific XDG directory path."""
        user_home = self._user_home(username)
        target = safe_child(user_home, dir_name)
        return target if target.exists() else None

    def create_xdg_defaults(self, username: str) -> Dict[str, str]:
        """Create .config/user-dirs.dirs with XDG paths."""
        user_home = self._user_home(username)
        config_dir = user_home / ".config"
        config_dir.mkdir(parents=True, exist_ok=True)

        xdg_content = (
            f"XDG_DESKTOP_DIR=\"{user_home}/Desktop\"\n"
            f"XDG_DOCUMENTS_DIR=\"{user_home}/Documents\"\n"
            f"XDG_DOWNLOAD_DIR=\"{user_home}/Downloads\"\n"
            f"XDG_MUSIC_DIR=\"{user_home}/Music\"\n"
            f"XDG_PICTURES_DIR=\"{user_home}/Pictures\"\n"
            f"XDG_PUBLICSHARE_DIR=\"{user_home}/Public\"\n"
            f"XDG_TEMPLATES_DIR=\"{user_home}/Templates\"\n"
            f"XDG_VIDEOS_DIR=\"{user_home}/Videos\"\n"
        )

        dirs_file = config_dir / "user-dirs.dirs"
        dirs_file.write_text(xdg_content, encoding='utf-8')

        return {
            "XDG_DESKTOP_DIR": f"{user_home}/Desktop",
            "XDG_DOCUMENTS_DIR": f"{user_home}/Documents",
            "XDG_DOWNLOAD_DIR": f"{user_home}/Downloads",
            "XDG_MUSIC_DIR": f"{user_home}/Music",
            "XDG_PICTURES_DIR": f"{user_home}/Pictures",
            "XDG_PUBLICSHARE_DIR": f"{user_home}/Public",
            "XDG_TEMPLATES_DIR": f"{user_home}/Templates",
            "XDG_VIDEOS_DIR": f"{user_home}/Videos",
        }

    def remove_user_dirs(self, username: str, xdg_only: bool = True) -> int:
        """Remove user directories. Returns count removed."""
        user_home = self._user_home(username)
        removed = 0

        if xdg_only:
            dirs_to_remove = self.XDG_USER_DIRS
        else:
            dirs_to_remove = self.XDG_USER_DIRS + self.HIDDEN_DIRS

        for d in dirs_to_remove:
            path = user_home / d.name
            if path.exists():
                shutil.rmtree(str(path))
                removed += 1

        return removed

    def get_disk_usage(self, username: str) -> Dict[str, int]:
        """Get disk usage per directory."""
        user_home = self._user_home(username)
        usage = {}
        for item in user_home.iterdir():
            if item.is_dir():
                total = directory_size(item)
                usage[item.name] = total
        return usage
