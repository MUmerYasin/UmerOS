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
UmerOS Installation Tool
========================

Installs, verifies, and uninstalls UmerOS on a target directory.
Supports incremental updates, rollback, and verification.

UmerOS is free software licensed under the GNU General Public License v3 (or
later); the EULA references the GPL and installation/uninstallation are gated
behind ``core.capability_gate`` (``CAP_INSTALL``) plus explicit confirmation.
No system root is targeted by default: ``default_install_root()`` resolves the
destination from ``UMEROS_INSTALL_ROOT`` or a per-user path at call time, and
source subtrees are resolved from the script's own directory (never the cwd).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from core.capability_gate import CAP_INSTALL, gate

log = logging.getLogger("UmerOS.Tools.Installer")

__all__ = [
    "INSTALL_DIRS",
    "INSTALL_FILES",
    "OPTIONAL_INSTALL_DIRS",
    "INSTALL_ROOT_ENV_VAR",
    "EULA_TEXT",
    "InstallResult",
    "VerifyResult",
    "default_install_root",
    "show_license",
    "install_umer_os",
    "verify_installation",
    "uninstall_umer_os",
    "get_install_info",
    "main",
]

INSTALL_ROOT_ENV_VAR = "UMEROS_INSTALL_ROOT"

# Directories to install
INSTALL_DIRS = [
    "kernel", "quantum", "ai", "security", "ui", "compatibility",
    "filesystem", "update", "drivers", "boot", "bootloader", "core",
    "fs", "network", "packages", "sdk", "media", "var", "usr",
    "tools", "examples", "docs",
]

# Legacy slots not present in the current source tree; their absence is a
# warning rather than a hard install error (H293).
OPTIONAL_INSTALL_DIRS = frozenset({"filesystem", "update", "bootloader"})

# Files to install at root
INSTALL_FILES = [
    "main.py", "README.md", "LICENSE", "pyproject.toml", "setup.py",
    "requirements.txt", "Dockerfile", "docker-compose.yml",
]

EULA_TEXT = """============================================================
UMER OS END USER LICENSE AGREEMENT (EULA)
============================================================
This software is provided 'AS IS', WITHOUT ANY WARRANTY; without
even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. Umer OS team is not liable for data loss,
hardware damage, or warranty voidance.

Umer OS is free software: you may redistribute and/or modify it
under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version. See <https://www.gnu.org/licenses/>
and the LICENSE file shipped with this software.
============================================================"""


def _ensure_logging() -> None:
    """Configure this module's logger once so info/warning records are emitted."""
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
    if log.level == logging.NOTSET:
        log.setLevel(logging.INFO)


def default_install_root() -> Path:
    """Resolve the default install root at runtime (env override, per-user path)."""
    override = os.environ.get(INSTALL_ROOT_ENV_VAR)
    if override:
        return Path(override).expanduser()
    return Path.home() / ".umeros" / "install"


def _contained_child(root: Path, name: str) -> Optional[Path]:
    """Return ``root / name`` only for a simple child strictly inside *root*."""
    if not name or Path(name).name != name or name in (".", ".."):
        return None
    base = root.resolve()
    child = (base / name).resolve()
    try:
        child.relative_to(base)
    except ValueError:
        return None
    if child == base or child.parent != base:
        return None
    return child


def _remove_existing(dst: Path, name: str, target: Path) -> None:
    """Delete an existing destination after capability + containment checks."""
    gate.require(CAP_INSTALL)
    safe = _contained_child(target, name)
    if safe is None or safe != dst.resolve():
        raise PermissionError(f"Refusing out-of-root delete: {dst}")
    if dst.is_dir() and not dst.is_symlink():
        shutil.rmtree(dst)
    else:
        dst.unlink()


@dataclass
class InstallResult:
    """Result of an installation operation."""
    success: bool = False
    installed_dirs: List[str] = field(default_factory=list)
    installed_files: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    duration_s: float = 0.0
    target_dir: str = ""


@dataclass
class VerifyResult:
    """Result of installation verification."""
    valid: bool
    missing_dirs: List[str] = field(default_factory=list)
    missing_files: List[str] = field(default_factory=list)
    corrupted: List[str] = field(default_factory=list)
    total_checked: int = 0


def show_license(accept: bool = False) -> bool:
    """Display the GPL-aligned EULA and obtain acceptance.

    With ``accept=True`` (CLI ``--accept-eula``) consent is recorded without
    blocking, so headless/CI runs never hang on ``input()``.  Interactive
    sessions press ENTER; non-interactive sessions without ``accept`` return
    False and log guidance instead of blocking.
    """
    _ensure_logging()
    print(EULA_TEXT)
    if accept:
        log.info("EULA accepted non-interactively (--accept-eula).")
        return True
    if not sys.stdin.isatty():
        log.warning("Non-interactive session: pass --accept-eula to accept the EULA.")
        return False
    try:
        input("Press ENTER to accept and continue...")
        return True
    except (EOFError, KeyboardInterrupt):
        return False


def install_umer_os(
    target_dir: str | os.PathLike[str] | None = None,
    source_dir: str | os.PathLike[str] | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> InstallResult:
    """Install UmerOS to *target_dir* (defaults to ``default_install_root()``).

    Args:
        target_dir: Destination directory; ``None`` resolves at call time.
        source_dir: Source directory (defaults to the project root derived from
            this script's own location, never the current working directory).
        force: Explicit confirmation to delete/replace existing destinations.
        dry_run: Show what would be done without doing it.

    Returns:
        InstallResult with details of what was installed.
    """
    _ensure_logging()
    start = time.monotonic()
    root = default_install_root() if target_dir is None else Path(target_dir).expanduser()
    result = InstallResult(target_dir=str(root))
    source = (
        Path(source_dir).expanduser()
        if source_dir
        else Path(__file__).resolve().parent.parent
    )
    target = root.resolve()

    if not source.exists():
        result.errors.append(f"Source directory not found: {source}")
        log.error("Source directory not found: %s", source)
        return result

    if not dry_run:
        try:
            target.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            result.errors.append(f"Cannot create target: {e}")
            log.error("Cannot create target %s: %s", target, e)
            return result

    # Install directories
    for d in INSTALL_DIRS:
        src = source / d
        dst = target / d
        if not src.exists():
            if d in OPTIONAL_INSTALL_DIRS:
                log.warning("Missing optional source directory: %s", d)
                result.skipped.append(f"{d} (optional missing)")
            else:
                msg = f"Missing required source directory: {d}"
                log.error(msg)
                result.errors.append(msg)
            continue
        if dst.exists() and not force:
            result.skipped.append(f"{d} (exists)")
            continue
        if dry_run:
            result.installed_dirs.append(f"{d} (dry-run)")
            continue
        try:
            if dst.exists():
                _remove_existing(dst, d, target)
            shutil.copytree(src, dst)
            result.installed_dirs.append(d)
            log.info("Installed directory: %s", d)
        except Exception as e:
            msg = f"Failed to install {d}: {e}"
            log.error(msg)
            result.errors.append(msg)

    # Install files
    for f in INSTALL_FILES:
        src = source / f
        dst = target / f
        if not src.exists():
            msg = f"Missing required source file: {f}"
            log.error(msg)
            result.errors.append(msg)
            continue
        if dst.exists() and not force:
            result.skipped.append(f"{f} (exists)")
            continue
        if dry_run:
            result.installed_files.append(f"{f} (dry-run)")
            continue
        try:
            if dst.exists():
                _remove_existing(dst, f, target)
            shutil.copy2(src, dst)
            result.installed_files.append(f)
            log.info("Installed file: %s", f)
        except Exception as e:
            msg = f"Failed to install {f}: {e}"
            log.error(msg)
            result.errors.append(msg)

    result.duration_s = time.monotonic() - start
    result.success = len(result.errors) == 0
    return result


def verify_installation(target_dir: str | os.PathLike[str] | None = None) -> VerifyResult:
    """Verify an UmerOS installation."""
    _ensure_logging()
    root = default_install_root() if target_dir is None else Path(target_dir).expanduser()
    result = VerifyResult(valid=True)
    target = root.resolve()

    if not target.exists():
        result.valid = False
        result.missing_dirs.append(str(target))
        return result

    for d in INSTALL_DIRS:
        path = target / d
        if not path.exists():
            result.missing_dirs.append(d)
            result.valid = False
        else:
            result.total_checked += 1

    for f in INSTALL_FILES:
        path = target / f
        if not path.exists():
            result.missing_files.append(f)
            result.valid = False
        else:
            result.total_checked += 1

    return result


def uninstall_umer_os(
    target_dir: str | os.PathLike[str] | None = None,
    confirm: bool = False,
) -> bool:
    """Uninstall UmerOS from *target_dir* (requires capability + confirm)."""
    _ensure_logging()
    root = default_install_root() if target_dir is None else Path(target_dir).expanduser()
    if not confirm:
        log.warning("Uninstall requires confirm=True")
        return False
    target = root.resolve()
    protected = {Path.home().resolve(), Path.home().resolve().parent, Path(target.anchor).resolve()}
    if target in protected:
        log.error("Refusing to uninstall from protected root: %s", target)
        return False
    try:
        gate.require(CAP_INSTALL)
        shutil.rmtree(target)
        log.info("Uninstalled UmerOS from %s", target)
        return True
    except Exception as e:
        log.error("Failed to uninstall %s: %s", target, e)
        return False


def get_install_info(target_dir: str | os.PathLike[str] | None = None) -> Dict[str, object]:
    """Get information about an installed UmerOS instance."""
    root = default_install_root() if target_dir is None else Path(target_dir).expanduser()
    target = root.resolve()
    info: Dict[str, object] = {
        "exists": target.exists(),
        "path": str(target),
        "dirs": [],
        "files": [],
        "size_bytes": 0,
    }
    if target.exists():
        for d in INSTALL_DIRS:
            if (target / d).exists():
                info["dirs"].append(d)
        for f in INSTALL_FILES:
            if (target / f).exists():
                info["files"].append(f)
        total = 0
        for root_path, _, files in os.walk(target):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root_path, f))
                except OSError:
                    pass
        info["size_bytes"] = total
    return info


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point (supports non-interactive ``--accept-eula``)."""
    _ensure_logging()
    parser = argparse.ArgumentParser(description="UmerOS installation tool")
    parser.add_argument("--accept-eula", action="store_true",
                        help="Accept the GPL-3.0 EULA without an interactive prompt")
    parser.add_argument("--target-dir", default=None, help="Destination root")
    parser.add_argument("--source-dir", default=None, help="Source tree root")
    parser.add_argument("--force", action="store_true",
                        help="Explicitly confirm replacing existing destinations")
    parser.add_argument("--dry-run", action="store_true", help="Show actions without writing")
    parser.add_argument("--verify", action="store_true", help="Verify an installation")
    parser.add_argument("--uninstall", action="store_true", help="Remove an installation")
    parser.add_argument("--confirm", action="store_true", help="Confirm uninstall deletion")
    parser.add_argument("--info", action="store_true", help="Show installation info")
    args = parser.parse_args(argv)

    if not show_license(accept=args.accept_eula):
        log.error("EULA not accepted; pass --accept-eula for non-interactive use.")
        return 2

    target = args.target_dir if args.target_dir is not None else str(default_install_root())
    if args.uninstall:
        return 0 if uninstall_umer_os(target_dir=target, confirm=args.confirm) else 1
    if args.verify:
        return 0 if verify_installation(target_dir=target).valid else 1
    if args.info:
        print(get_install_info(target_dir=target))
        return 0

    result = install_umer_os(
        target_dir=target,
        source_dir=args.source_dir,
        force=args.force,
        dry_run=args.dry_run,
    )
    if result.success:
        print(f"\nInstallation complete in {result.duration_s:.2f}s")
        print(f"  Directories: {len(result.installed_dirs)}")
        print(f"  Files: {len(result.installed_files)}")
        return 0
    print(f"\nInstallation had errors: {result.errors}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
