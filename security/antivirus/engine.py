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

"""Main antivirus engine orchestrating all components.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

from typing import Callable, List, Optional

from .heuristics import HeuristicAnalyzer
from .quarantine import QuarantineManager
from .realtime import RealtimeMonitor
from .scanner import FileScanner, ScanReport, ScanResult, ScanStats
from .signatures import SignatureDatabase, ThreatLevel


class AntivirusEngine:
    """Unified antivirus engine combining signatures, heuristics, quarantine, and real-time monitoring."""

    def __init__(self, db_path: Optional[str] = None, quarantine_dir: Optional[str] = None):
        self.db = SignatureDatabase(db_path)
        self.heuristic = HeuristicAnalyzer()
        self.scanner = FileScanner(self.db, self.heuristic)
        self.quarantine = QuarantineManager(quarantine_dir)
        self.realtime = RealtimeMonitor(self.scanner)
        self._threat_callback: Optional[Callable] = None

    def set_threat_callback(self, callback: Callable):
        self._threat_callback = callback
        self.realtime.set_threat_callback(self._on_threat_detected)

    def _on_threat_detected(self, event):
        if self._threat_callback:
            self._threat_callback(event)

    def scan_file(self, file_path: str) -> ScanReport:
        return self.scanner.scan_file(file_path)

    async def scan_directory(
        self,
        dir_path: str,
        on_progress: Optional[Callable[[ScanReport], None]] = None,
    ) -> tuple[List[ScanReport], ScanStats]:
        return await self.scanner.scan_directory(dir_path, on_progress)

    def quarantine_threat(self, report: ScanReport, root: Optional[str] = None):
        if report.result == ScanResult.THREAT_FOUND:
            # The API historically passed a plain string for threat_level
            # (api_server.handle_quarantine), while the scanner passes the
            # ThreatLevel enum. Normalize both to the stored string value so a
            # str payload can never raise AttributeError on `.value`.
            tl = report.threat_level
            if isinstance(tl, ThreatLevel):
                threat_level = tl.value
            else:
                threat_level = str(tl) if tl else "medium"
            return self.quarantine.quarantine_file(
                file_path=report.file_path,
                threat_name=report.threat_name or "Unknown",
                threat_level=threat_level,
                detection_method=report.detection_method,
                md5=report.md5,
                sha256=report.sha256,
                root=root,
            )
        return None

    def restore_quarantined(self, entry_id: str) -> bool:
        return self.quarantine.restore_file(entry_id)

    def delete_quarantined(self, entry_id: str) -> bool:
        return self.quarantine.delete_quarantined(entry_id)

    def add_watch(self, dir_path: str) -> bool:
        return self.realtime.add_watch(dir_path)

    def remove_watch(self, dir_path: str) -> bool:
        return self.realtime.remove_watch(dir_path)

    async def start_realtime(self):
        await self.realtime.start()

    def stop_realtime(self):
        self.realtime.stop()

    def cancel_scan(self):
        self.scanner.cancel_scan()

    def get_dashboard(self) -> dict:
        sig_stats = self.db.get_stats()
        quarantine_stats = self.quarantine.get_stats()
        realtime_stats = self.realtime.get_stats()
        return {
            "engine_status": "active",
            "signatures": sig_stats,
            "quarantine": quarantine_stats,
            "realtime": realtime_stats,
            "realtime_running": self.realtime.is_running,
            "scanning": self.scanner.is_scanning,
        }

    def get_quarantine_list(self) -> list:
        return [e.to_dict() for e in self.quarantine.list_entries()]

    def get_realtime_events(self, limit: int = 50) -> list:
        return [e.to_dict() for e in self.realtime.get_events(limit)]

    def get_watched_dirs(self) -> list:
        return self.realtime.watched_dirs


def _selftest() -> bool:
    """Exercise AntivirusEngine: EICAR signature hit, clean file, dashboard."""
    import os
    import tempfile

    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            eng = AntivirusEngine(quarantine_dir=os.path.join(tmp, "quarantine"))
            eicar_path = os.path.join(tmp, "eicar.com")
            clean_path = os.path.join(tmp, "clean.txt")
            with open(eicar_path, "wb") as fh:
                fh.write(eicar)
            with open(clean_path, "wb") as fh:
                fh.write(b"just a plain text file\n")
            report = eng.scan_file(eicar_path)
            assert report.result == ScanResult.THREAT_FOUND, report.result
            assert report.threat_name == "EICAR-Test-File", report.threat_name
            clean = eng.scan_file(clean_path)
            assert clean.result == ScanResult.CLEAN, clean.result
            dashboard = eng.get_dashboard()
            assert dashboard["engine_status"] == "active"
            for key in ("signatures", "quarantine", "realtime"):
                assert key in dashboard, key
        return True
    except Exception as exc:
        import traceback

        traceback.print_exc()
        print(f"security.antivirus.engine _selftest FAILED: {exc}")
        return False
