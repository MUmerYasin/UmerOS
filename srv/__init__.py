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

# UmerOS /srv — Site-Specific Service Data Hierarchy
# ===================================================
#
# The ``/srv`` filesystem hierarchy, managing site-specific data
# served by the system (WWW, FTP, Git, Rsync, TFTP, Samba, NFS).
#
# Modules:
# --------
# fhs         - Standard protocol directories, FHSValidator
# hierarchy   - SrvHierarchy, directory provisioning, single-tree layouts
# service     - ServiceRecord, ServiceConfig, ServiceStatus, ServiceAccessMode
# permissions - SrvPermissionManager, SecurityProfile, POSIX permission audit
# protocols   - Handlers for WWW, FTP, Git, Rsync, TFTP, Samba/NFS
# backup      - SrvBackupManager, BackupManifest, snapshot and restore engine
# manager     - SrvManager (master coordinator, registry persistence, auto-discovery)
# cli         - srv_ctl command line utility
#
# [REFERENCE-ONLY] Not reachable from main.py — see docs/reference_corpus.md


"""
UmerOS /srv — Site-Specific Service Data Hierarchy.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

__version__ = "1.0.0"
__all__: list[str] = []

# Best-effort imports.  The previous sys.path self-injection was removed
# because it let ``srv`` shadow the top-level ``manager`` module (H76
# root cause).

try:
    from .fhs import (
        DEFAULT_SRV_ROOT,
        default_srv_root,
        PROHIBITED_IN_SRV,
        STANDARD_PROTOCOL_DIRS,
        FHSValidationResult,
        FHSValidator,
        OrganizationScheme,
        StandardProtocol,
    )
    __all__ += [
        "DEFAULT_SRV_ROOT",
        "default_srv_root",
        "PROHIBITED_IN_SRV",
        "STANDARD_PROTOCOL_DIRS",
        "FHSValidationResult",
        "FHSValidator",
        "OrganizationScheme",
        "StandardProtocol",
    ]
except ImportError:
    pass

try:
    from .hierarchy import (
        ServiceTreeLayout,
        SrvHierarchy,
    )
    __all__ += ["ServiceTreeLayout", "SrvHierarchy"]
except ImportError:
    pass

try:
    from .service import (
        ServiceAccessMode,
        ServiceConfig,
        ServiceRecord,
        ServiceStatus,
    )
    __all__ += [
        "ServiceAccessMode",
        "ServiceConfig",
        "ServiceRecord",
        "ServiceStatus",
    ]
except ImportError:
    pass

try:
    from .permissions import (
        PermissionAuditResult,
        SecurityProfile,
        SrvPermissionManager,
    )
    __all__ += [
        "PermissionAuditResult",
        "SecurityProfile",
        "SrvPermissionManager",
    ]
except ImportError:
    pass

try:
    from .protocols import (
        FTPServiceHandler,
        GitServiceHandler,
        RsyncServiceHandler,
        SambaNfsServiceHandler,
        TFTPServiceHandler,
        WWWServiceHandler,
    )
    __all__ += [
        "FTPServiceHandler",
        "GitServiceHandler",
        "RsyncServiceHandler",
        "SambaNfsServiceHandler",
        "TFTPServiceHandler",
        "WWWServiceHandler",
    ]
except ImportError:
    pass

try:
    from .backup import (
        BackupManifest,
        SrvBackupManager,
        default_backup_dir,
    )
    __all__ += ["BackupManifest", "SrvBackupManager", "default_backup_dir"]
except ImportError:
    pass

try:
    from .manager import (
        SrvManager,
        default_registry_path,
        get_default_manager,
        get_service_path,
        list_services,
        register_service,
    )
    __all__ += [
        "SrvManager",
        "default_registry_path",
        "get_default_manager",
        "get_service_path",
        "list_services",
        "register_service",
    ]
except ImportError:
    pass


def _selftest() -> bool:
    """Verify every name in ``__all__`` is importable from this package."""
    import importlib
    import sys

    pkg = importlib.import_module(__name__)
    missing = [name for name in __all__ if not hasattr(pkg, name)]
    if missing:
        print(
            f"srv selftest FAIL: missing {missing}",
            file=sys.stderr,
        )
        return False
    return True


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
