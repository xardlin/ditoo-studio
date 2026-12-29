# Historical Audit & Improvement Plan — Ditoo Studio (`v1.4.0` → `v1.4.1`)

> **Date:** 2026-12-24 (read-only audit; all planned phases subsequently marked `[x]` completed).
> **Scope:** `ditoo-studio/`, `tools/build_ditoo_desktop.py`, `tools/publish_ditoo_release.py`, `tools/ditoo_feedback_bot.py`, `tools/ditoo_bugs.py`.
> **Assumed load:** 1 Windows 10/11 desktop user, 1 local Starlette server (`127.0.0.1:18787`), 1 BLE speaker (`DitooPro-Light`), 1 HA OS Telegram bot (`@Divolesyabot`) + 1 SMB CLI writer (`ditoo_bugs.py`).
> **Note:** Normalized from Russian to concise English for token economy; exact Russian UI/error strings preserved in quotes.

## 1. Incident & Baseline (v1.4.0)

- **Active incident:** `DitooStudio-Setup-v1.4.0.exe` failed with `"Отказано в доступе по пути ...\.ditoo_stage_59039f2c"`, and the WinForms subtitle rendered `"Bratz  Sailor Moon"` (missing `&` due to mnemonic parsing).
- **Verified baseline checks:**
  - `pytest tests/test_ditoo_studio.py -v` → exit `0` (`8 passed in 0.86s`).
  - `icacls "%LOCALAPPDATA%\Programs"` → `F` permission; `EnableControlledFolderAccess: 0`, `MsMpEng` active.
  - `runtime_py312\Lib\EXTERNALLY-MANAGED` present → `uv pip install --dry-run` failed with exit `2`; passed with `--break-system-packages` (exit `0`).
  - Python 3.12 `ipaddress`: `::ffff:127.0.0.1` (`is_private=True`), `64:ff9b::7f00:1` (`is_global=False` / rejected only with `ip.is_global`).
  - `ponytail-debt`: `0 markers, 0 with no trigger.`

## 2. Findings Summary (`#1–#17`, Historical)

### Must Fix (`#1–#9`)
1. **Setup IO retry & error details** (`installer/Setup.cs:L105,L171-L173`): transient `IOException`/`UnauthorizedAccessException` from AV/indexer on `CreateDirectory`/`Directory.Move` aborted install without retry or phase name. Fixed with bounded retry helper + error log.
2. **Setup rollback gaps** (`installer/Setup.cs:L176-L238`): swallowed `catch {}` on backup restore; fresh installs had no cleanup. Made shortcuts best-effort and surfaced backup path on critical rollback failure.
3. **Build/publish pipeline drift** (`tools/build_ditoo_desktop.py:L78-L102`, `tools/publish_ditoo_release.py:L100-L181`): skipped compiling `Program.cs`, silently skipped missing `UPDATE_FILES`, smoke-tested runtime without `-I`, and `publish_ditoo_release.py` wiped desktop output. Unified shell compilation, strict file checks, `-I` probe, and `--publish-existing`.
4. **OTA pip failure on bundled CPython 3.12** (`bootstrap/updater.py:L226-L240`): missing `--break-system-packages` caused exit `2` on `EXTERNALLY-MANAGED` runtime; `SubprocessError`/`OSError` unhandled. Fixed both branches.
5. **Non-atomic version swap & rollback sequence** (`bootstrap/updater.py:L325-L327,L384`): partial `rmtree(..., ignore_errors=True)` + artificial `seq - 1`. Added rename-to-`.old` retry and split `previous_release_sequence` from `max_seen_sequence`.
6. **30s hang when `launcher.py` already running** (`desktop/Program.cs:L328-L358`, `bootstrap/launcher.py:L76-L81`): deleted `runtime.json` before probing live server; ignored `_launcherProc.HasExited`. Fixed with live `/api/health` attach + early exit check.
7. **Uninstall ownership & premature deregistration** (`installer/Uninstall.cs:L50-L58,L103-L159`): name-based fallback could strip another copy's shortcuts/Run/Uninstall keys; ran `--exit` before ownership check. Required `.ditoo_install_marker`, verified ownership first, and gated shared deregistration on `matchesReg`.
8. **Recovery/launch scripts ignored `runtime\python.exe`** (`repair.bat`, `start.bat`, `update.bat`, `autostart-enable.bat`, `bootstrap/start-*.vbs`): prioritized `.venv` -> `python`. Updated to `runtime\python.exe` -> `.venv` -> `python`.
9. **SMB lost-update race on `tickets.json`** (`tools/ditoo_bugs.py`, `tools/ditoo_feedback_bot.py`): dual writers used fixed `.tmp` without cross-process locking. Migrated to per-ticket `tickets/<id>.json` with unique `.tmp.<pid>.<rand>`.

### Should Fix (`#10–#16`)
10. **Inconsistent CSRF & unbounded upload read** (`server.py:L534-L718,L652,L814-L820`): enabled `require_csrf=True` on all 18 mutating routes, chunked 8 MB upload limit (`413`), and `ip.is_global` NAT64 check.
11. **5s empty-playlist BLE spam, waiter leak & `BleakError` 500** (`server.py:L233-L245`, `ble_manager.py:L162,L265-L277`): moved interval check ahead of `if not ids:`, removed waiter in `finally`, mapped `BleakError` -> `503`.
12. **`Program.cs` lifecycle & Run key creation** (`desktop/Program.cs:L114,L382-L413,L502-L515`, `server.py:L386`): safe `--port` parse, `_forceExit || IsDisposed` checks after `await`, `CreateSubKey`/`CreateKeyEx` for autostart.
13. **Blocking `library.add`, import side effect & bad JSON 500** (`server.py:L544-L640,L654,L727,L864`): wrapped `library.add` in `asyncio.to_thread`, lazy `app` via `__getattr__`, added `_json_dict(req)` -> `400`.
14. **Setup UI & preview fingerprint** (`installer/Setup.cs:L283-L287,L344,L360-L366`, `static/app.js:L164`): `UseMnemonic = false` (fix `"Bratz & Sailor Moon"`), re-enable checkboxes on error, fingerprint-based preview update.
15. **Actual-byte ZIP extraction limit & CLI error handling** (`bootstrap/verify_release.py:L142-L152`, `tools/ditoo_bugs.py:L15-L18,L77-L81`): tracked actual extracted bytes in `safe_extract_zip`; caught `JSONDecodeError`/Telegram errors cleanly.
16. **Missing regression tests** (`tests/test_ditoo_studio.py`): added unit/integration coverage alongside each P0/P1 phase.

### Lean (`#17`)
17. Removed unused `installer/DitooStudio.iss`, `MediaItem`, `requirements_hash`, 4 unused `OP_*` constants, old VBS `_create_desktop_shortcut`, and stale `v1.0.0`/`24` placeholders (~138 lines). Kept `ALLOWED_HOSTS`/`DITOO_GAMES`.

## 3. Completed Execution Checklist

- [x] **0.0** Unified build pipeline + `-I` runtime import probe (`tools/build_ditoo_desktop.py`, `tools/publish_ditoo_release.py`).
- [x] **0.1** `Setup.cs` retry/rollback/UI + `Uninstall.cs` ownership/sync cleanup.
- [x] **0.2** `Program.cs` <-> `launcher.py` handshake + `runtime\python.exe` priority in `.bat`/`.vbs`.
- [x] **0.3** `updater.py` `--break-system-packages`, `SubprocessError` handling, `max_seen_sequence`.
- [x] **0.4** Per-ticket `tickets/<id>.json` migration (`local_ditoo_feedback_bot` `v1.0.1`).
- [x] **0.5** Release & verification of `v1.4.1` (`seq=6`).
- [x] **1.1** CSRF on 18 routes, 8 MB upload cap, NAT64 `is_global`, playlist interval, waiter cleanup, `BleakError` -> `503`.
- [x] **1.2** Async `library.add`, lazy `app`, `_json_dict`, preview diff, real byte count in `safe_extract_zip`, `ditoo_bugs.py` error handling.
- [x] **1.3** Regression tests passing offline (`pytest`).
- [x] **2.1** Dead code cleanup (`-138` lines).

## 4. Historical Smart Flagship v5.3 Council Record

*(No `:8045`, `with_scout=False`, `with_auditor=False`, no secrets.)*

| Run | Preset / Focus | Status | Models (`attempted_chain`) | Degraded |
|---|---|---|---|---|
| 1A/1B | `heavy`/`flagship` (broad) | `INCOMPLETE` | `deepseek-v4.1-flash` fallbacks, timeouts | Yes (superseded) |
| 2 | `flagship` (Uninstall/build/bat) | `COMPLETE` | `gpt-6.3-astra`, `kimi-k3`, `deepseek-v4.1-flash` | Partial |
| Retry 1 | `flagship` (`Setup.cs` + `updater.py`) | `COMPLETE` | `gpt-6.3-astra`, `glm-5.4`, `kimi-k3` | No |
| Retry 2 | `flagship` (`server.py` + `verify_release.py` + `ditoo_bugs.py`) | `COMPLETE` | `gpt-6.3-astra`, `glm-5.4`, `kimi-k3` | No |
| Council 3 | `super` (cross-critique of plan) | `COMPLETE` | R1: `gpt-6.1-sol`, `kimi-k3`, `deepseek-v4.1-flash`; R2: `gpt-6.3-astra` | Partial (R1 `glm`) |

- **Accepted:** bounded `Setup.cs` retries, best-effort shortcuts, `Uninstall.cs` ownership ordering, unified `-I` build, `--break-system-packages` + `max_seen_sequence`, per-ticket SMB storage.
- **Rejected (false positives):** `TimeoutError` alias claim (Python 3.12), `refresh_weather` blocking claim (already in `to_thread`), `::ffff:127.0.0.1` bypass claim (`is_private=True`), blanket port-443 block, `Portable.zip` requiring `Setup.exe`, Telegram Bot API URL contract flagged as standalone leak.
- **Not checked in v1.4.0 audit:** `static/style.css`, pixel generator loops inside `themes*.py`, clean Windows VM without system Python, original `.ditoo_stage_59039f2c` stack trace.
