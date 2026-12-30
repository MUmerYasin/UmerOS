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
UmerOS /tmp — Master Temporary Filesystem Coordinator
=====================================================

Central manager for transient files, sockets, process locks, and in-memory
buffers across the /tmp hierarchy in UmerOS.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from .fhs import (
    FHSValidator,
    default_tmp_root,
)
from .hierarchy import TmpHierarchy
from .lockfile import ProcessLock
from .permissions import TmpPermissionManager
from .reaper import ReapReport, TmpReaper
from .secure_io import SecureIO
from .tmpfs import TmpFS

log = logging.getLogger("UmerOS.Tmp.Manager")


class TmpManager:
    """
    Master coordinator for /tmp in UmerOS.
    """

    def __init__(self, tmp_root: Path | str | None = None) -> None:
        root = default_tmp_root() if tmp_root is None else Path(tmp_root)
        self.root = root.expanduser().resolve()
        self.hierarchy = TmpHierarchy(self.root)
        self.reaper = TmpReaper(self.root)
        self.tmpfs = TmpFS()

    def _ensure_initialized(self) -> None:
        """Bootstraps root and socket folders if not yet present."""
        self.hierarchy.bootstrap()

    # -------------------------------------------------------------------------
    # Secure Creation API
    # -------------------------------------------------------------------------
    def create_temp_file(
        self,
        prefix: str = "tmp.",
        suffix: str = "",
        mode: int = 0o600,
        content: Optional[bytes | str] = None,
    ) -> Path:
        """Creates an atomic temporary file with 0600 mode."""
        return SecureIO.create_temp_file(
            prefix=prefix,
            suffix=suffix,
            dir_path=self.root,
            mode=mode,
            content=content,
        )

    def create_temp_dir(
        self,
        prefix: str = "tmp.",
        suffix: str = "",
        mode: int = 0o700,
    ) -> Path:
        """Creates an atomic temporary directory with 0700 mode."""
        return SecureIO.create_temp_dir(
            prefix=prefix,
            suffix=suffix,
            dir_path=self.root,
            mode=mode,
        )

    def mktemp(
        self,
        template: str = "tmp.XXXXXXXXXX",
        directory: bool = False,
        dry_run: bool = False,
    ) -> Path:
        """Emulates POSIX mktemp utility."""
        return SecureIO.mktemp(
            template=template,
            directory=directory,
            tmp_dir=self.root,
            dry_run=dry_run,
        )

    # -------------------------------------------------------------------------
    # Lockfile API
    # -------------------------------------------------------------------------
    def lock(self, name: str, timeout: float = 0.0) -> ProcessLock:
        """Creates and acquires a named process lock."""
        lock = ProcessLock(name=name, tmp_root=self.root)
        lock.acquire(timeout=timeout)
        return lock

    def list_locks(self) -> List[Dict[str, Any]]:
        """Lists all active lock files in /tmp."""
        return ProcessLock.list_all_locks(self.root)

    # -------------------------------------------------------------------------
    # Reaper & Cleanup API
    # -------------------------------------------------------------------------
    def clean(self, max_age_seconds: Optional[float] = None, dry_run: bool = False) -> ReapReport:
        """Cleans temporary files older than age threshold."""
        return self.reaper.clean_by_age(max_age_seconds=max_age_seconds, dry_run=dry_run)

    def wipe_on_boot(self, dry_run: bool = False) -> ReapReport:
        """Cleans all transient files on system boot while preserving protected sockets."""
        return self.reaper.clean_on_boot(dry_run=dry_run)

    def enforce_quota(self, max_bytes: int, dry_run: bool = False) -> ReapReport:
        """Enforces high-water mark disk quota on /tmp."""
        return self.reaper.clean_by_quota(max_total_bytes=max_bytes, dry_run=dry_run)

    # -------------------------------------------------------------------------
    # Auditing & Inspection
    # -------------------------------------------------------------------------
    def audit_all(self) -> Dict[str, Any]:
        """Runs full FHS compliance and permission security audit."""
        fhs_res = FHSValidator.validate_tmp_root(self.root)
        sec_res = TmpPermissionManager.audit_security(self.root)
        stats = self.hierarchy.get_stats()

        return {
            "root": str(self.root),
            "fhs_compliant": fhs_res.is_compliant,
            "fhs_violations": fhs_res.violations,
            "fhs_warnings": fhs_res.warnings,
            "security_secure": sec_res.is_secure,
            "sticky_bit_set": sec_res.sticky_bit_set,
            "security_issues": sec_res.issues,
            "recommendations": fhs_res.recommendations + sec_res.recommendations,
            "stats": stats,
        }

    def get_summary(self) -> Dict[str, Any]:
        """Returns statistics and storage metrics for /tmp."""
        stats = self.hierarchy.get_stats()
        locks = self.list_locks()
        return {
            "root": str(self.root),
            "total_size_bytes": stats["total_size_bytes"],
            "total_files": stats["total_files"],
            "total_dirs": stats["total_dirs"],
            "file_types": stats["file_types"],
            "active_locks": len(locks),
            "tmpfs_used_bytes": self.tmpfs.used_bytes,
            "tmpfs_free_bytes": self.tmpfs.free_bytes,
        }


# ── Global API Helpers ───────────────────────────────────────────────────
# H287: the module-level singleton is created lazily and is *side-effect-free*
# by default.  Constructing ``TmpManager`` no longer creates/chmod's ``/tmp``
# (H279), and provisioning the socket skeletons now requires an explicit opt-in
# via ``bootstrap=True`` or ``mgr.hierarchy.bootstrap()``.  ``tmp_root`` applies
# only on first creation; call ``reset_default_tmp_manager()`` to reconfigure.

_global_tmp_manager: Optional[TmpManager] = None
_global_tmp_manager_lock = threading.Lock()


def get_default_tmp_manager(
    tmp_root: Path | str | None = None,
    *,
    bootstrap: bool = False,
) -> TmpManager:
    """Return the process-wide ``TmpManager``, creating it on first use.

    Creation does not touch the filesystem; pass ``bootstrap=True`` (or call
    ``mgr.hierarchy.bootstrap()``) to explicitly provision the /tmp socket
    skeletons and sticky-bit permissions.
    """
    global _global_tmp_manager
    if _global_tmp_manager is None:
        with _global_tmp_manager_lock:
            if _global_tmp_manager is None:
                _global_tmp_manager = TmpManager(tmp_root=tmp_root)
                if bootstrap:
                    _global_tmp_manager.hierarchy.bootstrap()
    return _global_tmp_manager


def reset_default_tmp_manager() -> None:
    """Discard the cached global ``TmpManager`` (for reconfiguration/tests)."""
    global _global_tmp_manager
    with _global_tmp_manager_lock:
        _global_tmp_manager = None


def mktemp(template: str = "tmp.XXXXXXXXXX", directory: bool = False) -> Path:
    """Create a single temporary name under the default root (no bootstrap)."""
    return get_default_tmp_manager().mktemp(template=template, directory=directory)


def get_temp_file(prefix: str = "tmp.", suffix: str = "") -> Path:
    """Create a single temporary file under the default root (no bootstrap)."""
    return get_default_tmp_manager().create_temp_file(prefix=prefix, suffix=suffix)


def get_temp_dir(prefix: str = "tmp.", suffix: str = "") -> Path:
    """Create a single temporary directory under the default root (no bootstrap)."""
    return get_default_tmp_manager().create_temp_dir(prefix=prefix, suffix=suffix)


def clean_temp(max_age_seconds: Optional[float] = None) -> ReapReport:
    """Run the age-based reaper against the default root (no bootstrap)."""
    return get_default_tmp_manager().clean(max_age_seconds=max_age_seconds)
