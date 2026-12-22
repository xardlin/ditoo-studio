"""Local web studio server (127.0.0.1:8787) for Divoom Ditoo Pro."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import diagnostics  # noqa: E402
import protocol  # noqa: E402
import themes  # noqa: E402
from ble_manager import DitooBleManager  # noqa: E402
from media_import import MediaLibrary, rgb_to_hex_list  # noqa: E402
from weather_text import (  # noqa: E402
    WEATHER_CACHE_SEC,
    StudioSettings,
    WeatherData,
    fetch_weather_sync,
    hex_to_rgb,
    load_settings,
    render_scrolling_text,
    save_settings,
    scheduled_brightness,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
diagnostics.install_ring_logger()
log = logging.getLogger("ditoo.server")

APP_ROOT = Path(os.environ.get("DITOO_APP_ROOT") or str(BASE_DIR)).resolve()
DATA_DIR = Path(os.environ.get("DITOO_DATA_DIR") or str(APP_ROOT / "data")).resolve()
STATIC_DIR = BASE_DIR / "static"
SETTINGS_PATH = DATA_DIR / "settings.json"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
BOT_USERNAME = "Divolesyabot"
STARTED_AT = time.time()


def _read_version() -> str:
    env_ver = os.environ.get("DITOO_VERSION", "").strip()
    if env_ver:
        return env_ver
    vf = BASE_DIR / "VERSION"
    return vf.read_text(encoding="utf-8").strip() if vf.exists() else "1.0.0"


APP_VERSION = _read_version()
INSTANCE_ID = os.environ.get("DITOO_INSTANCE_ID", "").strip() or secrets.token_hex(6)
CSRF_TOKEN = secrets.token_urlsafe(24)


class StudioController:
    def __init__(self, data_dir: Path = DATA_DIR, enable_ble: bool = True) -> None:
        self.data_dir = data_dir
        self.settings_path = data_dir / "settings.json"
        self.settings: StudioSettings = load_settings(self.settings_path)
        self.library = MediaLibrary(data_dir)
        self.weather = WeatherData(city=self.settings.city)
        self.enable_ble = enable_ble
        self.ble = DitooBleManager(
            preferred_address=self.settings.preferred_address,
            on_connected=self._schedule_restore,
        )
        self.current_preview: list[list[str]] = []
        self.current_delay_ms: int = 200
        self._last_clock_min: int = -1
        self._last_brightness: int = -1
        self._playlist_idx: int = 0
        self._last_playlist_ts: float = 0.0
        self._bg_task: asyncio.Task | None = None
        self._themes_meta: list[dict] = themes.list_themes_meta()

    def _schedule_restore(self) -> None:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.restore_state())
        except RuntimeError:
            pass

    async def start(self) -> None:
        if self.enable_ble:
            self.ble.start()
        self._bg_task = asyncio.create_task(self._scheduler_loop())

    async def stop(self) -> None:
        if self._bg_task:
            self._bg_task.cancel()
            try:
                await self._bg_task
            except asyncio.CancelledError:
                pass
        if self.enable_ble:
            await self.ble.stop()

    async def refresh_weather(self, force: bool = False) -> WeatherData:
        now = time.time()
        if not force and self.weather.ok and now - self.weather.updated_at < WEATHER_CACHE_SEC:
            return self.weather
        w = await asyncio.to_thread(fetch_weather_sync, self.settings.city)
        if w.ok or not self.weather.ok:
            self.weather = w
        if w.ok and w.temp_c is not None and self.ble.connected:
            op, payload = protocol.build_weather(w.temp_c, protocol.wmo_to_divoom_icon(w.code))
            await self.ble.send_command(op, payload)
        return self.weather

    async def restore_state(self) -> None:
        if not self.ble.connected:
            return
        self.settings.preferred_address = self.ble.status.device_address or self.settings.preferred_address
        save_settings(self.settings_path, self.settings)
        br = scheduled_brightness(self.settings)
        await self.ble.send_command(*protocol.build_brightness(br))
        self._last_brightness = br
        await self.refresh_weather(force=False)
        mode = self.settings.active_mode
        if mode == "theme":
            await self.apply_theme(self.settings.active_id)
        elif mode == "clock":
            await self.apply_clock(self.settings.clock_style, force=True)
        elif mode == "weather":
            await self.apply_weather_scene()
        elif mode == "media" and self.settings.active_id:
            await self.apply_media(self.settings.active_id)
        elif mode == "playlist":
            await self._advance_playlist(force=True)
        elif mode == "off":
            await self.ble.send_command(*protocol.build_screen_off(br))

    async def _push_frames(self, frames: list[tuple[bytes, int]]) -> bool:
        self.current_preview = [rgb_to_hex_list(rgb) for rgb, _ in frames[:16]]
        self.current_delay_ms = frames[0][1] if frames else 200
        if not self.ble.connected:
            return False
        if len(frames) == 1:
            return await self.ble.send_still(frames[0][0])
        anim = protocol.encode_animation_frames(frames)
        return await self.ble.send_animation(anim)

    async def apply_theme(self, theme_id: str) -> bool:
        if theme_id not in themes.THEMES:
            raise ValueError(f"Unknown theme: {theme_id}")
        _, _, fn = themes.THEMES[theme_id]
        frames = fn()
        self.settings.active_mode = "theme"
        self.settings.active_id = theme_id
        save_settings(self.settings_path, self.settings)
        return await self._push_frames(frames)

    async def apply_clock(self, style: str = "pastel", force: bool = False) -> bool:
        now = datetime.now()
        if not force and self.settings.active_mode == "clock" and now.minute == self._last_clock_min:
            return True
        self.settings.active_mode = "clock"
        self.settings.clock_style = style
        self._last_clock_min = now.minute
        save_settings(self.settings_path, self.settings)
        temp = self.weather.temp_c if self.weather.ok else None
        f1 = themes.render_clock_frame(style, temp, self.weather.code, now, blink_colon=True)
        f2 = themes.render_clock_frame(style, temp, self.weather.code, now, blink_colon=False)
        return await self._push_frames([(f1, 500), (f2, 500)])


    async def apply_weather_scene(self) -> bool:
        await self.refresh_weather(force=False)
        frames = themes.render_weather_scene(self.weather.code if self.weather.ok else 0)
        self.settings.active_mode = "weather"
        save_settings(self.settings_path, self.settings)
        return await self._push_frames(frames)

    async def apply_media(self, item_id: str) -> bool:
        anim = self.library.get_anim_bytes(item_id)
        if anim is None:
            raise ValueError("Файл не найден")
        self.settings.active_mode = "media"
        self.settings.active_id = item_id
        save_settings(self.settings_path, self.settings)
        prev = self.library.get_preview(item_id)
        self.current_preview = prev[:24] if prev else []
        self.current_delay_ms = 140
        if not self.ble.connected:
            return False
        return await self.ble.send_animation(anim)

    async def _advance_playlist(self, force: bool = False) -> bool:
        ids = self.library.playlist_ids()
        if not ids:
            theme_ids = list(themes.THEMES.keys())
            tid = theme_ids[self._playlist_idx % len(theme_ids)]
            self._playlist_idx += 1
            self._last_playlist_ts = time.time()
            _, _, fn = themes.THEMES[tid]
            return await self._push_frames(fn())
        now = time.time()
        interval = max(10, int(self.settings.playlist_interval_sec))
        if not force and now - self._last_playlist_ts < interval:
            return True
        item_id = ids[self._playlist_idx % len(ids)]
        self._playlist_idx += 1
        self._last_playlist_ts = now
        anim = self.library.get_anim_bytes(item_id)
        if anim is None:
            return False
        prev = self.library.get_preview(item_id)
        self.current_preview = prev[:24] if prev else []
        if not self.ble.connected:
            return False
        return await self.ble.send_animation(anim)

    async def _scheduler_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(5)
                if not self.ble.connected:
                    continue
                if self.settings.auto_brightness:
                    br = scheduled_brightness(self.settings)
                    if br != self._last_brightness:
                        await self.ble.send_command(*protocol.build_brightness(br))
                        self._last_brightness = br
                if self.settings.active_mode == "clock":
                    await self.apply_clock(self.settings.clock_style, force=False)
                elif self.settings.active_mode == "playlist":
                    await self._advance_playlist(force=False)
                await self.refresh_weather(force=False)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                log.warning("Scheduler error: %s", exc)


def _check_origin(request: Request, require_csrf: bool = False) -> bool:
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host and host not in ("127.0.0.1", "localhost", "testserver"):
        return False
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
            return False
    if require_csrf:
        tok = request.headers.get("x-ditoo-token", "")
        if not secrets.compare_digest(tok, CSRF_TOKEN):
            return False
    return True


def create_app(controller: StudioController | None = None) -> Starlette:
    ctrl = controller or StudioController()
    active_port = int(os.environ.get("DITOO_PORT", str(DEFAULT_PORT)))

    @asynccontextmanager
    async def lifespan(_app: Starlette):
        await ctrl.start()
        try:
            yield
        finally:
            await ctrl.stop()

    async def index(_req: Request):
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        inject = f'<meta name="ditoo-csrf" content="{CSRF_TOKEN}" />'
        html = html.replace("</head>", f"  {inject}\n</head>", 1)
        return HTMLResponse(html)

    async def api_health(_req: Request):
        return JSONResponse({
            "application": "ditoo-studio",
            "version": APP_VERSION,
            "instance_id": INSTANCE_ID,
            "ready": True,
        })

    async def api_diagnostics(_req: Request):
        report = diagnostics.build_diagnostics_report(ctrl, APP_VERSION, STARTED_AT)
        return JSONResponse({"ok": True, "version": APP_VERSION, "bot": BOT_USERNAME, "report": report})

    async def api_update_check(req: Request):
        force = req.query_params.get("force") == "1"
        cache_path = ctrl.data_dir / "update_cache.json"
        info = await asyncio.to_thread(diagnostics.check_latest_release, APP_VERSION, cache_path, diagnostics.GITHUB_REPO, force)
        last_update = {}
        lp = APP_ROOT / "state" / "last_update.json"
        if lp.exists():
            try:
                import json as _j
                last_update = _j.loads(lp.read_text(encoding="utf-8"))
            except Exception:
                pass
        return JSONResponse({**info, "last_update": last_update})

    async def api_update_apply(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        updater_py = APP_ROOT / "bootstrap" / "updater.py"
        if not updater_py.exists():
            return JSONResponse({"error": "Модуль updater.py не найден"}, status_code=500)
        py = APP_ROOT / ".venv" / "Scripts" / "python.exe"
        py_bin = str(py) if py.exists() else sys.executable
        log_dir = APP_ROOT / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_fh = (log_dir / "updater.log").open("ab")
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        subprocess.Popen(
            [py_bin, "-X", "utf8", str(updater_py), "--apply-github", "--wait-pid", str(os.getpid()), "--port", str(active_port)],
            cwd=str(APP_ROOT / "bootstrap"),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            close_fds=True,
            creationflags=flags,
        )

        async def _exit_soon() -> None:
            await asyncio.sleep(0.6)
            await ctrl.stop()
            os._exit(0)

        asyncio.create_task(_exit_soon())
        return JSONResponse({"ok": True, "message": "Обновление запущено, страница перезагрузится…"})

    async def api_status(_req: Request):
        return JSONResponse({
            "version": APP_VERSION,
            "bot": BOT_USERNAME,
            "ble": asdict(ctrl.ble.status),
            "settings": asdict(ctrl.settings),
            "effective_brightness": scheduled_brightness(ctrl.settings),
            "weather": asdict(ctrl.weather),
            "preview": ctrl.current_preview,
            "preview_delay_ms": ctrl.current_delay_ms,
        })

    async def api_themes(_req: Request):
        return JSONResponse({"themes": ctrl._themes_meta})

    async def api_apply_theme(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        body = await req.json()
        try:
            sent = await ctrl.apply_theme(str(body.get("id", "")))
            return JSONResponse({"ok": True, "sent": sent})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_clock(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        body = await req.json()
        style = str(body.get("style", "pastel"))
        if style == "native":
            idx = max(0, min(18, int(body.get("native_index", 0))))
            col = hex_to_rgb(str(body.get("color", "#ff99cc")))
            ctrl.settings.active_mode = "native_clock"
            save_settings(ctrl.settings_path, ctrl.settings)
            sent = await ctrl.ble.send_command(*protocol.build_clock(idx, col, True, True, True, True))
            return JSONResponse({"ok": True, "sent": sent})
        sent = await ctrl.apply_clock(style, force=True)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_weather_scene(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        sent = await ctrl.apply_weather_scene()
        return JSONResponse({"ok": True, "sent": sent, "weather": asdict(ctrl.weather)})

    async def api_text(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        body = await req.json()
        txt = str(body.get("text", "")).strip()
        if not txt:
            return JSONResponse({"error": "Введите текст"}, status_code=400)
        color = hex_to_rgb(str(body.get("color", "#ff99cc")))
        bg = hex_to_rgb(str(body.get("bg", "#140a20")), (20, 10, 32))
        speed_ms = max(45, min(350, int(body.get("speed_ms", 95))))
        frames = render_scrolling_text(txt, color=color, bg=bg, speed_ms=speed_ms)
        ctrl.settings.active_mode = "text"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent = await ctrl._push_frames(frames)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_controls(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        body = await req.json()
        action = str(body.get("action", ""))
        sent = False
        if action == "brightness":
            val = max(0, min(100, int(body.get("value", 70))))
            ctrl.settings.brightness = val
            ctrl.settings.auto_brightness = False
            ctrl._last_brightness = val
            save_settings(ctrl.settings_path, ctrl.settings)
            sent = await ctrl.ble.send_command(*protocol.build_brightness(val))
        elif action == "keyboard":
            kb = {"prev": protocol.KB_PREV, "next": protocol.KB_NEXT, "toggle": protocol.KB_TOGGLE}.get(
                str(body.get("value", "next")), protocol.KB_NEXT
            )
            sent = await ctrl.ble.send_command(*protocol.build_keyboard_light(kb))
        elif action == "nightlight":
            col = hex_to_rgb(str(body.get("color", "#ff9b54")))
            br = max(5, min(100, int(body.get("brightness", 35))))
            sent = await ctrl.ble.send_command(*protocol.build_light(col, br, 0))
        elif action == "visualizer":
            idx = max(0, min(11, int(body.get("index", 0))))
            sent = await ctrl.ble.send_command(*protocol.build_visualizer(idx))
        elif action == "countdown":
            mins = max(0, min(59, int(body.get("minutes", 25))))
            on = bool(body.get("on", True))
            sent = await ctrl.ble.send_command(*protocol.build_countdown(mins, 0, on))
        elif action == "screen_off":
            ctrl.settings.active_mode = "off"
            save_settings(ctrl.settings_path, ctrl.settings)
            sent = await ctrl.ble.send_command(*protocol.build_screen_off(ctrl.settings.brightness))
        elif action == "reconnect":
            await ctrl.ble.trigger_reconnect()
            sent = True
        else:
            return JSONResponse({"error": f"Unknown action: {action}"}, status_code=400)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_settings(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        body = await req.json()
        old_city = ctrl.settings.city
        for key in ("city", "auto_brightness", "day_brightness", "evening_brightness", "night_brightness", "playlist_interval_sec"):
            if key in body:
                setattr(ctrl.settings, key, body[key])
        ctrl.settings.day_brightness = max(5, min(100, int(ctrl.settings.day_brightness)))
        ctrl.settings.evening_brightness = max(5, min(100, int(ctrl.settings.evening_brightness)))
        ctrl.settings.night_brightness = max(5, min(100, int(ctrl.settings.night_brightness)))
        ctrl.settings.playlist_interval_sec = max(10, min(3600, int(ctrl.settings.playlist_interval_sec)))
        save_settings(ctrl.settings_path, ctrl.settings)
        if ctrl.settings.city != old_city:
            await ctrl.refresh_weather(force=True)
        if ctrl.settings.auto_brightness and ctrl.ble.connected:
            br = scheduled_brightness(ctrl.settings)
            await ctrl.ble.send_command(*protocol.build_brightness(br))
            ctrl._last_brightness = br
        return JSONResponse({"ok": True, "settings": asdict(ctrl.settings), "weather": asdict(ctrl.weather)})

    async def api_media_list(_req: Request):
        return JSONResponse({"items": ctrl.library.list()})

    async def api_media_upload(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        form = await req.form()
        upload = form.get("file")
        if upload is None:
            return JSONResponse({"error": "Файл не передан"}, status_code=400)
        raw = await upload.read()
        try:
            entry = ctrl.library.add(raw, getattr(upload, "filename", "upload.gif") or "upload.gif")
            if bool(form.get("play", "1") == "1"):
                await ctrl.apply_media(entry["id"])
            return JSONResponse({"ok": True, "item": entry})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_media_play(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        item_id = req.path_params["item_id"]
        try:
            sent = await ctrl.apply_media(item_id)
            return JSONResponse({"ok": True, "sent": sent})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    async def api_media_toggle(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        item_id = req.path_params["item_id"]
        body = await req.json()
        ok = ctrl.library.set_playlist(item_id, bool(body.get("in_playlist", True)))
        return JSONResponse({"ok": ok}, status_code=200 if ok else 404)

    async def api_media_delete(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        ok = ctrl.library.delete(req.path_params["item_id"])
        return JSONResponse({"ok": ok}, status_code=200 if ok else 404)

    async def api_playlist_start(req: Request):
        if not _check_origin(req):
            return JSONResponse({"error": "Forbidden origin"}, status_code=403)
        ctrl.settings.active_mode = "playlist"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent = await ctrl._advance_playlist(force=True)
        return JSONResponse({"ok": True, "sent": sent})

    routes = [
        Route("/", index),
        Route("/api/health", api_health),
        Route("/api/diagnostics", api_diagnostics),
        Route("/api/update/check", api_update_check),
        Route("/api/update/apply", api_update_apply, methods=["POST"]),
        Route("/api/status", api_status),
        Route("/api/themes", api_themes),
        Route("/api/theme", api_apply_theme, methods=["POST"]),
        Route("/api/clock", api_clock, methods=["POST"]),
        Route("/api/weather", api_weather_scene, methods=["POST"]),
        Route("/api/text", api_text, methods=["POST"]),
        Route("/api/controls", api_controls, methods=["POST"]),
        Route("/api/settings", api_settings, methods=["POST"]),
        Route("/api/media", api_media_list, methods=["GET"]),
        Route("/api/media", api_media_upload, methods=["POST"]),
        Route("/api/media/{item_id}/play", api_media_play, methods=["POST"]),
        Route("/api/media/{item_id}/playlist", api_media_toggle, methods=["POST"]),
        Route("/api/media/{item_id}", api_media_delete, methods=["DELETE"]),
        Route("/api/playlist/start", api_playlist_start, methods=["POST"]),
        Mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static"),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


def _pick_port(preferred: int = DEFAULT_PORT) -> int:
    for port in range(preferred, preferred + 10):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((DEFAULT_HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError("No free localhost port found in 8787..8796")


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("DITOO_PORT", "0")) or _pick_port(DEFAULT_PORT)
    log.info("Ditoo Studio running at http://%s:%d", DEFAULT_HOST, port)
    uvicorn.run(app, host=DEFAULT_HOST, port=port, log_level="warning")
