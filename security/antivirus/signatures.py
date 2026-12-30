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

"""Malware signature database with hash-based and pattern-based detection.

Design notes (H253):

* **The built-in set is a minimal demo database** (``BUILTIN_DB_IS_DEMO = True``),
  not a production malware feed. Only sourced, verifiable entries are kept: the
  EICAR test file and one published WannaCry SHA-256. The earlier synthetic
  placeholder hashes were removed rather than presented as real detections.
* **Custom databases are parsed strictly.** A malformed, non-object, or
  invalid-entry JSON database is logged and **refused** with
  :class:`SignatureDatabaseError` instead of being silently ignored (the old
  ``except ...: pass`` failed open, making custom detections vanish unnoticed).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

#: The built-in signatures are demo/illustrative data, not a real feed.
BUILTIN_DB_IS_DEMO = True


class SignatureDatabaseError(ValueError):
    """Raised when a custom signature database cannot be safely loaded."""


class ThreatLevel(Enum):
    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class Signature:
    name: str
    threat_level: ThreatLevel
    category: str  # malware, trojan, ransomware, adware, worm, rootkit
    md5: Optional[str] = None
    sha256: Optional[str] = None
    yara_rule: Optional[str] = None
    description: str = ""
    source: str = ""

    def matches_hash(self, file_hash: str) -> bool:
        if not file_hash:
            return False
        h = file_hash.lower()
        return (self.md5 or "").lower() == h or (self.sha256 or "").lower() == h


class SignatureDatabase:
    """In-memory signature database with built-in (demo) + custom signatures."""

    def __init__(self, db_path: Optional[str] = None):
        self.signatures: List[Signature] = []
        self.hash_index: Dict[str, Signature] = {}
        self.pattern_index: Dict[str, List[Signature]] = {}
        self._db_path = db_path or os.path.join(
            os.path.dirname(__file__), "signatures_db.json"
        )
        self._builtin_count = 0
        self._load_builtin_signatures()
        self._load_custom_signatures()

    def _load_builtin_signatures(self):
        """Load the built-in demo signatures (sourced, verifiable entries only)."""
        builtins = [
            Signature(
                name="EICAR-Test-File",
                threat_level=ThreatLevel.MEDIUM,
                category="test",
                md5="44d88612fea8a8f36de82e1278abb02f",
                sha256="275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f",
                description="Standard antivirus test file (EICAR)",
                source="EICAR standard test file (https://www.eicar.org/)",
            ),
            Signature(
                name="WannaCry-Ransomware",
                threat_level=ThreatLevel.CRITICAL,
                category="ransomware",
                # The previous code put this 64-hex SHA-256 in the md5 field.
                sha256="ed01ebfbc9eb5bbea545af4d01bf5f1071661840480439c6e5babe8e080e41aa",
                description="WannaCry ransomware variant",
                source="Published WannaCry sample SHA-256 (public IOC)",
            ),
        ]
        for sig in builtins:
            self._index_signature(sig)
        self._builtin_count = len(builtins)

    def _index_signature(self, sig: Signature):
        self.signatures.append(sig)
        if sig.md5:
            self.hash_index[sig.md5.lower()] = sig
        if sig.sha256:
            self.hash_index[sig.sha256.lower()] = sig
        if sig.yara_rule:
            self.pattern_index.setdefault(sig.category, []).append(sig)

    def _load_custom_signatures(self):
        if not os.path.exists(self._db_path):
            return
        try:
            with open(self._db_path, "r") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            logger.error(
                "refusing malformed signature database %s: %s", self._db_path, exc
            )
            raise SignatureDatabaseError(
                f"Malformed signature database {self._db_path}: {exc}"
            ) from exc
        if not isinstance(data, dict):
            logger.error(
                "refusing signature database %s: top-level JSON is not an object",
                self._db_path,
            )
            raise SignatureDatabaseError(
                f"Signature database {self._db_path} must be a JSON object"
            )
        items = data.get("signatures", [])
        if not isinstance(items, list):
            logger.error(
                "refusing signature database %s: 'signatures' is not a list",
                self._db_path,
            )
            raise SignatureDatabaseError(
                f"Signature database {self._db_path}: 'signatures' must be a list"
            )
        for item in items:
            try:
                sig = Signature(
                    name=item["name"],
                    threat_level=ThreatLevel(item.get("threat_level", "medium")),
                    category=item.get("category", "unknown"),
                    md5=item.get("md5"),
                    sha256=item.get("sha256"),
                    yara_rule=item.get("yara_rule"),
                    description=item.get("description", ""),
                    source=item.get("source", ""),
                )
            except (KeyError, TypeError, ValueError) as exc:
                logger.error(
                    "refusing signature database %s: invalid entry %r: %s",
                    self._db_path,
                    item,
                    exc,
                )
                raise SignatureDatabaseError(
                    f"Invalid signature entry in {self._db_path}: {exc}"
                ) from exc
            self._index_signature(sig)

    def save_custom_signatures(self):
        data = {
            "signatures": [
                {
                    "name": s.name,
                    "threat_level": s.threat_level.value,
                    "category": s.category,
                    "md5": s.md5,
                    "sha256": s.sha256,
                    "yara_rule": s.yara_rule,
                    "description": s.description,
                    "source": s.source,
                }
                for s in self.signatures[self._builtin_count:]
            ]
        }
        with open(self._db_path, "w") as f:
            json.dump(data, f, indent=2)

    def add_signature(self, sig: Signature):
        self._index_signature(sig)
        self.save_custom_signatures()

    def lookup_hash(self, file_hash: str) -> Optional[Signature]:
        if not file_hash:
            return None
        return self.hash_index.get(file_hash.lower())

    def get_stats(self) -> dict:
        categories = {}
        for sig in self.signatures:
            categories[sig.category] = categories.get(sig.category, 0) + 1
        return {
            "total_signatures": len(self.signatures),
            "hash_index_size": len(self.hash_index),
            "categories": categories,
            "builtin_db_is_demo": BUILTIN_DB_IS_DEMO,
            "builtin_signatures": self._builtin_count,
        }
