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

"""UmerOS /home bounded, symlink-safe directory scanning.  [TODAY]

The FHS userland managers need disk-usage and file-count scans over user home
trees.  ``Path.rglob('*')`` combined with ``is_file()`` follows symlinks and can
loop forever on symlink cycles or escape the scanned root, and has no work cap.
These helpers walk explicitly with ``os.scandir``, skip every symlink (file and
directory), break cycles via visited directory inodes, cap the number of
entries visited, and surface filesystem errors through ``logging`` (H88).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterator

log = logging.getLogger("UmerOS.Home.Scan")

DEFAULT_MAX_ENTRIES = 100_000

__all__ = [
    "DEFAULT_MAX_ENTRIES",
    "count_regular_files",
    "directory_size",
    "iter_regular_files",
]


def iter_regular_files(
    root: str | Path, *, max_entries: int = DEFAULT_MAX_ENTRIES
) -> Iterator[Path]:
    """Yield non-symlink regular files under ``root`` without following links.

    Uses an explicit LIFO stack (no recursion limit), skips symlinked files and
    symlinked directories entirely, tracks visited ``(st_dev, st_ino)`` pairs to
    break cycles/hardlinked directories, and stops after visiting ``max_entries``
    directory entries.  Filesystem errors are logged, never silently swallowed.

    Args:
        root: Directory to scan; a missing or symlinked root yields nothing.
        max_entries: Hard cap on directory entries inspected (must be >= 1).

    Yields:
        Paths to regular, non-symlink files contained in ``root``.

    Raises:
        ValueError: If ``max_entries`` is less than 1.
    """
    if max_entries < 1:
        raise ValueError("max_entries must be >= 1")
    base = Path(root)
    if base.is_symlink() or not base.is_dir():
        return
    visited_dirs: set[tuple[int, int]] = set()
    seen = 0
    stack = [base]
    while stack:
        current = stack.pop()
        try:
            st = current.stat()
        except OSError as exc:
            log.warning("[home] cannot stat %s: %s", current, exc)
            continue
        key = (st.st_dev, st.st_ino)
        if key in visited_dirs:
            continue
        visited_dirs.add(key)
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    seen += 1
                    if seen > max_entries:
                        log.warning(
                            "[home] scan of %s exceeded max_entries=%d",
                            base,
                            max_entries,
                        )
                        return
                    if entry.is_symlink():
                        continue
                    path = Path(entry.path)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(path)
                        elif entry.is_file(follow_symlinks=False):
                            yield path
                    except OSError as exc:
                        log.warning("[home] cannot inspect %s: %s", path, exc)
        except OSError as exc:
            log.warning("[home] cannot scan %s: %s", current, exc)


def directory_size(
    root: str | Path, *, max_entries: int = DEFAULT_MAX_ENTRIES
) -> int:
    """Return the total byte size of regular, non-symlink files under ``root``.

    Args:
        root: Directory to measure.
        max_entries: Hard cap on directory entries inspected.

    Returns:
        Sum of ``st_size`` for contained regular files; unreadable files are
        logged and skipped.
    """
    total = 0
    for path in iter_regular_files(root, max_entries=max_entries):
        try:
            total += path.stat().st_size
        except OSError as exc:
            log.warning("[home] cannot stat file %s: %s", path, exc)
    return total


def count_regular_files(
    root: str | Path, *, max_entries: int = DEFAULT_MAX_ENTRIES
) -> int:
    """Return the number of regular, non-symlink files under ``root``.

    Args:
        root: Directory to count.
        max_entries: Hard cap on directory entries inspected.

    Returns:
        Count of contained regular files.
    """
    return sum(1 for _ in iter_regular_files(root, max_entries=max_entries))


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
