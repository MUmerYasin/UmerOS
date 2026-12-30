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

"""Runtime ``/usr`` root resolution for UmerOS userspace managers (H300).

FHS ``/usr`` paths used to be baked into class and module constants as literal
``/usr/...`` strings, so the userspace managers could neither be redirected to
a staging root nor run portably off Linux.  This module resolves the ``/usr``
root at runtime from the ``UMEROS_USR_ROOT`` environment variable (falling back
to ``~/.umeros/usr`` on Windows and ``/usr`` on POSIX), without ever creating
directories on disk.  Construction of ``usr/`` managers honours an optional
``usr_root`` argument or the environment override, while preserving the default
FHS paths for backwards compatibility.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

USR_ROOT_ENV_VAR = "UMEROS_USR_ROOT"


def default_usr_root() -> Path:
    """Resolve the ``/usr`` root at runtime.

    Precedence: the ``UMEROS_USR_ROOT`` environment variable, then a per-user
    directory on Windows (``~/.umeros/usr``), then ``/usr`` on POSIX.  This
    function is pure: it never creates anything on disk.
    """
    override = os.environ.get(USR_ROOT_ENV_VAR)
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        return Path.home() / ".umeros" / "usr"
    return Path("/usr")


# Import-time snapshot kept for backwards compatibility; callers resolve
# ``default_usr_root()`` at call time so environment changes are honoured.
DEFAULT_USR_ROOT = default_usr_root()


def resolve_usr_root(root: str | Path | None = None) -> Path:
    """Return an explicit ``root`` or :func:`default_usr_root`, expanded."""
    return default_usr_root() if root is None else Path(root).expanduser()


def has_usr_root_override(root: str | Path | None = None) -> bool:
    """Whether an explicit arg or ``UMEROS_USR_ROOT`` requests a custom root."""
    return root is not None or bool(os.environ.get(USR_ROOT_ENV_VAR))


def usr_path(*parts: str, root: str | Path | None = None) -> Path:
    """Build a path beneath the runtime ``/usr`` root (never creates it)."""
    return resolve_usr_root(root).joinpath(*parts)


def usr_str(*parts: str, root: str | Path | None = None) -> str:
    """String form of :func:`usr_path`."""
    return str(usr_path(*parts, root=root))


def apply_usr_root(
    obj: object,
    rel_paths: Mapping[str, str],
    root: str | Path | None = None,
) -> Path:
    """Rebase FHS path attributes on ``obj`` onto a runtime ``/usr`` root.

    Only rebases when an explicit ``root`` or ``UMEROS_USR_ROOT`` override is
    present, so class-attribute overrides used by existing tests continue to
    work when no runtime root is requested.  Never creates directories.
    """
    if not has_usr_root_override(root):
        return default_usr_root()
    resolved = resolve_usr_root(root)
    for attr, rel in rel_paths.items():
        setattr(obj, attr, resolved / rel)
    return resolved


__all__ = [
    "USR_ROOT_ENV_VAR",
    "DEFAULT_USR_ROOT",
    "default_usr_root",
    "resolve_usr_root",
    "has_usr_root_override",
    "usr_path",
    "usr_str",
    "apply_usr_root",
]
