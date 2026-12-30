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

"""REST API server for the antivirus engine (port 9095).

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import os
from aiohttp import web

from .engine import AntivirusEngine

engine = AntivirusEngine()


async def handle_dashboard(request):
    return web.json_response(engine.get_dashboard())


async def handle_scan_file(request):
    data = await request.json()
    file_path = data.get("path", "")
    if not file_path or not os.path.exists(file_path):
        return web.json_response({"error": "File not found"}, status=404)
    report = engine.scan_file(file_path)
    return web.json_response(report.to_dict())


async def handle_scan_directory(request):
    data = await request.json()
    dir_path = data.get("path", "")
    if not dir_path or not os.path.isdir(dir_path):
        return web.json_response({"error": "Directory not found"}, status=404)
    reports, stats = await engine.scan_directory(dir_path)
    return web.json_response({
        "reports": [r.to_dict() for r in reports],
        "stats": stats.to_dict(),
    })


async def handle_quarantine(request):
    data = await request.json()
    file_path = data.get("path", "")
    report_data = data.get("report", {})
    if not file_path:
        return web.json_response({"error": "No path provided"}, status=400)

    from .scanner import ScanReport, ScanResult
    report = ScanReport(
        file_path=file_path,
        result=ScanResult.THREAT_FOUND,
        threat_name=report_data.get("threat_name", "Unknown"),
        threat_level=report_data.get("threat_level", "medium"),
        detection_method=report_data.get("detection_method", "manual"),
        md5=report_data.get("md5", ""),
        sha256=report_data.get("sha256", ""),
    )
    entry = engine.quarantine_threat(report)
    if entry:
        return web.json_response({"status": "quarantined", "entry": entry.to_dict()})
    return web.json_response({"error": "Failed to quarantine"}, status=500)


async def handle_quarantine_list(request):
    return web.json_response({"entries": engine.get_quarantine_list()})


async def handle_quarantine_restore(request):
    data = await request.json()
    entry_id = data.get("id", "")
    success = engine.restore_quarantined(entry_id)
    return web.json_response({"success": success})


async def handle_quarantine_delete(request):
    data = await request.json()
    entry_id = data.get("id", "")
    success = engine.delete_quarantined(entry_id)
    return web.json_response({"success": success})


async def handle_realtime_start(request):
    await engine.start_realtime()
    return web.json_response({"status": "started"})


async def handle_realtime_stop(request):
    engine.stop_realtime()
    return web.json_response({"status": "stopped"})


async def handle_realtime_add_watch(request):
    data = await request.json()
    dir_path = data.get("path", "")
    success = engine.add_watch(dir_path)
    return web.json_response({"success": success})


async def handle_realtime_remove_watch(request):
    data = await request.json()
    dir_path = data.get("path", "")
    success = engine.remove_watch(dir_path)
    return web.json_response({"success": success})


async def handle_realtime_events(request):
    limit = request.query.get("limit", 50)
    events = engine.get_realtime_events(int(limit))
    return web.json_response({"events": events})


async def handle_watched_dirs(request):
    return web.json_response({"dirs": engine.get_watched_dirs()})


# Token auth + destructive-endpoint guard.
# Previously every route — including quarantine restore/delete and realtime
# start/stop — was callable with zero authn/authz. Now:
#   * when UMEROS_AV_API_TOKEN is set, ALL routes require "Bearer <token>";
#   * destructive endpoints require the token unconditionally — with no
#     configured token they answer 403 (fail-closed), keeping the read-only
#     dashboard/scan surface usable on 127.0.0.1.
_DESTRUCTIVE = {
    "/api/quarantine/delete",
    "/api/quarantine/restore",
    "/api/realtime/start",
    "/api/realtime/stop",
}

# Zero-trust capability gate (H245): destructive AV ops (quarantine
# delete/restore, realtime start/stop) additionally require CAP_FS_ADMIN.
# Fail-closed when a CapabilityManager is wired; permissive-with-warning
# otherwise, so the loopback-only default keeps working un-wired.
try:
    from core.capability_gate import gate, CAP_FS_ADMIN
except Exception:  # pragma: no cover - standalone fallback
    import sys as _sys
    from pathlib import Path as _Path
    _proj = str(_Path(__file__).resolve().parents[2])
    if _proj not in _sys.path:
        _sys.path.insert(0, _proj)
    from core.capability_gate import gate, CAP_FS_ADMIN


@web.middleware
async def _auth_middleware(request, handler):
    expected = os.environ.get("UMEROS_AV_API_TOKEN", "")
    supplied = request.headers.get("Authorization", "")
    if expected:
        if supplied != f"Bearer {expected}":
            return web.json_response({"error": "unauthorized"}, status=401)
    elif request.path in _DESTRUCTIVE:
        return web.json_response(
            {"error": "destructive endpoint requires UMEROS_AV_API_TOKEN"},
            status=403,
        )
    # Defense-in-depth: destructive endpoints also require CAP_FS_ADMIN.
    if request.path in _DESTRUCTIVE:
        try:
            gate.require(CAP_FS_ADMIN)
        except PermissionError:
            return web.json_response(
                {"error": "forbidden: missing fs.admin capability"},
                status=403,
            )
    return await handler(request)


def create_app():
    # The auth middleware MUST be attached to the app here. It was previously
    # defined but never wired, and create_app returned None — the route
    # registrations were unreachable dead code inside the middleware body.
    app = web.Application(middlewares=[_auth_middleware])

    app.router.add_get("/api/dashboard", handle_dashboard)
    app.router.add_post("/api/scan/file", handle_scan_file)
    app.router.add_post("/api/scan/directory", handle_scan_directory)
    app.router.add_post("/api/quarantine", handle_quarantine)
    app.router.add_get("/api/quarantine/list", handle_quarantine_list)
    app.router.add_post("/api/quarantine/restore", handle_quarantine_restore)
    app.router.add_post("/api/quarantine/delete", handle_quarantine_delete)
    app.router.add_post("/api/realtime/start", handle_realtime_start)
    app.router.add_post("/api/realtime/stop", handle_realtime_stop)
    app.router.add_post("/api/realtime/watch", handle_realtime_add_watch)
    app.router.add_post("/api/realtime/unwatch", handle_realtime_remove_watch)
    app.router.add_get("/api/realtime/events", handle_realtime_events)
    app.router.add_get("/api/realtime/watched", handle_watched_dirs)
    return app


def main():
    app = create_app()
    web.run_app(app, host="127.0.0.1", port=9095)


if __name__ == "__main__":
    main()
