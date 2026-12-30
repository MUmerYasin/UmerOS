"""Regression + mutation tests for security/antivirus/realtime.py (H255).

H255 covers two findings:

1. **Real-time is polling** — the monitor re-walked watched directories every
   2 seconds comparing mtime snapshots (no inotify/watchdog events), giving a
   detection blind window and CPU cost on large trees.
2. **Deprecated event-loop API** — ``asyncio.get_event_loop()`` was used inside
   the async monitor loop (and in ``scanner.scan_directory``).

These tests pin the fix:
* an event-driven ``watchdog`` backend is selected when available (exercised
  with a fake watchdog observer so it runs on any platform);
* the polling backend remains an honest, explicitly-reported fallback;
* ``get_event_loop()`` is gone in favour of ``get_running_loop()``;
* the monitor task is retained and cancelled on ``stop()``.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

import asyncio
import ast
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from security.antivirus.realtime import MonitorEvent, RealtimeMonitor
from security.antivirus.scanner import ScanReport, ScanResult

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeScanner:
    def __init__(self, result=ScanResult.THREAT_FOUND):
        self.result = result
        self.scanned = []

    def scan_file(self, path):
        self.scanned.append(path)
        return ScanReport(
            file_path=path,
            result=self.result,
            threat_name="Test-Threat" if self.result == ScanResult.THREAT_FOUND else None,
        )


class FakeObserver:
    instances = []

    def __init__(self):
        self.scheduled = []
        self.started = False
        self.stopped = False
        self.joined = False
        FakeObserver.instances.append(self)

    def schedule(self, handler, path, recursive=False):
        watch = {"handler": handler, "path": path, "recursive": recursive}
        self.scheduled.append(watch)
        return watch

    def unschedule(self, watch):
        self.scheduled.remove(watch)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def join(self, timeout=None):
        self.joined = True


class FailingObserver(FakeObserver):
    def start(self):
        raise RuntimeError("observer failed to start")


class FakeBaseHandler:
    pass


class FakeEvent:
    def __init__(self, src_path, is_directory=False, dest_path=None):
        self.src_path = src_path
        self.is_directory = is_directory
        self.dest_path = dest_path if dest_path is not None else src_path


def _fake_watchdog(observer_cls=FakeObserver):
    obs = types.ModuleType("watchdog.observers")
    obs.Observer = observer_cls
    ev = types.ModuleType("watchdog.events")
    ev.FileSystemEventHandler = FakeBaseHandler
    pkg = types.ModuleType("watchdog")
    pkg.observers = obs
    pkg.events = ev
    return {
        "watchdog": pkg,
        "watchdog.observers": obs,
        "watchdog.events": ev,
    }


def _without_watchdog():
    """Context manager-ish dict patch that removes any watchdog modules."""
    mods = {k: None for k in list(sys.modules) if k.startswith("watchdog")}
    # Also block future imports by inserting sentinel None entries.
    mods.setdefault("watchdog", None)
    mods.setdefault("watchdog.observers", None)
    mods.setdefault("watchdog.events", None)
    return mods


def _has_call_attr(tree, attr: str) -> bool:
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == attr
        ):
            return True
    return False


class DeprecatedApiRemoved(unittest.TestCase):
    def test_no_get_event_loop_in_antivirus_sources(self):
        for rel in (
            "security/antivirus/realtime.py",
            "security/antivirus/scanner.py",
        ):
            src = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src)
            self.assertFalse(
                _has_call_attr(tree, "get_event_loop"),
                f"deprecated get_event_loop() call in {rel}",
            )
        rt = (PROJECT_ROOT / "security/antivirus/realtime.py").read_text(
            encoding="utf-8"
        )
        self.assertTrue(_has_call_attr(ast.parse(rt), "get_running_loop"))


class BackendSelection(unittest.TestCase):
    def test_polling_when_watchdog_absent(self):
        with mock.patch.dict(sys.modules, _without_watchdog()):
            mon = RealtimeMonitor(FakeScanner())
            self.assertEqual(mon.backend, "polling")
            self.assertEqual(mon.get_stats()["backend"], "polling")

    def test_forced_watchdog_falls_back_when_absent(self):
        with mock.patch.dict(sys.modules, _without_watchdog()):
            mon = RealtimeMonitor(FakeScanner(), backend="watchdog")
            self.assertEqual(mon.backend, "polling")

    def test_watchdog_selected_when_present(self):
        with mock.patch.dict(sys.modules, _fake_watchdog()):
            mon = RealtimeMonitor(FakeScanner())
            self.assertEqual(mon.backend, "watchdog")
            self.assertEqual(mon.get_stats()["backend"], "watchdog")

    def test_invalid_backend_rejected(self):
        with self.assertRaises(ValueError):
            RealtimeMonitor(FakeScanner(), backend="nonsense")


class WatchList(unittest.TestCase):
    def test_add_remove_watch(self):
        with tempfile.TemporaryDirectory() as tmp:
            mon = RealtimeMonitor(FakeScanner(), backend="polling")
            self.assertTrue(mon.add_watch(tmp))
            self.assertFalse(mon.add_watch(os.path.join(tmp, "missing")))
            self.assertEqual(mon.watched_dirs, [os.path.abspath(tmp)])
            self.assertTrue(mon.remove_watch(tmp))
            self.assertFalse(mon.remove_watch(tmp))
            self.assertEqual(mon.watched_dirs, [])


class WatchdogBackend(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeObserver.instances.clear()

    async def test_watchdog_event_drives_scan_and_records_threat(self):
        scanner = FakeScanner(ScanResult.THREAT_FOUND)
        with mock.patch.dict(sys.modules, _fake_watchdog()):
            mon = RealtimeMonitor(scanner)
            self.assertEqual(mon.backend, "watchdog")
            with tempfile.TemporaryDirectory() as tmp:
                self.assertTrue(mon.add_watch(tmp))
                await mon.start()
                self.assertEqual(len(FakeObserver.instances), 1)
                obs = FakeObserver.instances[0]
                self.assertTrue(obs.started)
                self.assertEqual(len(obs.scheduled), 1)
                handler = obs.scheduled[0]["handler"]
                target = os.path.join(tmp, "evil.exe")
                with open(target, "wb") as f:
                    f.write(b"x")
                handler.on_created(FakeEvent(target))
                for _ in range(100):
                    if mon.get_events():
                        break
                    await asyncio.sleep(0.02)
                self.assertIn(target, scanner.scanned)
                events = mon.get_events()
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0].file_path, target)
                self.assertEqual(events[0].scan_result.result, ScanResult.THREAT_FOUND)
                self.assertEqual(mon.get_stats()["threat_events"], 1)
                mon.stop()
                self.assertTrue(obs.stopped)
                self.assertTrue(obs.joined)

    async def test_clean_event_not_recorded(self):
        scanner = FakeScanner(ScanResult.CLEAN)
        with mock.patch.dict(sys.modules, _fake_watchdog()):
            mon = RealtimeMonitor(scanner)
            with tempfile.TemporaryDirectory() as tmp:
                mon.add_watch(tmp)
                await mon.start()
                obs = FakeObserver.instances[0]
                handler = obs.scheduled[0]["handler"]
                target = os.path.join(tmp, "safe.txt")
                with open(target, "wb") as f:
                    f.write(b"x")
                handler.on_modified(FakeEvent(target))
                for _ in range(100):
                    if target in scanner.scanned:
                        break
                    await asyncio.sleep(0.02)
                self.assertIn(target, scanner.scanned)
                self.assertEqual(mon.get_events(), [])
                mon.stop()

    async def test_watchdog_start_failure_falls_back_to_polling(self):
        scanner = FakeScanner(ScanResult.CLEAN)
        with mock.patch.dict(sys.modules, _fake_watchdog(FailingObserver)):
            mon = RealtimeMonitor(scanner, poll_interval=0.05)
            self.assertEqual(mon.backend, "watchdog")
            with tempfile.TemporaryDirectory() as tmp:
                mon.add_watch(tmp)
                await mon.start()
                self.assertEqual(mon.backend, "polling")
                self.assertIsNotNone(mon._task)
                mon.stop()


class PollingBackend(unittest.IsolatedAsyncioTestCase):
    async def test_polling_detects_new_file(self):
        scanner = FakeScanner(ScanResult.THREAT_FOUND)
        mon = RealtimeMonitor(scanner, poll_interval=0.05, backend="polling")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(mon.add_watch(tmp))
            await mon.start()
            self.assertIsNotNone(mon._task)
            target = os.path.join(tmp, "new.exe")
            with open(target, "wb") as f:
                f.write(b"payload")
            for _ in range(150):
                if mon.get_events():
                    break
                await asyncio.sleep(0.02)
            self.assertIn(target, scanner.scanned)
            self.assertEqual(mon.get_events()[0].file_path, target)
            mon.stop()
            self.assertEqual(mon.backend, "polling")

    async def test_stop_cancels_task(self):
        mon = RealtimeMonitor(FakeScanner(), poll_interval=0.05, backend="polling")
        await mon.start()
        task = mon._task
        self.assertIsNotNone(task)
        self.assertFalse(task.done())
        mon.stop()
        self.assertIsNone(mon._task)
        await asyncio.sleep(0)
        self.assertTrue(task.cancelled() or task.done())
        self.assertFalse(mon.is_running)


class ThreatCallback(unittest.TestCase):
    def test_callback_invoked_on_recorded_event(self):
        mon = RealtimeMonitor(FakeScanner(), backend="polling")
        seen = []
        mon.set_threat_callback(seen.append)
        ev = MonitorEvent(event_type="created", file_path="/x", timestamp=1.0)
        mon._record_event(ev)
        self.assertEqual(seen, [ev])


if __name__ == "__main__":
    unittest.main()
