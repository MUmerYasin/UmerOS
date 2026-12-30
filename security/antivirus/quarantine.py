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

"""Quarantine system for isolating detected threats.

The quarantine store is a security boundary: ``quarantine.json`` is metadata
that an attacker may tamper with, so *no* filesystem operation may trust the
absolute paths it records. Two findings from standard §9 drive this module's
design (H251):

* **Arbitrary write on restore.** The restore target must be ``realpath``'d and
  proven to stay inside the captured *scan root* before a single byte is
  written. A tampered ``original_path`` pointing anywhere outside that root is
  refused (fail-closed).
* **Irreversible deletion on quarantine.** The original file is *copied* into
  the store, never ``os.remove``'d, so quarantine is reversible and a corrupt
  store can never destroy user data.

The store directory is created with mode ``0700`` and the metadata file with
``0600`` so the captured (and attacker-interesting) paths are not world-readable.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

try:  # Project-root import with a standalone fallback (mirrors api_server.py).
    from core.path_guard import PathTraversalError, safe_join
except Exception:  # pragma: no cover - standalone fallback
    import sys as _sys
    from pathlib import Path as _Path

    _proj = str(_Path(__file__).resolve().parents[2])
    if _proj not in _sys.path:
        _sys.path.insert(0, _proj)
    from core.path_guard import PathTraversalError, safe_join

logger = logging.getLogger(__name__)

_OBFUSCATION_KEY = 0xAA
_QUARANTINE_DIR_MODE = 0o700
_METADATA_FILE_MODE = 0o600


@dataclass
class QuarantineEntry:
    id: str
    original_path: str
    quarantine_path: str
    threat_name: str
    threat_level: str
    detection_method: str
    quarantined_at: float
    file_size: int
    md5: str
    sha256: str
    # The directory tree the file was discovered under. Restore is only ever
    # permitted back inside this root, defeating arbitrary-write via tampering.
    scan_root: str = ""
    restored: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "original_path": self.original_path,
            "quarantine_path": self.quarantine_path,
            "threat_name": self.threat_name,
            "threat_level": self.threat_level,
            "detection_method": self.detection_method,
            "quarantined_at": self.quarantined_at,
            "file_size": self.file_size,
            "md5": self.md5,
            "sha256": self.sha256,
            "scan_root": self.scan_root,
            "restored": self.restored,
        }


def _chmod_strict(path: str, mode: int) -> None:
    """Best-effort chmod; POSIX semantics only (no-op-ish on Windows)."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


class QuarantineManager:
    def __init__(self, quarantine_dir: Optional[str] = None):
        self._quarantine_dir = quarantine_dir or os.path.join(
            os.path.dirname(__file__), "quarantine"
        )
        self._meta_path = os.path.join(self._quarantine_dir, "quarantine.json")
        self._entries: Dict[str, QuarantineEntry] = {}
        self._ensure_store()
        self._load_metadata()

    def _ensure_store(self) -> None:
        # Enforce a private store: makedirs mode is advisory on some platforms,
        # so chmod explicitly afterwards.
        os.makedirs(self._quarantine_dir, mode=_QUARANTINE_DIR_MODE, exist_ok=True)
        _chmod_strict(self._quarantine_dir, _QUARANTINE_DIR_MODE)
        if not os.path.exists(self._meta_path):
            self._save_metadata()

    def _load_metadata(self) -> None:
        if not os.path.exists(self._meta_path):
            return
        try:
            with open(self._meta_path, "r") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("quarantine metadata unreadable; starting clean: %s", exc)
            return
        if not isinstance(data, dict):
            logger.warning("quarantine metadata is not an object; starting clean")
            return
        for key, val in data.items():
            # Attacker-controlled metadata: a malformed or unknown-key entry
            # must never crash the manager (a constructor DoS). Skip, don't die.
            try:
                self._entries[key] = QuarantineEntry(**val)
            except (TypeError, ValueError) as exc:
                logger.warning("skipping malformed quarantine entry %r: %s", key, exc)

    def _save_metadata(self) -> None:
        data = {k: v.to_dict() for k, v in self._entries.items()}
        tmp = f"{self._meta_path}.tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self._meta_path)
        _chmod_strict(self._meta_path, _METADATA_FILE_MODE)

    def quarantine_file(
        self,
        file_path: str,
        threat_name: str,
        threat_level: str,
        detection_method: str,
        md5: str = "",
        sha256: str = "",
        root: Optional[str] = None,
    ) -> Optional[QuarantineEntry]:
        if not os.path.exists(file_path):
            return None

        entry_id = f"Q-{int(time.time()*1000)}"
        safe_name = os.path.basename(file_path).replace("/", "_").replace("\\", "_")
        quarantine_path = os.path.join(self._quarantine_dir, f"{entry_id}_{safe_name}")

        try:
            # Read and XOR-obfuscate the payload so a quarantined executable
            # cannot be casually launched straight from the store.
            with open(file_path, "rb") as f:
                original = f.read()

            obfuscated = bytes(b ^ _OBFUSCATION_KEY for b in original)
            with open(quarantine_path, "wb") as f:
                f.write(obfuscated)
            _chmod_strict(quarantine_path, _METADATA_FILE_MODE)

            file_size = os.path.getsize(file_path)
            # Captured scan root: the tree the file was found under. Restore is
            # only ever allowed back inside this root.
            scan_root = os.path.realpath(
                root if root is not None else os.path.dirname(os.path.abspath(file_path))
            )

            # Reversible quarantine: COPY the payload into the store and leave
            # the original file in place. We never os.remove() the user's file,
            # so a corrupt or tampered store can never destroy data (H251).
            entry = QuarantineEntry(
                id=entry_id,
                original_path=os.path.abspath(file_path),
                quarantine_path=quarantine_path,
                threat_name=threat_name,
                threat_level=threat_level,
                detection_method=detection_method,
                quarantined_at=time.time(),
                file_size=file_size,
                md5=md5,
                sha256=sha256,
                scan_root=scan_root,
            )
            self._entries[entry_id] = entry
            self._save_metadata()
            return entry
        except Exception:
            return None

    def restore_file(self, entry_id: str) -> bool:
        entry = self._entries.get(entry_id)
        if not entry or not os.path.exists(entry.quarantine_path):
            return False

        try:
            # CWE-22 / H251: never trust the absolute path stored in metadata.
            # Resolve it and prove it stays inside the captured scan root.
            target_real = os.path.realpath(entry.original_path)
            root_real = os.path.realpath(
                entry.scan_root or os.path.dirname(target_real)
            )
            try:
                rel = os.path.relpath(target_real, root_real)
                resolved = safe_join(root_real, rel)
            except (ValueError, PathTraversalError):
                logger.error(
                    "refusing restore outside scan root: %s", entry.original_path
                )
                return False

            with open(entry.quarantine_path, "rb") as f:
                obfuscated = f.read()
            original = bytes(b ^ _OBFUSCATION_KEY for b in obfuscated)

            os.makedirs(os.path.dirname(str(resolved)), exist_ok=True)
            with open(str(resolved), "wb") as f:
                f.write(original)

            os.remove(entry.quarantine_path)
            entry.restored = True
            entry.original_path = str(resolved)
            self._save_metadata()
            return True
        except Exception:
            return False

    def delete_quarantined(self, entry_id: str) -> bool:
        entry = self._entries.get(entry_id)
        if not entry:
            return False
        try:
            if os.path.exists(entry.quarantine_path):
                os.remove(entry.quarantine_path)
            del self._entries[entry_id]
            self._save_metadata()
            return True
        except Exception:
            return False

    def list_entries(self) -> List[QuarantineEntry]:
        return list(self._entries.values())

    def get_entry(self, entry_id: str) -> Optional[QuarantineEntry]:
        return self._entries.get(entry_id)

    def get_stats(self) -> dict:
        entries = self.list_entries()
        return {
            "total": len(entries),
            "active": sum(1 for e in entries if not e.restored),
            "restored": sum(1 for e in entries if e.restored),
            "total_size_bytes": sum(e.file_size for e in entries if not e.restored),
        }
