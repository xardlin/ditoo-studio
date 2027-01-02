"""Local web studio server (127.0.0.1:18787) for Divoom Ditoo Pro."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
import logging
import math
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from bleak.exc import BleakError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import diagnostics  # noqa: E402
import discover  # noqa: E402
import discover_providers  # noqa: E402
import net_guard  # noqa: E402
import notifications  # noqa: E402
import now_playing  # noqa: E402
import protocol  # noqa: E402
import scenes  # noqa: E402
import themes  # noqa: E402
from ble_manager import DitooBleManager  # noqa: E402
from media_import import MediaLibrary, _encode_within_ble_budget, preview_upload_to_16x16, rgb_to_hex_list  # noqa: E402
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
STATE_ROOT = Path(os.environ.get("DITOO_STATE_ROOT") or str(APP_ROOT)).resolve()
DATA_DIR = Path(os.environ.get("DITOO_DATA_DIR") or str(STATE_ROOT / "data")).resolve()
STATIC_DIR = BASE_DIR / "static"
SETTINGS_PATH = DATA_DIR / "settings.json"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18787
BOT_USERNAME = "Divolesyabot"
STARTED_AT = time.time()


class _NoCacheStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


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
        self.library = MediaLibrary(data_dir, seed_dir=BASE_DIR / "assets" / "gifs")
        self.dates = scenes.SpecialDatesStore(data_dir)
        self.now_playing = now_playing.NowPlayingMonitor()
        self.notifications = notifications.NotificationsMonitor()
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
        self._fav_mix_idx: int = 0
        self._last_playlist_ts: float = 0.0
        self._restore_fail_count: int = 0
        self._mix_paused: bool = False
        self._last_time_slot: str = ""
        self._last_special_greeting_day: str = ""
        self._np_active: bool = False
        self._np_track: now_playing.NowPlayingTrack | None = None
        self._np_last_key: str = ""
        self._np_suppressed_key: str = ""
        self._np_paused_at: float = 0.0
        self._np_saved_mode: str = ""
        self._np_saved_id: str = ""
        self._np_saved_clock_style: str = ""
        self._alert_until: float = 0.0
        self._alert_saved_mode: str = ""
        self._alert_saved_id: str = ""
        self._alert_saved_clock_style: str = ""
        self._alert_saved_np: bool = False
        self._alert_saved_mode_gen: int = 0
        self._last_native_clock: tuple[int, tuple[int, int, int]] = (0, (255, 153, 204))
        self._last_scoreboard_colors: tuple[tuple[int, int, int], tuple[int, int, int]] = (
            (255, 110, 175),
            (95, 225, 255),
        )
        self._last_custom_frames: dict[str, list[tuple[bytes, int]]] = {}
        self._updating: bool = False
        self._bg_task: asyncio.Task | None = None
        self._restore_task: asyncio.Task | None = None
        self._restore_gen: int = 0
        self._mode_gen: int = 0
        self._stopping: bool = False
        self._media_lock = asyncio.Lock()
        self._themes_meta: list[dict] = themes.list_themes_meta()

    def _reset_restore_breaker(self) -> None:
        self._restore_fail_count = 0
        self._mix_paused = False

    def _suppress_now_playing_on_manual(self) -> None:
        self._mode_gen += 1
        if self._np_active and self._np_track:
            self._np_suppressed_key = self._np_track.track_key
            self._np_active = False
            self._np_paused_at = 0.0
        self._alert_until = 0.0

    async def _enter_manual_mode(self, mode: str = "keep", item_id: str = "", *, save: bool = True, wake: bool = True) -> None:
        """Centralized transition for manual/hardware modes so scheduler & NP won't clobber them."""
        self._suppress_now_playing_on_manual()
        if wake:
            await self._ensure_screen_awake()
        self.settings.active_mode = mode
        if item_id or mode in ("keep", "clock", "weather", "text", "paint", "cloud", "custom_channel", "native_clock", "scoreboard"):
            self.settings.active_id = item_id
        if save:
            save_settings(self.settings_path, self.settings)

    def _schedule_restore(self) -> None:
        if self._stopping:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._restore_gen += 1
        my_gen = self._restore_gen
        prev = self._restore_task
        if prev is not None and not prev.done():
            prev.cancel()

        async def _run_restore() -> None:
            if prev is not None and not prev.done():
                try:
                    await prev
                except asyncio.CancelledError:
                    if self._stopping or my_gen != self._restore_gen:
                        raise
                except Exception:
                    pass
            if not self._stopping and my_gen == self._restore_gen:
                await self.restore_state()

        self._restore_task = loop.create_task(_run_restore())

    async def start(self) -> None:
        self._stopping = False
        if self.enable_ble:
            self.ble.start()
        self._bg_task = asyncio.create_task(self._scheduler_loop())

    async def stop(self) -> None:
        self._stopping = True
        if self._restore_task:
            self._restore_task.cancel()
            try:
                await self._restore_task
            except asyncio.CancelledError:
                pass
            self._restore_task = None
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
        if w.ok and w.temp_c is not None and self.ble.connected and self.settings.active_mode != "off":
            op, payload = protocol.build_weather(w.temp_c, protocol.wmo_to_divoom_icon(w.code))
            await self.ble.send_command(op, payload)
        return self.weather

    async def restore_state(self) -> None:
        if not self.ble.connected:
            return
        new_addr = self.ble.status.device_address or self.settings.preferred_address
        if new_addr != self.settings.preferred_address:
            self.settings.preferred_address = new_addr
            save_settings(self.settings_path, self.settings)
        mode = self.settings.active_mode
        saved_id = self.settings.active_id
        my_mode_gen = self._mode_gen
        if mode == "off":
            await self.apply_screen_off()
            return
        br = scheduled_brightness(self.settings)
        if await self.ble.send_command(*protocol.build_brightness(br)):
            self._last_brightness = br
        if self._np_active:
            # Force _tick_now_playing to re-render the current track on reconnect.
            self._np_last_key = ""
            return
        await self.refresh_weather(force=False)
        if my_mode_gen != self._mode_gen:
            return
        if mode in ("theme", "theme_mix", "favorites_mix", "media", "playlist", "weather"):
            if self._restore_fail_count >= 2:
                self._mix_paused = True
                log.warning(
                    "Restore skipped for mode=%s after %d consecutive failures; waiting for user action",
                    mode,
                    self._restore_fail_count,
                )
                return
            await asyncio.sleep(0.35)
            if my_mode_gen != self._mode_gen or not self.ble.connected:
                return
            if mode == "theme":
                ok = await self.apply_theme(saved_id)
            elif mode == "weather":
                ok = await self.apply_weather_scene()
            elif mode == "media":
                ok = await self.apply_media(saved_id) if saved_id else True
            elif mode == "playlist":
                ok = await self._advance_playlist(force=True)
            elif mode == "favorites_mix":
                ok, _ = await self._advance_favorites_mix(force=True)
            else:
                ok = await self._advance_theme_mix(force=True)
            if ok:
                self._reset_restore_breaker()
            elif getattr(self.ble, "_last_anim_superseded", False):
                log.info("Restore for mode=%s superseded by a newer upload", mode)
                return
            else:
                self._restore_fail_count += 1
                if mode in ("theme_mix", "favorites_mix", "playlist") or self._restore_fail_count >= 2:
                    self._mix_paused = True
                log.warning(
                    "Restore failed for mode=%s (fail_count=%d, mix_paused=%s)",
                    mode,
                    self._restore_fail_count,
                    self._mix_paused,
                )
        elif mode == "clock":
            await self.apply_clock(self.settings.clock_style, force=True)
        elif mode == "cloud":
            await self.ble.send_command(*protocol.build_cloud_channel())
        elif mode == "custom_channel":
            await self.ble.send_command(*protocol.build_custom_channel())
        elif mode == "slot":
            try:
                slot = max(0, min(2, int(self.settings.active_id or 0)))
            except ValueError:
                slot = 0
            for cmd_op, payload in protocol.build_show_slot(slot):
                await self.ble.send_command(cmd_op, payload)
        elif mode == "vj":
            try:
                idx = max(0, min(15, int(self.settings.active_id or 0)))
            except ValueError:
                idx = 0
            await self.ble.send_command(*protocol.build_vj(idx))
        elif mode == "keep":
            return

    async def _ensure_screen_awake(self) -> None:
        if self._last_brightness == 0 and self.ble.connected:
            br = scheduled_brightness(self.settings)
            if await self.ble.send_command(*protocol.build_brightness(br)):
                self._last_brightness = br

    def _exit_screen_off_if_needed(self) -> None:
        if self.settings.active_mode == "off":
            self.settings.active_mode = "keep"
            save_settings(self.settings_path, self.settings)

    async def apply_screen_off(self) -> bool:
        """Blank the Ditoo Pro matrix with an all-black frame + hardware brightness 0."""
        self.current_preview = [["#000000"] * 256]
        self.current_delay_ms = 200
        if not self.ble.connected:
            return False
        sent_still = await self.ble.send_still(bytes(768))
        sent_br = await self.ble.send_command(*protocol.build_screen_off())
        if sent_br:
            self._last_brightness = 0
        return bool(sent_still or sent_br)

    async def restore_after_screen_off(self) -> bool:
        """Turn the display back on, restoring the mode/item active before screen_off."""
        mode = (self.settings.pre_off_mode or "").strip()
        tid = (self.settings.pre_off_id or "").strip()
        if mode in ("", "off", "keep", "text", "paint"):
            if tid and tid in themes.THEMES:
                mode = "theme"
            else:
                mode = "clock"
                tid = self.settings.clock_style
        self.settings.active_mode = mode
        self.settings.active_id = tid
        save_settings(self.settings_path, self.settings)
        self._reset_restore_breaker()
        br = scheduled_brightness(self.settings)
        if self.ble.connected:
            if await self.ble.send_command(*protocol.build_brightness(br)):
                self._last_brightness = br
            await asyncio.sleep(0.15)
        if mode == "theme" and tid in themes.THEMES:
            return await self.apply_theme(tid)
        if mode == "media" and tid:
            return await self.apply_media(tid)
        if mode == "weather":
            return await self.apply_weather_scene()
        if mode == "playlist":
            return await self._advance_playlist(force=True)
        if mode == "favorites_mix":
            ok, _ = await self._advance_favorites_mix(force=True)
            return ok
        if mode == "theme_mix":
            return await self._advance_theme_mix(force=True)
        if mode == "cloud":
            return await self.ble.send_command(*protocol.build_cloud_channel()) if self.ble.connected else False
        if mode == "custom_channel":
            return await self.ble.send_command(*protocol.build_custom_channel()) if self.ble.connected else False
        if mode == "slot":
            try:
                slot = max(0, min(2, int(tid or 0)))
            except ValueError:
                slot = 0
            if not self.ble.connected:
                return False
            ok = True
            for cmd_op, payload in protocol.build_show_slot(slot):
                ok = await self.ble.send_command(cmd_op, payload) and ok
            return ok
        if mode == "vj":
            try:
                idx = max(0, min(15, int(tid or 0)))
            except ValueError:
                idx = 0
            return await self.ble.send_command(*protocol.build_vj(idx)) if self.ble.connected else False
        if mode == "native_clock":
            return await self.ble.send_command(*protocol.build_clock(0, (255, 153, 204), True, True, True, True)) if self.ble.connected else False
        return await self.apply_clock(self.settings.clock_style, force=True)

    async def _push_frames(self, frames: list[tuple[bytes, int]]) -> bool:
        self.current_preview = [rgb_to_hex_list(rgb) for rgb, _ in frames[:16]]
        self.current_delay_ms = frames[0][1] if frames else 200
        if not self.ble.connected:
            return False
        await self._ensure_screen_awake()
        if len(frames) == 1:
            return await self.ble.send_still(frames[0][0])
        anim = protocol.encode_animation_frames(frames)
        return await self.ble.send_animation(anim)

    async def apply_theme(self, theme_id: str) -> bool:
        if theme_id not in themes.THEMES:
            raise ValueError(f"Unknown theme: {theme_id}")
        self._suppress_now_playing_on_manual()
        _, _, fn = themes.THEMES[theme_id]
        frames = fn()
        self.settings.active_mode = "theme"
        self.settings.active_id = theme_id
        save_settings(self.settings_path, self.settings)
        sent = await self._push_frames(frames)
        if sent:
            self._reset_restore_breaker()
        return sent

    async def apply_clock(self, style: str = "pastel", force: bool = False) -> bool:
        now = datetime.now()
        if not force and self.settings.active_mode == "clock" and now.minute == self._last_clock_min:
            return True
        self._suppress_now_playing_on_manual()
        self.settings.active_mode = "clock"
        self.settings.clock_style = style
        self._last_clock_min = now.minute
        save_settings(self.settings_path, self.settings)
        temp = self.weather.temp_c if self.weather.ok else None
        f1 = themes.render_clock_frame(style, temp, self.weather.code, now, blink_colon=True)
        f2 = themes.render_clock_frame(style, temp, self.weather.code, now, blink_colon=False)
        sent = await self._push_frames([(f1, 500), (f2, 500)])
        if sent:
            self._reset_restore_breaker()
        return sent


    async def apply_weather_scene(self) -> bool:
        self._suppress_now_playing_on_manual()
        await self.refresh_weather(force=False)
        frames = themes.render_weather_scene(self.weather.code if self.weather.ok else 0)
        self.settings.active_mode = "weather"
        save_settings(self.settings_path, self.settings)
        sent = await self._push_frames(frames)
        if sent:
            self._reset_restore_breaker()
        return sent

    async def apply_media(self, item_id: str) -> bool:
        anim = self.library.get_anim_bytes(item_id)
        if anim is None:
            raise ValueError("Файл не найден")
        self._suppress_now_playing_on_manual()
        my_mode_gen = self._mode_gen
        prev_mode, prev_id = self.settings.active_mode, self.settings.active_id
        self.settings.active_mode = "media"
        self.settings.active_id = item_id
        save_settings(self.settings_path, self.settings)
        prev = self.library.get_preview(item_id)
        item_meta = self.library.get_item_meta(item_id) or {}
        self.current_preview = prev[:24] if prev else []
        self.current_delay_ms = max(40, int(item_meta.get("avg_ms") or 140))
        if not self.ble.connected:
            return False
        prev_br = self._last_brightness
        await self._ensure_screen_awake()
        sent = await self.ble.send_animation(anim)
        if sent:
            self._reset_restore_breaker()
        elif my_mode_gen == self._mode_gen and not getattr(self.ble, "_last_anim_superseded", False):
            self.settings.active_mode = prev_mode
            self.settings.active_id = prev_id
            save_settings(self.settings_path, self.settings)
            if (prev_mode == "off" or prev_br == 0) and self.ble.connected:
                await self.apply_screen_off()
        return sent

    async def _advance_playlist(self, force: bool = False) -> bool:
        now = time.time()
        interval = max(10, int(self.settings.playlist_interval_sec))
        if not force and now - self._last_playlist_ts < interval:
            return True
        ids = self.library.playlist_ids()
        if not ids:
            theme_ids = list(themes.THEMES.keys())
            tid = theme_ids[self._playlist_idx % len(theme_ids)]
            self._playlist_idx += 1
            self._last_playlist_ts = now
            _, _, fn = themes.THEMES[tid]
            return await self._push_frames(fn())
        item_id = ids[self._playlist_idx % len(ids)]
        self._playlist_idx += 1
        self._last_playlist_ts = now
        anim = self.library.get_anim_bytes(item_id)
        if anim is None:
            return False
        prev = self.library.get_preview(item_id)
        item_meta = self.library.get_item_meta(item_id) or {}
        self.current_preview = prev[:24] if prev else []
        self.current_delay_ms = max(40, int(item_meta.get("avg_ms") or 140))
        if not self.ble.connected:
            return False
        await self._ensure_screen_awake()
        return await self.ble.send_animation(anim)

    async def _advance_theme_mix(self, force: bool = False) -> bool:
        now = time.time()
        interval = max(10, int(self.settings.playlist_interval_sec))
        if not force and now - self._last_playlist_ts < interval:
            return True
        theme_ids = list(themes.THEMES.keys())
        tid = theme_ids[self._playlist_idx % len(theme_ids)]
        self._playlist_idx += 1
        self._last_playlist_ts = now
        self.settings.active_id = tid
        _, _, fn = themes.THEMES[tid]
        return await self._push_frames(fn())

    async def _advance_favorites_mix(self, force: bool = False) -> tuple[bool, bool]:
        now = time.time()
        interval = max(10, int(self.settings.playlist_interval_sec))
        favs = [tid for tid in self.settings.favorite_themes if tid in themes.THEMES]
        used_favorites = bool(favs)
        if not force and now - self._last_playlist_ts < interval:
            return True, used_favorites
        pool = favs if used_favorites else list(themes.THEMES.keys())
        if not pool:
            return False, False
        tid = pool[self._fav_mix_idx % len(pool)]
        self._fav_mix_idx += 1
        self._last_playlist_ts = now
        self.settings.active_id = tid
        _, _, fn = themes.THEMES[tid]
        sent = await self._push_frames(fn())
        return sent, used_favorites

    async def _apply_scene_slot(self, slot: str) -> None:
        if self._np_active or self.settings.active_mode == "off":
            return
        if slot == "morning" and self.settings.special_dates_enabled:
            today_iso = date.today().isoformat()
            special = self.dates.get_for_today()
            if special and today_iso != self._last_special_greeting_day:
                self._last_special_greeting_day = today_iso
                sp_tid = str(special.get("theme_id", "")).strip()
                greeting = str(special.get("greeting", "")).strip()
                if sp_tid and sp_tid in themes.THEMES:
                    await self.apply_theme(sp_tid)
                    return
                if greeting:
                    frames = render_scrolling_text(greeting, color=(255, 196, 224), bg=(20, 10, 32), speed_ms=95)
                    await self._push_frames(frames)
                    return
        mode = getattr(self.settings, f"{slot}_mode", "clock")
        tid = getattr(self.settings, f"{slot}_theme_id", "")
        if mode == "clock":
            await self.apply_clock(self.settings.clock_style, force=True)
        elif mode == "weather":
            await self.apply_weather_scene()
        elif mode == "theme":
            if tid in themes.THEMES:
                await self.apply_theme(tid)
        elif mode == "favorites_mix":
            self.settings.active_mode = "favorites_mix"
            save_settings(self.settings_path, self.settings)
            sent, _ = await self._advance_favorites_mix(force=True)
            if sent:
                self._reset_restore_breaker()
        elif mode == "theme_mix":
            self.settings.active_mode = "theme_mix"
            save_settings(self.settings_path, self.settings)
            sent = await self._advance_theme_mix(force=True)
            if sent:
                self._reset_restore_breaker()
        elif mode == "off":
            if self.settings.active_mode != "off":
                self.settings.pre_off_mode = self.settings.active_mode
                self.settings.pre_off_id = self.settings.active_id
            self.settings.active_mode = "off"
            save_settings(self.settings_path, self.settings)
            await self.apply_screen_off()

    async def push_alert(
        self,
        text: str,
        *,
        icon: str = "bell",
        color: tuple[int, int, int] = (255, 190, 225),
        duration_sec: int = 12,
    ) -> bool:
        """Show a temporary 16x16 alert icon + scrolling text and auto-restore afterwards."""
        if not self.ble.connected or self.settings.active_mode == "off":
            return False
        now = time.time()
        if self._alert_until <= now:
            self._alert_saved_mode_gen = self._mode_gen
            self._alert_saved_np = self._np_active
            if self._np_active:
                self._alert_saved_mode = self._np_saved_mode
                self._alert_saved_id = self._np_saved_id
                self._alert_saved_clock_style = self._np_saved_clock_style
            else:
                self._alert_saved_mode = self.settings.active_mode
                self._alert_saved_id = self.settings.active_id
                self._alert_saved_clock_style = self.settings.clock_style
        dur = max(3, min(60, int(duration_sec)))
        self._alert_until = now + dur
        raw_frames = themes.render_alert_frames(text, icon=icon, color=color)
        try:
            anim_bytes, used_frames = _encode_within_ble_budget(raw_frames)
        except ValueError:
            used_frames = raw_frames[:1]
            anim_bytes = protocol.encode_animation_frames(used_frames)
        self.current_preview = [rgb_to_hex_list(rgb) for rgb, _ in used_frames[:16]]
        self.current_delay_ms = used_frames[0][1] if used_frames else 120
        await self._ensure_screen_awake()
        return await self.ble.send_animation(anim_bytes)

    async def _restore_after_alert(self) -> None:
        saved_mode = self._alert_saved_mode
        saved_id = self._alert_saved_id
        saved_clock = self._alert_saved_clock_style
        saved_np = self._alert_saved_np
        saved_gen = self._alert_saved_mode_gen
        self._alert_until = 0.0
        self._alert_saved_np = False
        if not self.ble.connected or self.settings.active_mode == "off" or self._mode_gen != saved_gen:
            return
        if saved_np and self._np_active and self.settings.now_playing_enabled:
            self._np_last_key = ""
            await self._tick_now_playing()
            return
        await self._restore_saved_mode(saved_mode, saved_id, saved_clock)

    async def _restore_saved_mode(self, saved_mode: str, saved_id: str, saved_clock_style: str) -> None:
        if saved_mode == "theme":
            if saved_id in themes.THEMES:
                await self.apply_theme(saved_id)
        elif saved_mode == "favorites_mix":
            self.settings.active_mode = "favorites_mix"
            save_settings(self.settings_path, self.settings)
            await self._advance_favorites_mix(force=True)
        elif saved_mode == "theme_mix":
            self.settings.active_mode = "theme_mix"
            save_settings(self.settings_path, self.settings)
            await self._advance_theme_mix(force=True)
        elif saved_mode == "clock":
            await self.apply_clock(saved_clock_style or self.settings.clock_style, force=True)
        elif saved_mode == "weather":
            await self.apply_weather_scene()
        elif saved_mode == "media":
            if saved_id:
                try:
                    await self.apply_media(saved_id)
                except ValueError:
                    pass
        elif saved_mode == "playlist":
            self.settings.active_mode = "playlist"
            save_settings(self.settings_path, self.settings)
            await self._advance_playlist(force=True)
        elif saved_mode == "cloud":
            await self.ble.send_command(*protocol.build_cloud_channel())
        elif saved_mode == "custom_channel":
            await self.ble.send_command(*protocol.build_custom_channel())
        elif saved_mode == "slot":
            try:
                slot_idx = max(0, min(2, int(saved_id or 0)))
            except ValueError:
                slot_idx = 0
            for cmd_op, payload in protocol.build_show_slot(slot_idx):
                await self.ble.send_command(cmd_op, payload)
        elif saved_mode == "vj":
            try:
                vj_idx = max(0, min(15, int(saved_id or 0)))
            except ValueError:
                vj_idx = 0
            await self.ble.send_command(*protocol.build_vj(vj_idx))
        elif saved_mode == "scoreboard":
            try:
                l_s, r_s = (saved_id or "0:0").split(":", 1)
                left = max(0, min(99, int(l_s)))
                right = max(0, min(99, int(r_s)))
            except (TypeError, ValueError):
                return
            lcol, rcol = self._last_scoreboard_colors
            frame = themes.render_scoreboard_frame(left, right, lcol, rcol)
            await self._push_frames([(frame, 1000)])
        elif saved_mode == "native_clock":
            idx, col = self._last_native_clock
            await self._ensure_screen_awake()
            await self.ble.send_command(*protocol.build_clock(idx, col, True, True, True, True))
        elif saved_mode in ("text", "paint"):
            snap = self._last_custom_frames.get(saved_mode)
            if snap:
                await self._push_frames(snap)

    async def _restore_saved_after_np(self) -> None:
        saved_mode = self._np_saved_mode
        saved_id = self._np_saved_id
        saved_clock_style = self._np_saved_clock_style
        self._np_active = False
        self._np_paused_at = 0.0
        self._np_last_key = ""
        if not self.ble.connected or self.settings.active_mode == "off":
            return
        await self._restore_saved_mode(saved_mode, saved_id, saved_clock_style)

    async def _tick_now_playing(self) -> None:
        if not (self.settings.now_playing_enabled and self.ble.connected and self.now_playing.available):
            return
        if self.settings.active_mode == "off":
            return
        mode_gen = self._mode_gen
        track = await self.now_playing.poll()
        if (
            self._mode_gen != mode_gen
            or self.settings.active_mode == "off"
            or not self.settings.now_playing_enabled
            or not self.ble.connected
        ):
            return
        if track and track.is_playing and track.track_key:
            self._np_paused_at = 0.0
            if track.track_key == self._np_suppressed_key:
                self._np_track = track
                return
            if not self._np_active or track.track_key != self._np_last_key:
                if not self._np_active:
                    self._np_saved_mode = self.settings.active_mode
                    self._np_saved_id = self.settings.active_id
                    self._np_saved_clock_style = self.settings.clock_style
                    self._np_suppressed_key = ""
                frames = now_playing.render_now_playing_frames(
                    track,
                    show_cover=self.settings.now_playing_show_cover,
                    scroll_text=self.settings.now_playing_scroll_text,
                )
                await self._push_frames(frames)
                if (
                    self._mode_gen != mode_gen
                    or self.settings.active_mode == "off"
                    or not self.settings.now_playing_enabled
                ):
                    return
                self._np_active = True
                self._np_last_key = track.track_key
            self._np_track = track
        else:
            self._np_track = track
            if self._np_active:
                if self._np_paused_at == 0.0:
                    self._np_paused_at = time.time()
                elif time.time() - self._np_paused_at >= 20.0:
                    await self._restore_saved_after_np()

    async def _scheduler_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(5)
                if not self.ble.connected:
                    continue
                if self.settings.auto_brightness and self.settings.active_mode != "off":
                    br = scheduled_brightness(self.settings)
                    if br != self._last_brightness:
                        if await self.ble.send_command(*protocol.build_brightness(br)):
                            self._last_brightness = br
                if self._alert_until > 0:
                    if time.time() >= self._alert_until:
                        await self._restore_after_alert()
                    else:
                        continue
                if self.settings.notifications_enabled and self.settings.active_mode != "off":
                    alert = await self.notifications.poll_new()
                    if alert is not None:
                        await self.push_alert(alert.summary_text, icon="bell", duration_sec=10)
                        continue
                if self.settings.now_playing_enabled:
                    await self._tick_now_playing()
                if self.settings.auto_scenes and not self._np_active:
                    slot = scenes.resolve_time_slot(self.settings)
                    if self._last_time_slot == "":
                        self._last_time_slot = slot
                    elif slot != self._last_time_slot:
                        self._last_time_slot = slot
                        await self._apply_scene_slot(slot)
                if not self._np_active:
                    if self.settings.active_mode == "clock":
                        await self.apply_clock(self.settings.clock_style, force=False)
                    elif self.settings.active_mode == "playlist":
                        if not self._mix_paused:
                            await self._advance_playlist(force=False)
                    elif self.settings.active_mode == "theme_mix":
                        if not self._mix_paused:
                            await self._advance_theme_mix(force=False)
                    elif self.settings.active_mode == "favorites_mix":
                        if not self._mix_paused:
                            await self._advance_favorites_mix(force=False)
                await self.refresh_weather(force=False)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                log.warning("Scheduler error: %s", exc)


ALLOWED_DISCOVER_HOSTS = {"fonts.gstatic.com", "raw.githubusercontent.com", "developer.lametric.com"}
_DIVOOM_ID_RE = re.compile(r"^\d{1,10}$", re.ASCII)
_ALLOWED_DISCOVER_SOURCES = {"all", "divoom", "pixel-frames", "lametric", "noto"}
_ALLOWED_DISCOVER_SORTS = {"popular", "latest"}


def _resolve_public_ip(url: str, allowed_hosts: set[str] | None = None) -> tuple[str, str, int, str]:
    return net_guard.resolve_public_ip(url, allowed_hosts=allowed_hosts)


def _fetch_public_media(
    url: str,
    max_bytes: int = 8 * 1024 * 1024,
    allowed_hosts: set[str] | None = None,
) -> tuple[bytes, str]:
    try:
        data, final_url = net_guard.fetch_public_bytes(
            url,
            allowed_hosts=allowed_hosts,
            max_bytes=max_bytes,
            read_timeout=15.0,
            max_redirects=5,
            user_agent="ditoo-studio/1.9",
        )
    except ValueError as exc:
        if "допустимый размер" in str(exc):
            raise ValueError("Файл по ссылке превышает 8 МБ") from exc
        raise
    fname = Path(urllib.parse.urlparse(final_url).path).name or "url_art.gif"
    return data, fname


_DISCOVER_RAW_CACHE_TTL = 60.0
_DISCOVER_RAW_CACHE_MAX_ENTRIES = 8
_DISCOVER_RAW_CACHE_MAX_TOTAL_BYTES = 16 * 1024 * 1024
_DISCOVER_RAW_CACHE_MAX_ITEM_BYTES = 4 * 1024 * 1024
_discover_raw_cache: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()
_discover_raw_cache_bytes = 0
_discover_raw_cache_lock = threading.Lock()


class _DiscoverUpstreamError(Exception):
    """Raised when an upstream Discover provider (e.g. Divoom) fails."""


def _discover_cache_get(key: str) -> tuple[bytes, str] | None:
    global _discover_raw_cache_bytes
    now = time.monotonic()
    with _discover_raw_cache_lock:
        item = _discover_raw_cache.get(key)
        if item is None:
            return None
        ts, raw, fname = item
        if now - ts >= _DISCOVER_RAW_CACHE_TTL:
            _discover_raw_cache.pop(key, None)
            _discover_raw_cache_bytes = max(0, _discover_raw_cache_bytes - len(raw))
            return None
        _discover_raw_cache.move_to_end(key)
        return raw, fname


def _discover_cache_put(key: str, raw: bytes, fname: str) -> None:
    global _discover_raw_cache_bytes
    if not raw or len(raw) > _DISCOVER_RAW_CACHE_MAX_ITEM_BYTES:
        return
    now = time.monotonic()
    with _discover_raw_cache_lock:
        expired = [k for k, (ts, _, _) in _discover_raw_cache.items() if now - ts >= _DISCOVER_RAW_CACHE_TTL]
        for k in expired:
            _, old_raw, _ = _discover_raw_cache.pop(k)
            _discover_raw_cache_bytes -= len(old_raw)
        if key in _discover_raw_cache:
            _, old_raw, _ = _discover_raw_cache.pop(key)
            _discover_raw_cache_bytes -= len(old_raw)
        while _discover_raw_cache and (
            len(_discover_raw_cache) >= _DISCOVER_RAW_CACHE_MAX_ENTRIES
            or _discover_raw_cache_bytes + len(raw) > _DISCOVER_RAW_CACHE_MAX_TOTAL_BYTES
        ):
            _, (_, old_raw, _) = _discover_raw_cache.popitem(last=False)
            _discover_raw_cache_bytes -= len(old_raw)
        _discover_raw_cache[key] = (now, raw, fname)
        _discover_raw_cache_bytes += len(raw)
        if _discover_raw_cache_bytes < 0:
            _discover_raw_cache_bytes = sum(len(r) for _, r, _ in _discover_raw_cache.values())


def _fetch_discover_media(data_dir: Path, url: str, divoom_id: str) -> tuple[bytes, str, str]:
    if divoom_id:
        if not _DIVOOM_ID_RE.fullmatch(divoom_id):
            raise ValueError("Некорректный ID Divoom")
        cache_key = f"divoom:{divoom_id}"
        cached = _discover_cache_get(cache_key)
        if cached is not None:
            raw, fname = cached
            return raw, fname, cache_key
        try:
            raw_obj = discover_providers.fetch_divoom_gif_bytes(data_dir, divoom_id)
        except ValueError:
            raise
        except Exception as exc:
            log.warning("Divoom GIF fetch failed for %s: %s", divoom_id, exc)
            raise _DiscoverUpstreamError("Не удалось загрузить GIF из Divoom") from exc
        if not isinstance(raw_obj, (bytes, bytearray)) or not raw_obj:
            raise _DiscoverUpstreamError("Не удалось загрузить GIF из Divoom")
        raw = bytes(raw_obj)
        fname = f"divoom_{divoom_id}.gif"
        source_key = cache_key
    else:
        cache_key = f"url:{url}"
        cached = _discover_cache_get(cache_key)
        if cached is not None:
            raw, fname = cached
            return raw, fname, ""
        raw, fname = _fetch_public_media(url, MAX_UPLOAD_BYTES, ALLOWED_DISCOVER_HOSTS)
        source_key = ""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Файл по ссылке превышает 8 МБ")
    if not (raw[:6] in (b"GIF87a", b"GIF89a") or raw[:8] == b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Файл по ссылке не является GIF или PNG")
    _discover_cache_put(cache_key, raw, fname)
    return raw, fname, source_key


def _autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            winreg.QueryValueEx(key, "DitooStudio")
            return True
    except OSError:
        return False


def _set_autostart(enabled: bool) -> bool:
    if os.name != "nt":
        return False
    import winreg
    exe = APP_ROOT / "DitooStudio.exe"
    vbs = APP_ROOT / "bootstrap" / "start-hidden.vbs"
    cmd = f'"{exe}" --minimized' if exe.exists() else f'wscript.exe "{vbs}"'
    run_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if enabled:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "DitooStudio", 0, winreg.REG_SZ, cmd)
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, "DitooStudio")
        except FileNotFoundError:
            pass
    return _autostart_enabled()


MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_UPLOAD_REQUEST_BYTES = MAX_UPLOAD_BYTES + 256 * 1024


def _parse_media_opts(getter) -> dict:
    opts: dict = {}
    raw_speed = getter("speed")
    if raw_speed is not None and str(raw_speed).strip() != "":
        try:
            val = float(raw_speed)
        except (TypeError, ValueError) as exc:
            raise ValueError("Некорректная скорость (ожидается 0.5..2.0)") from exc
        if not math.isfinite(val):
            raise ValueError("Некорректная скорость (ожидается 0.5..2.0)")
        opts["speed"] = max(0.5, min(2.0, val))
    raw_bg = getter("bg")
    if raw_bg is not None and str(raw_bg).strip() != "":
        s_bg = str(raw_bg).strip().lower()
        if s_bg not in ("black", "white") and not (
            len(s_bg) == 7 and s_bg.startswith("#") and all(c in "0123456789abcdef" for c in s_bg[1:])
        ):
            raise ValueError("Некорректный цвет фона (black, white или #RRGGBB)")
        opts["bg"] = s_bg
    raw_fit = getter("fit")
    if raw_fit is not None and str(raw_fit).strip() != "":
        s_fit = str(raw_fit).strip().lower()
        if s_fit not in ("contain", "cover"):
            raise ValueError("Некорректный режим кадрирования (contain или cover)")
        opts["fit"] = s_fit
    raw_dither = getter("dither")
    if raw_dither is not None:
        if isinstance(raw_dither, bool):
            opts["dither"] = raw_dither
        else:
            opts["dither"] = str(raw_dither).strip().lower() in ("1", "true", "yes", "on")
    return opts


async def _read_upload_form(req: Request) -> tuple[bytes, str, object, JSONResponse | None]:
    cl_raw = req.headers.get("content-length")
    if cl_raw is not None:
        try:
            content_len = int(cl_raw)
        except ValueError:
            return b"", "", None, JSONResponse({"error": "Некорректный Content-Length"}, status_code=400)
        if content_len > MAX_UPLOAD_REQUEST_BYTES:
            return b"", "", None, JSONResponse({"error": "Файл превышает 8 МБ"}, status_code=413)
    form = await req.form()
    upload = form.get("file")
    if upload is None or isinstance(upload, str):
        return b"", "", None, JSONResponse({"error": "Файл не передан"}, status_code=400)
    buf = bytearray()
    try:
        while True:
            chunk = await upload.read(65536)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > MAX_UPLOAD_BYTES:
                return b"", "", None, JSONResponse({"error": "Файл превышает 8 МБ"}, status_code=413)
    finally:
        await upload.close()
    fname = getattr(upload, "filename", "upload.gif") or "upload.gif"
    return bytes(buf), fname, form, None


async def _json_dict(req: Request) -> dict | None:
    try:
        body = await req.json()
    except Exception:
        return None
    return body if isinstance(body, dict) else None


def _parse_int(val: object, lo: int, hi: int) -> int:
    if isinstance(val, float) and not math.isfinite(val):
        raise ValueError("non-finite float")
    try:
        n = int(val)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid int") from exc
    return max(lo, min(hi, n))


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


_ALLOWED_HOSTNAMES = {"127.0.0.1", "localhost", "testserver"}


class _HostGuardMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        raw_host = (request.headers.get("host") or "").strip().lower()
        if raw_host:
            host = raw_host.split(":", 1)[0]
            if host not in _ALLOWED_HOSTNAMES:
                return JSONResponse({"error": "Forbidden host"}, status_code=403)
        return await call_next(request)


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
        v = urllib.parse.quote(APP_VERSION, safe=".-_")
        html = html.replace('href="/static/style.css"', f'href="/static/style.css?v={v}"', 1)
        html = html.replace('src="/static/painter.js"', f'src="/static/painter.js?v={v}"', 1)
        html = html.replace('src="/static/app.js"', f'src="/static/app.js?v={v}"', 1)
        inject = f'<meta name="ditoo-csrf" content="{CSRF_TOKEN}" />'
        html = html.replace("</head>", f"  {inject}\n</head>", 1)
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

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
        lp = STATE_ROOT / "state" / "last_update.json"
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
        if ctrl._updating:
            return JSONResponse({"error": "Обновление уже выполняется"}, status_code=409)
        updater_py = APP_ROOT / "bootstrap" / "updater.py"
        if not updater_py.exists():
            return JSONResponse({"error": "Модуль updater.py не найден"}, status_code=500)
        ctrl._updating = True

        if os.environ.get("DITOO_SUPERVISED") == "1":
            async def _exit_for_supervisor() -> None:
                await asyncio.sleep(0.5)
                await ctrl.stop()
                os._exit(42)

            asyncio.create_task(_exit_for_supervisor())
            return JSONResponse({
                "ok": True,
                "old_instance_id": INSTANCE_ID,
                "supervised": True,
                "message": "Обновление запущено, страница перезагрузится…",
            })

        py_rt = APP_ROOT / "runtime" / "python.exe"
        py = APP_ROOT / ".venv" / "Scripts" / "python.exe"
        py_bin = str(py_rt) if py_rt.exists() else (str(py) if py.exists() else sys.executable)
        log_dir = STATE_ROOT / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_fh = (log_dir / "updater.log").open("ab")
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        try:
            subprocess.Popen(
                [py_bin, "-X", "utf8", str(updater_py), "--apply-github", "--wait-pid", str(os.getpid()), "--port", str(active_port)],
                cwd=str(APP_ROOT / "bootstrap"),
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                close_fds=True,
                creationflags=flags,
            )
        finally:
            log_fh.close()

        async def _exit_soon() -> None:
            await asyncio.sleep(0.6)
            await ctrl.stop()
            os._exit(0)

        asyncio.create_task(_exit_soon())
        return JSONResponse({
            "ok": True,
            "old_instance_id": INSTANCE_ID,
            "supervised": False,
            "message": "Обновление запущено, страница перезагрузится…",
        })

    async def api_status(_req: Request):
        return JSONResponse({
            "version": APP_VERSION,
            "bot": BOT_USERNAME,
            "autostart": _autostart_enabled(),
            "ble": asdict(ctrl.ble.status),
            "settings": asdict(ctrl.settings),
            "effective_brightness": scheduled_brightness(ctrl.settings),
            "weather": asdict(ctrl.weather),
            "preview": ctrl.current_preview,
            "preview_delay_ms": ctrl.current_delay_ms,
            "time_slot": scenes.resolve_time_slot(ctrl.settings),
            "now_playing": ctrl.now_playing.status_dict(
                ctrl.settings.now_playing_enabled, ctrl._np_active, ctrl._np_track
            ),
            "notifications": ctrl.notifications.status_dict(ctrl.settings.notifications_enabled),
            "alert_active": ctrl._alert_until > time.time(),
            "special_today": ctrl.dates.get_for_today() if ctrl.settings.special_dates_enabled else None,
        })

    async def api_autostart(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        state = _set_autostart(bool(body.get("enabled", False)))
        return JSONResponse({"ok": True, "autostart": state})

    async def api_themes(_req: Request):
        return JSONResponse({"themes": ctrl._themes_meta})

    async def api_theme_favorite(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        tid = str(body.get("id", "")).strip()
        if tid not in themes.THEMES:
            return JSONResponse({"error": f"Unknown theme: {tid}"}, status_code=400)
        favs = list(ctrl.settings.favorite_themes)
        if tid in favs:
            favs.remove(tid)
        else:
            favs.append(tid)
        ctrl.settings.favorite_themes = favs
        save_settings(ctrl.settings_path, ctrl.settings)
        return JSONResponse({"ok": True, "favorites": ctrl.settings.favorite_themes})

    async def api_discover(req: Request):
        q = req.query_params.get("q", "")
        cat = req.query_params.get("cat", "all")
        refresh = req.query_params.get("refresh") == "1"
        source = req.query_params.get("source", "all").strip().lower()
        if source not in _ALLOWED_DISCOVER_SOURCES:
            source = "all"
        sort = req.query_params.get("sort", "popular").strip().lower()
        if sort not in _ALLOWED_DISCOVER_SORTS:
            sort = "popular"
        animated_only = req.query_params.get("animated_only", "").strip().lower() in ("1", "true")
        try:
            offset = max(0, int(req.query_params.get("offset", "0")))
            limit = max(1, min(48, int(req.query_params.get("limit", "24"))))
        except ValueError:
            return JSONResponse({"error": "Некорректные параметры пагинации"}, status_code=400)
        res = await asyncio.to_thread(
            discover.search_catalog,
            ctrl.data_dir,
            q,
            cat,
            offset,
            limit,
            refresh,
            source=source,
            sort=sort,
            animated_only=animated_only,
        )
        return JSONResponse(res)

    async def api_discover_divoom_gif(req: Request):
        gallery_id = req.path_params.get("gallery_id", "")
        if not isinstance(gallery_id, str) or not _DIVOOM_ID_RE.fullmatch(gallery_id):
            return JSONResponse({"error": "Некорректный ID Divoom"}, status_code=400)
        try:
            raw = await asyncio.to_thread(discover_providers.fetch_divoom_gif_bytes, ctrl.data_dir, gallery_id)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:
            log.warning("Divoom GIF proxy failed for %s: %s", gallery_id, exc)
            return JSONResponse({"error": "Не удалось загрузить GIF из Divoom"}, status_code=502)
        if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_UPLOAD_BYTES or raw[:6] not in (b"GIF87a", b"GIF89a"):
            return JSONResponse({"error": "Некорректный GIF от Divoom"}, status_code=502)
        return Response(
            bytes(raw),
            media_type="image/gif",
            headers={
                "Cache-Control": "public, max-age=86400",
                "X-Content-Type-Options": "nosniff",
            },
        )

    async def api_discover_surprise(req: Request):
        raw_exclude = req.query_params.get("exclude", "")
        exclude_ids = [s.strip() for s in raw_exclude.split(",") if s.strip()][:20]
        item = discover.pick_random_featured(exclude_ids)
        return JSONResponse({"item": item})

    async def api_discover_preview(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        url = str(body.get("url", "")).strip()
        divoom_raw = body.get("divoom_id")
        divoom_id = "" if divoom_raw is None else str(divoom_raw).strip()
        title = str(body.get("title", "")).strip()[:40]
        try:
            opts = _parse_media_opts(body.get)
            raw, fname, _ = await asyncio.to_thread(
                _fetch_discover_media, ctrl.data_dir, url, divoom_id
            )
            ext = ".gif" if raw[:6] in (b"GIF87a", b"GIF89a") else ".png"
            safe_fname = (
                f"{title}{ext}"
                if title
                else (fname if fname.lower().endswith(ext) else f"{Path(fname).stem or 'discover'}{ext}")
            )
            preview = await asyncio.to_thread(preview_upload_to_16x16, raw, safe_fname, **opts)
            return JSONResponse(preview)
        except _DiscoverUpstreamError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_discover_install(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        url = str(body.get("url", "")).strip()
        divoom_raw = body.get("divoom_id")
        divoom_id = "" if divoom_raw is None else str(divoom_raw).strip()
        title = str(body.get("title", "")).strip()[:40]
        source_key = str(body.get("source_key", "")).strip()[:120]
        play = bool(body.get("play", True))
        try:
            opts = _parse_media_opts(body.get)
            replace = bool(body.get("replace", False)) or bool(opts)
            raw, fname, fetched_source_key = await asyncio.to_thread(
                _fetch_discover_media, ctrl.data_dir, url, divoom_id
            )
            if not source_key:
                source_key = fetched_source_key
            ext = ".gif" if raw[:6] in (b"GIF87a", b"GIF89a") else ".png"
            safe_fname = (
                f"{title}{ext}"
                if title
                else (fname if fname.lower().endswith(ext) else f"{Path(fname).stem or 'discover'}{ext}")
            )
            async with ctrl._media_lock:
                entry = await asyncio.to_thread(
                    ctrl.library.add, raw, safe_fname, source_key, replace=replace, **opts
                )
            sent = await ctrl.apply_media(entry["id"]) if play else False
            return JSONResponse({
                "ok": True,
                "item": entry,
                "sent": sent,
                "ble_connected": ctrl.ble.connected,
                "superseded": getattr(ctrl.ble, "_last_anim_superseded", False),
            })
        except _DiscoverUpstreamError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_apply_theme(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        try:
            sent = await ctrl.apply_theme(str(body.get("id", "")))
            return JSONResponse({"ok": True, "sent": sent})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_clock(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        style = str(body.get("style", "pastel"))
        if style == "native":
            try:
                idx = _parse_int(body.get("native_index", 0), 0, 18)
            except ValueError:
                return JSONResponse({"error": "Некорректный индекс часов"}, status_code=400)
            col = hex_to_rgb(str(body.get("color", "#ff99cc")))
            ctrl._suppress_now_playing_on_manual()
            ctrl._last_native_clock = (idx, col)
            ctrl.settings.active_mode = "native_clock"
            save_settings(ctrl.settings_path, ctrl.settings)
            await ctrl._ensure_screen_awake()
            sent = await ctrl.ble.send_command(*protocol.build_clock(idx, col, True, True, True, True))
            return JSONResponse({"ok": True, "sent": sent})
        sent = await ctrl.apply_clock(style, force=True)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_weather_scene(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        sent = await ctrl.apply_weather_scene()
        return JSONResponse({"ok": True, "sent": sent, "weather": asdict(ctrl.weather)})

    async def api_text(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        txt = str(body.get("text", "")).strip()
        if not txt:
            return JSONResponse({"error": "Введите текст"}, status_code=400)
        color = hex_to_rgb(str(body.get("color", "#ff99cc")))
        bg = hex_to_rgb(str(body.get("bg", "#140a20")), (20, 10, 32))
        try:
            speed_ms = _parse_int(body.get("speed_ms", 95), 45, 350)
        except ValueError:
            return JSONResponse({"error": "Некорректная скорость"}, status_code=400)
        frames = render_scrolling_text(txt, color=color, bg=bg, speed_ms=speed_ms)
        ctrl._last_custom_frames["text"] = list(frames)
        ctrl._suppress_now_playing_on_manual()
        ctrl.settings.active_mode = "text"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent = await ctrl._push_frames(frames)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_controls(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        action = str(body.get("action", ""))
        sent = False
        try:
            if action == "brightness":
                val = _parse_int(body.get("value", 70), 0, 100)
                ctrl.settings.brightness = val
                ctrl.settings.auto_brightness = False
                if ctrl.settings.active_mode == "off":
                    save_settings(ctrl.settings_path, ctrl.settings)
                    if val > 0:
                        sent = await ctrl.restore_after_screen_off()
                        if ctrl.ble.connected and await ctrl.ble.send_command(*protocol.build_brightness(val)):
                            ctrl._last_brightness = val
                            sent = True
                    else:
                        sent = False
                    return JSONResponse({"ok": True, "sent": sent, "screen_off": val == 0})
                save_settings(ctrl.settings_path, ctrl.settings)
                sent = await ctrl.ble.send_command(*protocol.build_brightness(val))
                if sent:
                    ctrl._last_brightness = val
            elif action == "volume":
                vol = _parse_int(body.get("value", ctrl.settings.volume), 0, 15)
                ctrl.settings.volume = vol
                save_settings(ctrl.settings_path, ctrl.settings)
                sent = await ctrl.ble.send_command(*protocol.build_volume(vol))
            elif action == "keyboard":
                kb = {"prev": protocol.KB_PREV, "next": protocol.KB_NEXT, "toggle": protocol.KB_TOGGLE}.get(
                    str(body.get("value", "next")), protocol.KB_NEXT
                )
                sent = await ctrl.ble.send_command(*protocol.build_keyboard_light(kb))
            elif action == "nightlight":
                col = hex_to_rgb(str(body.get("color", "#ff9b54")))
                br = _parse_int(body.get("brightness", 35), 5, 100)
                await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_light(col, br, 0))
            elif action == "visualizer":
                idx = _parse_int(body.get("index", 0), 0, 11)
                await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_visualizer(idx))
            elif action == "countdown":
                mins = _parse_int(body.get("minutes", 25), 0, 59)
                on = bool(body.get("on", True))
                if on:
                    await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_countdown(mins, 0, on))
            elif action == "screen_on" or (action == "screen_off" and ctrl.settings.active_mode == "off"):
                sent = await ctrl.restore_after_screen_off()
                return JSONResponse({"ok": True, "sent": sent, "screen_off": False})
            elif action == "screen_off":
                ctrl._suppress_now_playing_on_manual()
                if ctrl.settings.active_mode != "off":
                    ctrl.settings.pre_off_mode = ctrl.settings.active_mode
                    ctrl.settings.pre_off_id = ctrl.settings.active_id
                ctrl.settings.active_mode = "off"
                save_settings(ctrl.settings_path, ctrl.settings)
                sent = await ctrl.apply_screen_off()
                return JSONResponse({"ok": True, "sent": sent, "screen_off": True})
            elif action == "reconnect":
                ctrl._reset_restore_breaker()
                await ctrl.ble.trigger_reconnect()
                sent = True
            else:
                return JSONResponse({"error": f"Unknown action: {action}"}, status_code=400)
        except (TypeError, ValueError):
            return JSONResponse({"error": "Некорректный параметр управления"}, status_code=400)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_settings(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        try:
            day_b = _parse_int(body.get("day_brightness", ctrl.settings.day_brightness), 5, 100)
            eve_b = _parse_int(body.get("evening_brightness", ctrl.settings.evening_brightness), 5, 100)
            night_b = _parse_int(body.get("night_brightness", ctrl.settings.night_brightness), 5, 100)
            interval_s = _parse_int(body.get("playlist_interval_sec", ctrl.settings.playlist_interval_sec), 10, 3600)
            slot_starts: dict[str, int] = {}
            for slot in scenes.TIME_SLOTS:
                key = f"{slot}_start"
                if key in body:
                    slot_starts[key] = _parse_int(body[key], 0, 23)
        except ValueError:
            return JSONResponse({"error": "Некорректные числовые настройки"}, status_code=400)
        slot_modes: dict[str, str] = {}
        slot_themes: dict[str, str] = {}
        for slot in scenes.TIME_SLOTS:
            mkey = f"{slot}_mode"
            if mkey in body:
                mval = str(body[mkey]).strip()
                if mval not in scenes.SCENE_MODES:
                    return JSONResponse({"error": f"Неизвестный режим сцены: {mval}"}, status_code=400)
                slot_modes[mkey] = mval
            tkey = f"{slot}_theme_id"
            if tkey in body:
                tval = str(body[tkey]).strip()
                if tval and tval not in themes.THEMES:
                    return JSONResponse({"error": f"Unknown theme: {tval}"}, status_code=400)
                if tval:
                    slot_themes[tkey] = tval
        new_city: str | None = None
        if "city" in body:
            if not isinstance(body["city"], str):
                return JSONResponse({"error": "Некорректный город"}, status_code=400)
            new_city = body["city"].strip()[:80] or "Петрозаводск"
        new_auto_bright: bool | None = None
        if "auto_brightness" in body:
            if not isinstance(body["auto_brightness"], bool):
                return JSONResponse({"error": "Некорректное значение auto_brightness"}, status_code=400)
            new_auto_bright = body["auto_brightness"]
        bool_updates: dict[str, bool] = {}
        for bkey in (
            "onboarding_done",
            "auto_scenes",
            "now_playing_enabled",
            "now_playing_show_cover",
            "now_playing_scroll_text",
            "special_dates_enabled",
            "notifications_enabled",
        ):
            if bkey in body:
                if not isinstance(body[bkey], bool):
                    return JSONResponse({"error": f"Некорректное значение {bkey}"}, status_code=400)
                bool_updates[bkey] = body[bkey]
        old_city = ctrl.settings.city
        old_notif = ctrl.settings.notifications_enabled
        if new_city is not None:
            ctrl.settings.city = new_city
        if new_auto_bright is not None:
            ctrl.settings.auto_brightness = new_auto_bright
        for bkey, bval in bool_updates.items():
            setattr(ctrl.settings, bkey, bval)
        if "notifications_enabled" in bool_updates and bool_updates["notifications_enabled"] != old_notif:
            ctrl.notifications.reset_permission_cache()
        for key, val in slot_starts.items():
            setattr(ctrl.settings, key, val)
        for key, val in slot_modes.items():
            setattr(ctrl.settings, key, val)
        for key, val in slot_themes.items():
            setattr(ctrl.settings, key, val)
        ctrl.settings.day_brightness = day_b
        ctrl.settings.evening_brightness = eve_b
        ctrl.settings.night_brightness = night_b
        ctrl.settings.playlist_interval_sec = interval_s
        save_settings(ctrl.settings_path, ctrl.settings)
        if not ctrl.settings.now_playing_enabled and ctrl._np_active:
            await ctrl._restore_saved_after_np()
        if ctrl.settings.city != old_city:
            await ctrl.refresh_weather(force=True)
        if ctrl.settings.auto_brightness and ctrl.settings.active_mode != "off" and ctrl.ble.connected:
            br = scheduled_brightness(ctrl.settings)
            await ctrl.ble.send_command(*protocol.build_brightness(br))
            ctrl._last_brightness = br
        return JSONResponse({"ok": True, "settings": asdict(ctrl.settings), "weather": asdict(ctrl.weather)})

    async def api_media_list(_req: Request):
        return JSONResponse({"items": ctrl.library.list()})

    async def api_media_upload(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        raw, fname, form, err = await _read_upload_form(req)
        if err is not None:
            return err
        try:
            opts = _parse_media_opts(lambda k: form.get(k))
            async with ctrl._media_lock:
                entry = await asyncio.to_thread(ctrl.library.add, raw, fname, "", **opts)
            if bool(form.get("play", "1") == "1"):
                await ctrl.apply_media(entry["id"])
            return JSONResponse({"ok": True, "item": entry})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_media_preview(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        raw, fname, form, err = await _read_upload_form(req)
        if err is not None:
            return err
        try:
            opts = _parse_media_opts(lambda k: form.get(k))
            preview = await asyncio.to_thread(preview_upload_to_16x16, raw, fname, **opts)
            return JSONResponse(preview)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_media_play(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        item_id = req.path_params["item_id"]
        try:
            sent = await ctrl.apply_media(item_id)
            return JSONResponse({"ok": True, "sent": sent})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    async def api_media_toggle(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        item_id = req.path_params["item_id"]
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        async with ctrl._media_lock:
            ok = await asyncio.to_thread(ctrl.library.set_playlist, item_id, bool(body.get("in_playlist", True)))
        return JSONResponse({"ok": ok}, status_code=200 if ok else 404)

    async def api_media_delete(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        item_id = req.path_params["item_id"]
        async with ctrl._media_lock:
            ok = await asyncio.to_thread(ctrl.library.delete, item_id)
        if ok and ctrl.settings.active_mode == "media" and ctrl.settings.active_id == item_id:
            ctrl.settings.active_mode = "keep"
            ctrl.settings.active_id = ""
            save_settings(ctrl.settings_path, ctrl.settings)
        return JSONResponse({"ok": ok}, status_code=200 if ok else 404)

    async def api_themes_mix(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        ctrl._suppress_now_playing_on_manual()
        ctrl.settings.active_mode = "theme_mix"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent = await ctrl._advance_theme_mix(force=True)
        if sent:
            ctrl._reset_restore_breaker()
        return JSONResponse({"ok": True, "sent": sent, "active_id": ctrl.settings.active_id})

    async def api_themes_favorites_mix(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        ctrl._suppress_now_playing_on_manual()
        ctrl.settings.active_mode = "favorites_mix"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent, used_fav = await ctrl._advance_favorites_mix(force=True)
        if sent:
            ctrl._reset_restore_breaker()
        return JSONResponse({
            "ok": True,
            "sent": sent,
            "active_id": ctrl.settings.active_id,
            "used_favorites": used_fav,
        })

    async def api_paint(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        raw_frames_in = body.get("frames")
        try:
            delay_ms = _parse_int(body.get("delay_ms", 200), 60, 1000)
        except ValueError:
            return JSONResponse({"error": "Некорректная задержка кадра"}, status_code=400)
        grids: list[list] = []
        if isinstance(raw_frames_in, list) and raw_frames_in:
            if len(raw_frames_in) > 12:
                return JSONResponse({"error": "Максимум 12 кадров"}, status_code=400)
            for gr in raw_frames_in:
                if not isinstance(gr, list) or len(gr) != 256:
                    return JSONResponse({"error": "Ожидается массив из 256 цветов в каждом кадре"}, status_code=400)
                grids.append(gr)
        else:
            pixels = body.get("pixels")
            if not isinstance(pixels, list) or len(pixels) != 256:
                return JSONResponse({"error": "Ожидается массив из 256 цветов"}, status_code=400)
            grids.append(pixels)

        rgb_frames: list[tuple[bytes, int]] = []
        for gr in grids:
            rgb = bytearray(768)
            for i, hx in enumerate(gr):
                r, g, b = hex_to_rgb(str(hx), (0, 0, 0))
                j = i * 3
                rgb[j], rgb[j + 1], rgb[j + 2] = r, g, b
            rgb_frames.append((bytes(rgb), delay_ms if len(grids) > 1 else 1000))

        saved_item = None
        if body.get("save"):
            from io import BytesIO
            from PIL import Image

            imgs = [Image.frombytes("RGB", (16, 16), rb) for rb, _ in rgb_frames]
            buf = BytesIO()
            name = str(body.get("name") or "рисунок").strip()[:30]
            if len(imgs) > 1:
                imgs[0].save(
                    buf,
                    format="GIF",
                    save_all=True,
                    append_images=imgs[1:],
                    duration=delay_ms,
                    loop=0,
                    disposal=2,
                )
                fname = f"{name}.gif"
            else:
                imgs[0].save(buf, format="PNG")
                fname = f"{name}.png"
            async with ctrl._media_lock:
                saved_item = await asyncio.to_thread(ctrl.library.add, buf.getvalue(), fname)

        if len(rgb_frames) > 1:
            try:
                _anim, rgb_frames = _encode_within_ble_budget(rgb_frames)
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
        ctrl._last_custom_frames["paint"] = list(rgb_frames)
        ctrl._suppress_now_playing_on_manual()
        ctrl.settings.active_mode = "paint"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent = await ctrl._push_frames(rgb_frames)
        return JSONResponse({"ok": True, "sent": sent, "item": saved_item, "frame_count": len(rgb_frames)})

    async def api_media_url(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        url = str(body.get("url", "")).strip()
        try:
            opts = _parse_media_opts(lambda k: body.get(k))
            raw, fname = await asyncio.to_thread(_fetch_public_media, url)
            async with ctrl._media_lock:
                entry = await asyncio.to_thread(ctrl.library.add, raw, fname, "", **opts)
            if body.get("play", True):
                await ctrl.apply_media(entry["id"])
            return JSONResponse({"ok": True, "item": entry})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_slot(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        try:
            slot = _parse_int(body.get("slot", 0), 0, 2)
        except ValueError:
            return JSONResponse({"error": "Некорректный номер слота"}, status_code=400)
        op = str(body.get("op", "show"))
        if op == "show":
            ctrl._suppress_now_playing_on_manual()
            ctrl.settings.active_mode = "slot"
            ctrl.settings.active_id = str(slot)
            save_settings(ctrl.settings_path, ctrl.settings)
            await ctrl._ensure_screen_awake()
            sent = True
            for cmd_op, payload in protocol.build_show_slot(slot):
                sent = await ctrl.ble.send_command(cmd_op, payload) and sent
            return JSONResponse({"ok": True, "sent": sent})
        if op == "save":
            anim: bytes | None = None
            if ctrl.settings.active_mode == "media" and ctrl.settings.active_id:
                anim = ctrl.library.get_anim_bytes(ctrl.settings.active_id)
            elif (
                ctrl.settings.active_mode in ("theme", "theme_mix", "favorites_mix")
                and ctrl.settings.active_id in themes.THEMES
            ):
                _, _, fn = themes.THEMES[ctrl.settings.active_id]
                try:
                    anim, _ = _encode_within_ble_budget(fn()[:16])
                except ValueError as exc:
                    return JSONResponse({"error": str(exc)}, status_code=400)
            if not anim:
                return JSONResponse({"error": "Сначала выберите тему или GIF"}, status_code=400)
            sent = await ctrl.ble.save_slot(slot, anim)
            return JSONResponse({"ok": True, "sent": sent})
        return JSONResponse({"error": "Неизвестная операция слота"}, status_code=400)

    async def api_hardware(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        kind = str(body.get("kind", ""))
        sent = False
        try:
            if kind == "native_clock":
                idx = _parse_int(body.get("index", 0), 0, 18)
                col = hex_to_rgb(str(body.get("color", "#ff99cc")))
                ctrl._suppress_now_playing_on_manual()
                ctrl._last_native_clock = (idx, col)
                ctrl.settings.active_mode = "native_clock"
                save_settings(ctrl.settings_path, ctrl.settings)
                await ctrl._ensure_screen_awake()
                sent = await ctrl.ble.send_command(*protocol.build_clock(idx, col, True, True, True, True))
            elif kind == "visualizer":
                idx = _parse_int(body.get("index", 0), 0, 11)
                await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_visualizer(idx))
            elif kind == "light_effect":
                eff = _parse_int(body.get("effect", 0), 0, 5)
                col = hex_to_rgb(str(body.get("color", "#ff9b54")))
                br = _parse_int(body.get("brightness", ctrl.settings.brightness), 5, 100)
                await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_light(col, br, eff))
            elif kind == "sleep_aid":
                mode = _parse_int(body.get("sound_mode", 0), 0, 24)
                mins = _parse_int(body.get("minutes", 30), 1, 255)
                on = bool(body.get("on", True))
                col = hex_to_rgb(str(body.get("color", "#ff8c42")))
                if on:
                    await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_sleep(mins, mode, 45, col, 30, on))
            elif kind == "game":
                gid = _parse_int(body.get("id", 0), 0, len(protocol.DITOO_GAMES))
                if gid > 0:
                    await ctrl._enter_manual_mode("keep")
                sent = await ctrl.ble.send_command(*protocol.build_game(gid))
            elif kind == "cloud_channel":
                ctrl._suppress_now_playing_on_manual()
                ctrl.settings.active_mode = "cloud"
                save_settings(ctrl.settings_path, ctrl.settings)
                await ctrl._ensure_screen_awake()
                sent = await ctrl.ble.send_command(*protocol.build_cloud_channel())
            elif kind == "custom_channel":
                ctrl._suppress_now_playing_on_manual()
                ctrl.settings.active_mode = "custom_channel"
                save_settings(ctrl.settings_path, ctrl.settings)
                await ctrl._ensure_screen_awake()
                sent = await ctrl.ble.send_command(*protocol.build_custom_channel())
            elif kind == "vj":
                idx = _parse_int(body.get("index", 0), 0, 15)
                ctrl._suppress_now_playing_on_manual()
                ctrl.settings.active_mode = "vj"
                ctrl.settings.active_id = str(idx)
                save_settings(ctrl.settings_path, ctrl.settings)
                await ctrl._ensure_screen_awake()
                sent = await ctrl.ble.send_command(*protocol.build_vj(idx))
            else:
                return JSONResponse({"error": f"Unknown mode: {kind}"}, status_code=400)
        except (TypeError, ValueError):
            return JSONResponse({"error": "Некорректный параметр режима"}, status_code=400)
        return JSONResponse({"ok": True, "sent": sent})

    async def api_playlist_start(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        ctrl._suppress_now_playing_on_manual()
        ctrl.settings.active_mode = "playlist"
        save_settings(ctrl.settings_path, ctrl.settings)
        sent = await ctrl._advance_playlist(force=True)
        if sent:
            ctrl._reset_restore_breaker()
        return JSONResponse({"ok": True, "sent": sent})

    async def api_onboarding_complete(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            body = {}
        ctrl.settings.onboarding_done = True
        save_settings(ctrl.settings_path, ctrl.settings)
        if "autostart" in body:
            _set_autostart(bool(body["autostart"]))
        if ctrl.ble.connected and ctrl.settings.active_mode == "keep":
            welcome_tid = "hearts" if "hearts" in themes.THEMES else ("sakura" if "sakura" in themes.THEMES else "")
            if welcome_tid:
                try:
                    await ctrl.apply_theme(welcome_tid)
                except ValueError:
                    pass
        return JSONResponse({
            "ok": True,
            "onboarding_done": True,
            "autostart": _autostart_enabled(),
        })

    async def api_dates_list(_req: Request):
        wid = scenes.pick_warm_theme_of_day(list(themes.THEMES.keys()))
        title = themes.THEMES[wid][0] if wid in themes.THEMES else wid
        return JSONResponse({
            "ok": True,
            "dates": ctrl.dates.list_all(),
            "today": ctrl.dates.get_for_today(),
            "warm_theme_id": wid,
            "warm_theme_title": title,
        })

    async def api_dates_add(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        try:
            entry = ctrl.dates.add(
                str(body.get("mmdd", "")),
                str(body.get("title", "")),
                str(body.get("theme_id", "")),
                str(body.get("greeting", "")),
            )
            return JSONResponse({"ok": True, "date": entry, "dates": ctrl.dates.list_all()})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_dates_delete(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        ok = ctrl.dates.delete(req.path_params["date_id"])
        if not ok:
            return JSONResponse({"error": "Дата не найдена или является встроенной"}, status_code=404)
        return JSONResponse({"ok": True, "dates": ctrl.dates.list_all()})

    async def api_dates_warm_today(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        tid = scenes.pick_warm_theme_of_day(list(themes.THEMES.keys()))
        if not tid:
            return JSONResponse({"error": "Нет доступных тем"}, status_code=400)
        title = themes.THEMES[tid][0] if tid in themes.THEMES else tid
        sent = await ctrl.apply_theme(tid)
        return JSONResponse({"ok": True, "sent": sent, "theme_id": tid, "title": title})

    async def api_now_playing(_req: Request):
        return JSONResponse(ctrl.now_playing.status_dict(
            ctrl.settings.now_playing_enabled, ctrl._np_active, ctrl._np_track
        ))

    async def api_now_playing_toggle(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        was_enabled = ctrl.settings.now_playing_enabled
        if "enabled" in body:
            ctrl.settings.now_playing_enabled = bool(body["enabled"])
        if "show_cover" in body:
            ctrl.settings.now_playing_show_cover = bool(body["show_cover"])
        if "scroll_text" in body:
            ctrl.settings.now_playing_scroll_text = bool(body["scroll_text"])
        save_settings(ctrl.settings_path, ctrl.settings)
        if was_enabled and not ctrl.settings.now_playing_enabled and ctrl._np_active:
            await ctrl._restore_saved_after_np()
        return JSONResponse({
            "ok": True,
            "now_playing": ctrl.now_playing.status_dict(
                ctrl.settings.now_playing_enabled, ctrl._np_active, ctrl._np_track
            ),
            "settings": asdict(ctrl.settings),
        })

    async def api_scoreboard(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        try:
            left = _parse_int(body.get("left", 0), 0, 99)
            right = _parse_int(body.get("right", 0), 0, 99)
        except ValueError:
            return JSONResponse({"error": "Некорректный счёт (0..99)"}, status_code=400)
        lcol = hex_to_rgb(str(body.get("left_color", "#ff6eaf")), (255, 110, 175))
        rcol = hex_to_rgb(str(body.get("right_color", "#5fe1ff")), (95, 225, 255))
        ctrl._last_scoreboard_colors = (lcol, rcol)
        frame = themes.render_scoreboard_frame(left, right, lcol, rcol)
        await ctrl._enter_manual_mode("scoreboard", f"{left}:{right}")
        sent = await ctrl._push_frames([(frame, 1000)])
        return JSONResponse({"ok": True, "sent": sent, "left": left, "right": right})

    async def api_alert(req: Request):
        if not _check_origin(req, require_csrf=True):
            return JSONResponse({"error": "Forbidden"}, status_code=403)
        body = await _json_dict(req)
        if body is None:
            return JSONResponse({"error": "Некорректный JSON"}, status_code=400)
        text = str(body.get("text", "")).strip()
        if not text:
            return JSONResponse({"error": "Введите текст оповещения"}, status_code=400)
        icon = str(body.get("icon", "bell")).strip().lower()
        color = hex_to_rgb(str(body.get("color", "#ffbee1")), (255, 190, 225))
        try:
            dur = _parse_int(body.get("duration_sec", 12), 3, 60)
        except ValueError:
            return JSONResponse({"error": "Некорректная длительность (3..60с)"}, status_code=400)
        sent = await ctrl.push_alert(text, icon=icon, color=color, duration_sec=dur)
        return JSONResponse({"ok": True, "sent": sent, "duration_sec": dur})

    async def _handle_bleak_error(_req: Request, _exc: BleakError) -> JSONResponse:
        return JSONResponse({"error": "Колонка не подключена"}, status_code=503)

    routes = [
        Route("/", index),
        Route("/api/health", api_health),
        Route("/api/diagnostics", api_diagnostics),
        Route("/api/update/check", api_update_check),
        Route("/api/update/apply", api_update_apply, methods=["POST"]),
        Route("/api/status", api_status),
        Route("/api/autostart", api_autostart, methods=["POST"]),
        Route("/api/themes", api_themes),
        Route("/api/themes/favorite", api_theme_favorite, methods=["POST"]),
        Route("/api/themes/mix", api_themes_mix, methods=["POST"]),
        Route("/api/themes/favorites_mix", api_themes_favorites_mix, methods=["POST"]),
        Route("/api/onboarding/complete", api_onboarding_complete, methods=["POST"]),
        Route("/api/dates", api_dates_list, methods=["GET"]),
        Route("/api/dates", api_dates_add, methods=["POST"]),
        Route("/api/dates/warm_today", api_dates_warm_today, methods=["POST"]),
        Route("/api/dates/{date_id}", api_dates_delete, methods=["DELETE"]),
        Route("/api/now_playing", api_now_playing, methods=["GET"]),
        Route("/api/now_playing/toggle", api_now_playing_toggle, methods=["POST"]),
        Route("/api/discover", api_discover, methods=["GET"]),
        Route("/api/discover/surprise", api_discover_surprise, methods=["GET"]),
        Route("/api/discover/preview", api_discover_preview, methods=["POST"]),
        Route("/api/discover/divoom_gif/{gallery_id}", api_discover_divoom_gif, methods=["GET"]),
        Route("/api/discover/install", api_discover_install, methods=["POST"]),
        Route("/api/theme", api_apply_theme, methods=["POST"]),
        Route("/api/paint", api_paint, methods=["POST"]),
        Route("/api/scoreboard", api_scoreboard, methods=["POST"]),
        Route("/api/alert", api_alert, methods=["POST"]),
        Route("/api/clock", api_clock, methods=["POST"]),
        Route("/api/weather", api_weather_scene, methods=["POST"]),
        Route("/api/text", api_text, methods=["POST"]),
        Route("/api/controls", api_controls, methods=["POST"]),
        Route("/api/settings", api_settings, methods=["POST"]),
        Route("/api/media", api_media_list, methods=["GET"]),
        Route("/api/media", api_media_upload, methods=["POST"]),
        Route("/api/media/preview", api_media_preview, methods=["POST"]),
        Route("/api/media/url", api_media_url, methods=["POST"]),
        Route("/api/slot", api_slot, methods=["POST"]),
        Route("/api/hardware", api_hardware, methods=["POST"]),
        Route("/api/media/{item_id}/play", api_media_play, methods=["POST"]),
        Route("/api/media/{item_id}/playlist", api_media_toggle, methods=["POST"]),
        Route("/api/media/{item_id}", api_media_delete, methods=["DELETE"]),
        Route("/api/playlist/start", api_playlist_start, methods=["POST"]),
        Mount("/static", _NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static"),
    ]
    return Starlette(
        routes=routes,
        lifespan=lifespan,
        middleware=[Middleware(_HostGuardMiddleware)],
        exception_handlers={BleakError: _handle_bleak_error},
    )


def _pick_port(preferred: int = DEFAULT_PORT) -> int:
    for port in range(preferred, preferred + 10):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((DEFAULT_HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No free localhost port found in {preferred}..{preferred + 9}")


_APP: Starlette | None = None


def __getattr__(name: str):
    global _APP
    if name == "app":
        if _APP is None:
            _APP = create_app()
        return _APP
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    port = int(os.environ.get("DITOO_PORT", "0")) or _pick_port(DEFAULT_PORT)
    log.info("Ditoo Studio running at http://%s:%d", DEFAULT_HOST, port)
    uvicorn.run(create_app(), host=DEFAULT_HOST, port=port, log_level="warning")
