"""Live weather (Open-Meteo), Cyrillic scrolling text renderer, and settings storage."""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import net_guard

WEATHER_CACHE_SEC = 900  # 15 min
_WEATHER_HOSTS = frozenset({"geocoding-api.open-meteo.com", "api.open-meteo.com"})
_GEO_CACHE_LOCK = threading.Lock()
_GEO_CACHE: dict[str, tuple[float, float, str]] = {}


@dataclass
class WeatherData:
    city: str = ""
    temp_c: float | None = None
    code: int = 0
    description: str = "Нет данных"
    updated_at: float = 0.0
    ok: bool = False


@dataclass
class StudioSettings:
    city: str = "Петрозаводск"
    auto_brightness: bool = True
    day_brightness: int = 75
    evening_brightness: int = 40
    night_brightness: int = 15
    brightness: int = 70
    playlist_interval_sec: int = 45
    active_mode: str = "keep"  # keep | theme | clock | media | playlist | theme_mix | weather | text | cloud | custom_channel | slot | off
    active_id: str = "sakura"
    pre_off_mode: str = ""
    pre_off_id: str = ""
    clock_style: str = "pastel"
    preferred_address: str = ""
    favorite_themes: list[str] = field(default_factory=list)
    onboarding_done: bool = False
    auto_scenes: bool = False
    morning_start: int = 7
    day_start: int = 10
    evening_start: int = 19
    night_start: int = 23
    morning_mode: str = "clock"
    day_mode: str = "favorites_mix"
    evening_mode: str = "theme"
    night_mode: str = "off"
    morning_theme_id: str = "sakura"
    day_theme_id: str = "cat"
    evening_theme_id: str = "fireplace"
    night_theme_id: str = "starry"
    now_playing_enabled: bool = False
    now_playing_show_cover: bool = True
    now_playing_scroll_text: bool = True
    special_dates_enabled: bool = True
    notifications_enabled: bool = False
    volume: int = 8


def _sanitize_favorites(raw_favs: object, limit: int = 200) -> list[str]:
    if not isinstance(raw_favs, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_favs:
        if not isinstance(item, str):
            continue
        tid = item.strip()
        if not tid or tid in seen:
            continue
        seen.add(tid)
        out.append(tid)
        if len(out) >= limit:
            break
    return out


def load_settings(path: Path) -> StudioSettings:
    if not path.exists():
        return StudioSettings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return StudioSettings()
        valid = {k: v for k, v in raw.items() if k in StudioSettings.__dataclass_fields__}
        if "favorite_themes" in valid:
            valid["favorite_themes"] = _sanitize_favorites(valid["favorite_themes"])
        return StudioSettings(**valid)
    except Exception:
        return StudioSettings()


def save_settings(path: Path, settings: StudioSettings) -> None:
    net_guard.atomic_write_json(path, asdict(settings), indent=2)


def scheduled_brightness(settings: StudioSettings, hour: int | None = None) -> int:
    if not settings.auto_brightness:
        return max(5, min(100, settings.brightness))
    h = datetime.now().hour if hour is None else hour
    if 8 <= h < 19:
        return max(5, min(100, settings.day_brightness))
    if 19 <= h < 23:
        return max(5, min(100, settings.evening_brightness))
    return max(5, min(100, settings.night_brightness))


def wmo_label(code: int) -> str:
    if code == 0:
        return "Ясно"
    if code in (1, 2):
        return "Малооблачно"
    if code == 3:
        return "Пасмурно"
    if code in (45, 48):
        return "Туман"
    if code in (51, 53, 55, 56, 57, 80, 81, 82):
        return "Морось / ливень"
    if code in (61, 63, 65, 66, 67):
        return "Дождь"
    if code in (71, 73, 75, 77, 85, 86):
        return "Снег"
    if code in (95, 96, 99):
        return "Гроза"
    return "Переменная облачность"


def fetch_weather_sync(city: str) -> WeatherData:
    city = (city or "Петрозаводск").strip()
    city_key = city.lower()
    try:
        with _GEO_CACHE_LOCK:
            geo_hit = _GEO_CACHE.get(city_key)
        if geo_hit is not None:
            lat, lon, resolved_name = geo_hit
        else:
            geo_url = (
                "https://geocoding-api.open-meteo.com/v1/search?"
                + urllib.parse.urlencode({"name": city, "count": 1, "language": "ru", "format": "json"})
            )
            geo = net_guard.fetch_public_json(
                geo_url,
                allowed_hosts=_WEATHER_HOSTS,
                max_bytes=512 * 1024,
                read_timeout=6.0,
            )
            results = (geo.get("results") or []) if isinstance(geo, dict) else []
            if not results:
                return WeatherData(city=city, description="Город не найден", updated_at=time.time(), ok=False)
            lat = float(results[0]["latitude"])
            lon = float(results[0]["longitude"])
            resolved_name = str(results[0].get("name") or city)
            with _GEO_CACHE_LOCK:
                if len(_GEO_CACHE) >= 64:
                    _GEO_CACHE.pop(next(iter(_GEO_CACHE)), None)
                _GEO_CACHE[city_key] = (lat, lon, resolved_name)

        w_url = (
            "https://api.open-meteo.com/v1/forecast?"
            + urllib.parse.urlencode(
                {"latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code", "timezone": "auto"}
            )
        )
        data = net_guard.fetch_public_json(
            w_url,
            allowed_hosts=_WEATHER_HOSTS,
            max_bytes=512 * 1024,
            read_timeout=6.0,
        )
        cur = (data.get("current") or {}) if isinstance(data, dict) else {}
        temp = float(cur["temperature_2m"])
        code = int(cur.get("weather_code", 0))
        return WeatherData(
            city=resolved_name,
            temp_c=temp,
            code=code,
            description=wmo_label(code),
            updated_at=time.time(),
            ok=True,
        )
    except Exception:
        return WeatherData(city=city, description="Офлайн", updated_at=time.time(), ok=False)


def _load_pixel_font(size: int = 12) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def render_scrolling_text(
    text: str,
    color: tuple[int, int, int] = (255, 160, 210),
    bg: tuple[int, int, int] = (14, 10, 24),
    speed_ms: int = 95,
    max_frames: int = 36,
) -> list[tuple[bytes, int]]:
    """Render Cyrillic/ASCII scrolling text into 16x16 Divoom animation frames."""
    text = (text or "Привет!").strip()[:48]
    font = _load_pixel_font(12)
    dummy = Image.new("RGB", (16, 16), bg)
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = max(16, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])

    strip_w = tw + 32
    strip = Image.new("RGB", (strip_w, 16), bg)
    sdraw = ImageDraw.Draw(strip)
    ty = max(0, (16 - th) // 2 - bbox[1])
    sdraw.text((16, ty), text, fill=color, font=font)

    max_scroll = strip_w - 16
    step = max(1, (max_scroll + max_frames - 1) // max_frames)
    frames: list[tuple[bytes, int]] = []
    for x in range(0, max_scroll + 1, step):
        crop = strip.crop((x, 0, x + 16, 16))
        frames.append((crop.tobytes(), max(45, min(400, int(speed_ms)))))
    return frames[:max_frames] or [(strip.crop((0, 0, 16, 16)).tobytes(), 300)]


def hex_to_rgb(hex_str: str, fallback: tuple[int, int, int] = (255, 140, 200)) -> tuple[int, int, int]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback
