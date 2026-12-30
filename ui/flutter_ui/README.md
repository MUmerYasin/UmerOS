# UmerOS Flutter UI

Desktop shell, apps, and HCI widgets for **UmerOS** (`F:\Pension Person Details\UmerOS\ui\flutter_ui`).

All backend/kernel logic lives in **Python** at the repository root; this package contains the **Flutter/Dart** GUI only.

## Quick Start

```powershell
cd ui/flutter_ui
flutter pub get
flutter test
flutter analyze
flutter run -d windows
```

## Architecture

- `lib/main.dart` — Entry point, `PrefsService.init()`, `MultiProvider`, Material 3 light/dark themes (`flex_color_scheme` + `Inter`).
- `lib/context_menu.dart` — Adaptive right-click context menu system (re-exports `ClipboardManager`).
- `lib/services/` — `BackupService` (`python -m backup.cli` via dynamic root resolution) and `ClipboardManager`.
- `lib/src/core/`
  - `app_registry.dart` — Single source of truth for all desktop apps (unique IDs and unique plain-language titles).
  - `app_state.dart` — Window manager, snapping, virtual workspaces, overlays, and persistence.
  - `desktop_shell.dart` — Top `_MenuBar`, desktop grid, window stack, Spotlight, Control Center, notifications, and overlays.
  - `start_menu.dart` — Windows-style start menu wired to search reset, Settings, and Power & Performance.
  - `theme_provider.dart` — Theme mode, color scheme, wallpaper presets, and UI scale.
- `lib/src/services/` — Unified HTTP clients (`package:http`), preferences, telemetry, and live task controller:
  - `ai_service.dart` — HTTP + SSE streaming client (`UMEROS_AI_URL`, default `http://127.0.0.1:8421`)
  - `cloud_service.dart` — Cloud Control HTTP client (`UMEROS_CLOUD_URL`, default `http://127.0.0.1:8422/`, `UMEROS_CLOUD_API_TOKEN`)
  - `quantum_service.dart` — Quantum backend HTTP client (`UMEROS_QUANTUM_URL`, default `http://localhost:8420`)
  - `live_task_controller.dart` — Shared `ChangeNotifier` feeding `LiveViewCapsule` in the top bar
  - `frame_telemetry.dart` — Frame render latency tracker (used by `KernelManagerApp`)
  - `service_result.dart` — Live vs. simulated honesty contract wrapper
  - `kvm_service.dart` — Local Dart state model for `virt/kvm`
- `lib/src/widgets/` — Reusable components (`dock.dart`, `draggable_window.dart`, `live_view_capsule.dart`, `auto_adjust_box.dart`, `accessible_widgets.dart`, `atomic_card.dart`, `atomic_cards/system_vitals_card.dart`, `responsive_container.dart`, `data_source_badge.dart`, `bloch_sphere_3d.dart`, `circuit_builder.dart`).
- `lib/src/apps/` — Desktop applications and subsystem overview panels.

## Environment Overrides (`--dart-define`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `UMEROS_AI_URL` | `http://127.0.0.1:8421` | UmerOS AI FastAPI server base URL |
| `UMEROS_CLOUD_URL` | `http://127.0.0.1:8422/` | UmerOS Cloud Control API base URL |
| `UMEROS_CLOUD_API_TOKEN` | _(empty)_ | Optional `X-UmerOS-Token` header for Cloud API |
| `UMEROS_QUANTUM_URL` | `http://localhost:8420` | UmerOS Quantum backend base URL |
| `UMEROS_ROOT` | _(auto-detected)_ | Repo root override for `BackupService` |
| `UMEROS_PYTHON` | `python` | Python executable for `BackupService` |

## Known Notes

- **Flutter 3.47+ / 3.50 `material_ui` deprecation:** `flutter analyze` currently reports `info` diagnostics recommending migration from `package:flutter/material.dart` to `package:material_ui/material_ui.dart`. Keep `package:flutter/material.dart` until `flex_color_scheme`, `google_fonts`, and the rest of the dependency tree migrate cleanly.
- **Unimplemented controls:** Placeholder buttons in subsystem overview panels are intentionally disabled (`onPressed: null` / `isEnabled: false`) rather than presenting no-op clicks or simulated success.
- **Large modules:** `lib/context_menu.dart` and `lib/src/core/desktop_shell.dart` are tracked as future modularization candidates.
