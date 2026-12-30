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

"""Heuristic analysis engine for zero-day and unknown threats.

Design notes (H252):

* **Bounded reads.** ``analyze`` reads at most ``MAX_SCAN_BYTES`` (default
  1 MiB) instead of the whole file, so a large or sparse file cannot exhaust
  memory during a scan. The truncated flag is surfaced on the result.
* **Cross-platform coverage.** Patterns and magic-byte checks cover both
  Windows/PE and Linux/ELF binaries (the OS is Linux-based).
* **False-positive control.** Each pattern carries a weight; dual-use
  indicators (e.g. ``reverse_tcp <ip>``, ``wget | sh``) score lower, and a
  MALICIOUS verdict additionally requires corroboration (at least two
  independent signals), so a lone dual-use hit cannot trip auto-quarantine.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional


class HeuristicVerdict(Enum):
    CLEAN = "clean"
    SUSPICIOUS = "suspicious"
    MALICIOUS = "malicious"


@dataclass
class HeuristicResult:
    verdict: HeuristicVerdict
    score: float  # 0.0 = clean, 1.0 = definitely malicious
    reasons: List[str]
    suggestions: List[str]
    truncated: bool = False


class HeuristicAnalyzer:
    """Static heuristic analysis for detecting unknown malware patterns."""

    #: Maximum number of bytes read from any single file for analysis.
    MAX_SCAN_BYTES = 1024 * 1024

    # (regex, description, weight). Dual-use indicators carry a lower weight
    # so a single incidental match does not drive the score up.
    DANGEROUS_PATTERNS = [
        (r"eval\s*\(\s*base64_decode", "Obfuscated code via eval+base64", 0.3),
        (r"exec\s*\(\s*chr\(", "Obfuscated code via exec+chr", 0.3),
        (r"System\.Reflection\.Assembly.*Load", ".NET dynamic assembly loading", 0.3),
        (r"powershell.*-enc\s+[A-Za-z0-9+/=]{20,}", "Encoded PowerShell command", 0.3),
        (r"cmd\.exe.*/c.*del.*(/s|/q)", "Mass file deletion attempt", 0.3),
        (r"HKEY_LOCAL_MACHINE.*RunOnce", "Persistence via registry RunOnce", 0.3),
        (r"\\\\\\.\\pipe\\", "Named pipe communication (C2 channel)", 0.2),
        (r"CreateRemoteThread", "Process injection via remote thread", 0.3),
        (r"VirtualAllocEx.*MEM_COMMIT", "Memory allocation in remote process", 0.3),
        (r"WriteProcessMemory", "Writing to remote process memory", 0.3),
        (r"mimikatz|sekurlsa::logonpasswords", "Credential dumping tool detected", 0.3),
        (r"Invoke-Mimikatz|Invoke-TokenManipulate", "PowerShell post-exploitation", 0.3),
        (r"reverse_tcp.*\d+\.\d+\.\d+\.\d+", "Reverse shell TCP connection", 0.15),
        (r"base64_decode\s*\(\s*\$_(GET|POST|REQUEST)", "Web shell obfuscation", 0.3),
        (r"shell_exec\s*\(\s*\$_(GET|POST)", "PHP web shell execution", 0.3),
        (r"<%.*eval\s+request", "ASP web shell detected", 0.3),
        (r"wget\s+.*\|\s*sh", "Remote script execution via pipe", 0.15),
        (r"curl\s+.*\|\s*(ba)?sh", "Remote script execution via pipe", 0.15),
        # Linux / ELF-oriented indicators.
        (r"LD_PRELOAD", "Dynamic linker hijack via LD_PRELOAD", 0.15),
        (r"/etc/cron(?:\.d|tab)?\b|crontab\s+-", "Persistence via cron", 0.2),
        (r"chmod\s+(?:[0-7]*[4-7][0-7]{3}|\+s\b)", "Setuid/setgid permission change", 0.2),
        (r"/dev/tcp/|(?:nc|ncat)\s+-e\b|socat\s+.*\bexec:", "Reverse shell via /dev/tcp or netcat", 0.2),
        (r"base64\s+-d\s*\|\s*(?:ba)?sh", "Obfuscated shell execution via base64 pipe", 0.3),
    ]

    HIGH_ENTROPY_THRESHOLD = 7.5  # Random/encrypted content
    PE_SUSPICIOUS_SECTIONS = [".upx", ".aspack", ".vmp", ".themida"]
    RANSOM_KEYWORDS = [
        "decrypt", "recover", "bitcoin", "wallet", "ransom",
        "encrypted", "pay", "deadline", "btc", "monero",
    ]

    def __init__(self, max_scan_bytes: Optional[int] = None):
        if max_scan_bytes and max_scan_bytes > 0:
            self.max_scan_bytes = int(max_scan_bytes)
        else:
            self.max_scan_bytes = self.MAX_SCAN_BYTES

    def _read_bounded(self, file_path: str) -> tuple[bytes, bool]:
        """Read at most ``max_scan_bytes`` from ``file_path``.

        Reads one extra byte to detect truncation without ever loading the
        whole file (defeats memory exhaustion on large/sparse files).
        """
        limit = self.max_scan_bytes
        with open(file_path, "rb") as f:
            data = f.read(limit + 1)
        if len(data) > limit:
            return data[:limit], True
        return data, False

    def analyze(self, file_path: str) -> HeuristicResult:
        score = 0.0
        reasons = []
        suggestions = []

        try:
            content, truncated = self._read_bounded(file_path)
        except (PermissionError, OSError) as e:
            return HeuristicResult(
                verdict=HeuristicVerdict.SUSPICIOUS,
                score=0.3,
                reasons=[f"Cannot read file: {e}"],
                suggestions=["Check file permissions"],
            )

        text_content = content.decode("utf-8", errors="ignore")

        signals = 0

        # Pattern matching (weighted; dual-use patterns score lower)
        for pattern, desc, weight in self.DANGEROUS_PATTERNS:
            if re.search(pattern, text_content, re.IGNORECASE):
                score += weight
                signals += 1
                reasons.append(f"Suspicious pattern: {desc}")

        # Entropy analysis (on the bounded sample)
        entropy = self._calculate_entropy(content)
        if entropy > self.HIGH_ENTROPY_THRESHOLD:
            score += 0.2
            signals += 1
            reasons.append(f"High entropy ({entropy:.2f}) - possible packed/encrypted")

        # PE header analysis (Windows executables)
        if content[:2] == b"MZ":
            score += 0.1
            signals += 1
            reasons.append("Windows executable (PE) detected")
            for section in self.PE_SUSPICIOUS_SECTIONS:
                if section.encode() in content:
                    score += 0.2
                    signals += 1
                    reasons.append(f"Packer section detected: {section}")

        # ELF header analysis (Linux executables)
        if content[:4] == b"\x7fELF":
            score += 0.1
            signals += 1
            reasons.append("Linux executable (ELF) detected")

        # Ransom note detection
        text_lower = text_content.lower()
        ransom_hits = sum(1 for kw in self.RANSOM_KEYWORDS if kw in text_lower)
        if ransom_hits >= 3:
            score += 0.4
            signals += 1
            reasons.append(f"Ransomware indicators found ({ransom_hits} keywords)")

        # Script file analysis
        ext = os.path.splitext(file_path)[1].lower()
        if ext in (".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".ps1", ".bat", ".cmd"):
            score += 0.15
            signals += 1
            reasons.append(f"Script file type: {ext}")

        # Determine verdict. MALICIOUS additionally requires corroboration
        # (>= 2 independent signals) to cut dual-use false positives.
        score = min(score, 1.0)
        if score >= 0.7 and signals >= 2:
            verdict = HeuristicVerdict.MALICIOUS
            suggestions.append("Quarantine this file immediately")
        elif score >= 0.3:
            verdict = HeuristicVerdict.SUSPICIOUS
            suggestions.append("Run full system scan")
            suggestions.append("Submit for manual analysis")
        else:
            verdict = HeuristicVerdict.CLEAN

        return HeuristicResult(
            verdict=verdict,
            score=round(score, 3),
            reasons=reasons or ["No suspicious patterns found"],
            suggestions=suggestions,
            truncated=truncated,
        )

    def _calculate_entropy(self, data: bytes) -> float:
        if not data:
            return 0.0
        freq = [0] * 256
        for byte in data:
            freq[byte] += 1
        length = len(data)
        entropy = 0.0
        for count in freq:
            if count > 0:
                p = count / length
                entropy -= p * math.log2(p)
        return entropy

    def analyze_text(self, text: str) -> HeuristicResult:
        score = 0.0
        reasons = []
        hits = 0
        for pattern, desc, weight in self.DANGEROUS_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                score += weight
                hits += 1
                reasons.append(f"Suspicious pattern: {desc}")
        score = min(score, 1.0)
        verdict = (
            HeuristicVerdict.MALICIOUS if score >= 0.7 and hits >= 2
            else HeuristicVerdict.SUSPICIOUS if score >= 0.3
            else HeuristicVerdict.CLEAN
        )
        return HeuristicResult(verdict=verdict, score=round(score, 3), reasons=reasons or ["Clean"], suggestions=[])
