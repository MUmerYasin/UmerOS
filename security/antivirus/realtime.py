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

"""Real-time file system monitoring for active threat detection.

Design notes (H255):

* **Event-driven when possible.** The monitor prefers a real filesystem-event
  backend (``watchdog`` — inotify on Linux, FSEvents on macOS,
  ReadDirectoryChangesW on Windows). Only when no event backend is installed
  does it fall back to the mtime-polling scanner. The active backend is
  reported by :meth:`RealtimeMonitor.get_stats` so the mode is never
  mislabelled.
* **No deprecated event-loop API.** Uses ``asyncio.get_running_loop()``; the
  old ``asyncio.get_event_loop()`` call is gone.
* **Bounded blocking work.** Directory walks and file scans run in the default
  executor, so the event loop is not stalled by large trees.
* **Clean lifecycle.** The background task is retained and cancelled on
  :meth:`stop`, and the watchdog observer is stopped and joined.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Set

from .scanner import FileScanner, ScanReport, ScanResult

logger = logging.getLogger(__name__)


def _load_watchdog():
    """Return ``(Observer, FileSystemEventHandler)`` if watchdog is installed."""
    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except Exception:
        return None
    return Observer, FileSystemEventHandler


@dataclass
class MonitorEvent:
    event_type: str  # created, modified, deleted, moved
    file_path: str
    timestamp: float
    scan_result: Optional[ScanReport] = None

    def to_dict(self) -> dict:
        return {
            "event_type": self.event_type,
            "file_path": self.file_path,
            "timestamp": self.timestamp,
            "scan_result": self.scan_result.to_dict() if self.scan_result else None,
        }


class RealtimeMonitor:
    """Watches directories and scans new/modified files for threats.

    ``backend`` may be ``"watchdog"`` or ``"polling"``; ``None`` selects the
    best available backend (watchdog when installed, polling otherwise).
    """

    def __init__(
        self,
        scanner: FileScanner,
        poll_interval: float = 2.0,
        backend: Optional[str] = None,
    ):
        self.scanner = scanner
        self._watched_dirs: Set[str] = set()
        self._running = False
        self._events: List[MonitorEvent] = []
        self._poll_interval = (
            float(poll_interval) if poll_interval and poll_interval > 0 else 2.0
        )
        self._snapshots: Dict[str, Dict[str, float]] = {}
        self._on_threat: Optional[Callable[[MonitorEvent], None]] = None
        self._max_events = 500
        self._task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._queue: Optional[asyncio.Queue] = None
        self._observer = None
        self._wd_handler = None
        self._watchdog_watches: Dict[str, object] = {}

        if backend is not None and backend not in ("watchdog", "polling"):
            raise ValueError(f"unknown backend: {backend!r}")
        if backend == "watchdog":
            self._backend = "watchdog" if _load_watchdog() is not None else "polling"
        elif backend == "polling":
            self._backend = "polling"
        else:
            self._backend = (
                "watchdog" if _load_watchdog() is not None else "polling"
            )
        if backend == "watchdog" and self._backend == "polling":
            logger.warning(
                "watchdog backend requested but unavailable; using polling"
            )

    @property
    def backend(self) -> str:
        """The active monitoring backend: ``"watchdog"`` or ``"polling"``."""
        return self._backend

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def watched_dirs(self) -> List[str]:
        return sorted(self._watched_dirs)

    def set_threat_callback(self, callback: Callable[[MonitorEvent], None]):
        self._on_threat = callback

    def add_watch(self, dir_path: str) -> bool:
        if not os.path.isdir(dir_path):
            return False
        path = os.path.abspath(dir_path)
        self._watched_dirs.add(path)
        self._take_snapshot(path)
        if (
            self._running
            and self._backend == "watchdog"
            and self._observer is not None
            and path not in self._watchdog_watches
        ):
            self._watchdog_watches[path] = self._observer.schedule(
                self._wd_handler, path, recursive=True
            )
        return True

    def remove_watch(self, dir_path: str) -> bool:
        path = os.path.abspath(dir_path)
        if path not in self._watched_dirs:
            return False
        self._watched_dirs.discard(path)
        self._snapshots.pop(path, None)
        watch = self._watchdog_watches.pop(path, None)
        if watch is not None and self._observer is not None:
            try:
                self._observer.unschedule(watch)
            except Exception:
                logger.debug("failed to unschedule watchdog watch", exc_info=True)
        return True

    def _take_snapshot(self, dir_path: str):
        snapshot = {}
        for root, _, files in os.walk(dir_path):
            for fn in files:
                fp = os.path.join(root, fn)
                try:
                    snapshot[fp] = os.path.getmtime(fp)
                except OSError:
                    pass
        self._snapshots[os.path.abspath(dir_path)] = snapshot

    def _detect_changes(self) -> List[MonitorEvent]:
        events = []
        for watch_dir in list(self._watched_dirs):
            current = {}
            for root, _, files in os.walk(watch_dir):
                for fn in files:
                    fp = os.path.join(root, fn)
                    try:
                        current[fp] = os.path.getmtime(fp)
                    except OSError:
                        pass

            old = self._snapshots.get(watch_dir, {})

            # New or modified files
            for fp, mtime in current.items():
                if fp not in old:
                    events.append(MonitorEvent(
                        event_type="created",
                        file_path=fp,
                        timestamp=time.time(),
                    ))
                elif mtime > old[fp]:
                    events.append(MonitorEvent(
                        event_type="modified",
                        file_path=fp,
                        timestamp=time.time(),
                    ))

            # Deleted files
            for fp in old:
                if fp not in current:
                    events.append(MonitorEvent(
                        event_type="deleted",
                        file_path=fp,
                        timestamp=time.time(),
                    ))

            self._snapshots[watch_dir] = current

        return events

    def _record_event(self, event: MonitorEvent):
        self._events.append(event)
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events:]
        if self._on_threat:
            self._on_threat(event)

    async def _scan_event(self, event: MonitorEvent):
        loop = asyncio.get_running_loop()
        try:
            scan_report = await loop.run_in_executor(
                None, self.scanner.scan_file, event.file_path
            )
        except Exception:
            logger.debug("scan failed for %s", event.file_path, exc_info=True)
            return
        event.scan_result = scan_report
        if scan_report.result in (ScanResult.THREAT_FOUND, ScanResult.SUSPICIOUS):
            self._record_event(event)

    async def _poll_loop(self):
        loop = asyncio.get_running_loop()
        while self._running:
            await asyncio.sleep(self._poll_interval)
            if not self._running:
                break
            events = await loop.run_in_executor(None, self._detect_changes)
            for event in events:
                if event.event_type in ("created", "modified"):
                    await self._scan_event(event)

    async def _consume_queue(self):
        while self._running:
            if self._queue is None:
                return
            event = await self._queue.get()
            if event.event_type in ("created", "modified"):
                await self._scan_event(event)

    def _on_watchdog_event(self, event_type: str, path: str):
        """Called from the watchdog observer thread; hands off to the loop."""
        loop = self._loop
        queue = self._queue
        if loop is None or queue is None or not self._running:
            return
        event = MonitorEvent(
            event_type=event_type, file_path=path, timestamp=time.time()
        )
        try:
            loop.call_soon_threadsafe(queue.put_nowait, event)
        except RuntimeError:
            pass

    def _start_watchdog(self):
        loaded = _load_watchdog()
        if loaded is None:
            raise RuntimeError("watchdog is not installed")
        Observer, BaseHandler = loaded
        on_event = self._on_watchdog_event

        class _Handler(BaseHandler):
            def on_created(self, event):
                if not getattr(event, "is_directory", False):
                    on_event("created", event.src_path)

            def on_modified(self, event):
                if not getattr(event, "is_directory", False):
                    on_event("modified", event.src_path)

            def on_deleted(self, event):
                if not getattr(event, "is_directory", False):
                    on_event("deleted", event.src_path)

            def on_moved(self, event):
                if not getattr(event, "is_directory", False):
                    on_event(
                        "created",
                        getattr(event, "dest_path", event.src_path),
                    )

        handler = _Handler()
        observer = Observer()
        for path in list(self._watched_dirs):
            self._watchdog_watches[path] = observer.schedule(
                handler, path, recursive=True
            )
        observer.daemon = True
        observer.start()
        self._wd_handler = handler
        self._observer = observer

    async def start(self):
        if self._running:
            return
        loop = asyncio.get_running_loop()
        self._loop = loop
        self._running = True
        if self._backend == "watchdog":
            self._queue = asyncio.Queue()
            try:
                self._start_watchdog()
            except Exception:
                logger.warning(
                    "watchdog backend failed to start; falling back to polling",
                    exc_info=True,
                )
                self._backend = "polling"
                self._queue = None
        if self._backend == "watchdog":
            self._task = asyncio.create_task(self._consume_queue())
        else:
            self._task = asyncio.create_task(self._poll_loop())

    def stop(self):
        self._running = False
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=2.0)
            except Exception:
                logger.debug("error stopping watchdog observer", exc_info=True)
            self._observer = None
            self._wd_handler = None
            self._watchdog_watches.clear()
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._queue = None
        self._loop = None

    def get_events(self, limit: int = 50) -> List[MonitorEvent]:
        return list(reversed(self._events[-limit:]))

    def get_stats(self) -> dict:
        return {
            "running": self._running,
            "backend": self._backend,
            "watched_dirs": len(self._watched_dirs),
            "total_events": len(self._events),
            "threat_events": sum(
                1 for e in self._events
                if e.scan_result and e.scan_result.result == ScanResult.THREAT_FOUND
            ),
        }
