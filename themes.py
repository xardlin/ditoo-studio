"""Procedural 16x16 pixel-art themes, custom clocks, and weather scenes."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Callable

SIZE = 16
Rgb = tuple[int, int, int]

# Crisp 3x5 digits + colon/degree/minus/C
FONT_3X5: dict[str, list[str]] = {
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"],
    "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"],
    "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "111"],
    ":": ["0", "1", "0", "1", "0"],
    "-": ["000", "000", "111", "000", "000"],
    "+": ["000", "010", "111", "010", "000"],
    "°": ["11", "11", "00", "00", "00"],
    "C": ["111", "100", "100", "100", "111"],
}


class Canvas:
    def __init__(self, bg: Rgb = (0, 0, 0)) -> None:
        self.px: list[Rgb] = [bg] * (SIZE * SIZE)

    def set(self, x: int, y: int, c: Rgb) -> None:
        if 0 <= x < SIZE and 0 <= y < SIZE:
            self.px[y * SIZE + x] = (max(0, min(255, c[0])), max(0, min(255, c[1])), max(0, min(255, c[2])))

    def rect(self, x: int, y: int, w: int, h: int, c: Rgb) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, c)

    def blend(self, x: int, y: int, c: Rgb, alpha: float) -> None:
        if 0 <= x < SIZE and 0 <= y < SIZE:
            i = y * SIZE + x
            br, bg, bb = self.px[i]
            self.px[i] = (
                int(br * (1 - alpha) + c[0] * alpha),
                int(bg * (1 - alpha) + c[1] * alpha),
                int(bb * (1 - alpha) + c[2] * alpha),
            )

    def text(self, s: str, x: int, y: int, c: Rgb, gap: int = 1) -> int:
        cx = x
        for ch in s:
            g = FONT_3X5.get(ch)
            if not g:
                cx += 2
                continue
            w = len(g[0])
            for gy, row in enumerate(g):
                for gx, bit in enumerate(row):
                    if bit == "1":
                        self.set(cx + gx, y + gy, c)
            cx += w + gap
        return cx

    def to_bytes(self) -> bytes:
        out = bytearray(SIZE * SIZE * 3)
        for i, (r, g, b) in enumerate(self.px):
            j = i * 3
            out[j] = r
            out[j + 1] = g
            out[j + 2] = b
        return bytes(out)


def _lerp(a: Rgb, b: Rgb, t: float) -> Rgb:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def render_sakura() -> list[tuple[bytes, int]]:
    frames = []
    petals = [(2, 1), (7, 3), (12, 0), (5, 7), (10, 9), (1, 11), (14, 5)]
    for f in range(10):
        cv = Canvas()
        for y in range(SIZE):
            c = _lerp((38, 14, 48), (110, 42, 84), y / 15)
            cv.rect(0, y, 16, 1, c)
        # Branch
        for x, y in [(0, 4), (1, 4), (2, 3), (3, 3), (4, 3), (5, 2), (6, 2), (7, 1)]:
            cv.set(x, y, (68, 34, 28))
        # Blossoms on branch
        for bx, by in [(1, 3), (2, 2), (4, 2), (5, 1), (6, 3), (3, 4), (8, 1)]:
            cv.set(bx, by, (255, 170, 210))
        cv.set(4, 1, (255, 220, 235))
        cv.set(6, 1, (255, 130, 185))
        # Falling petals
        for i, (px, py) in enumerate(petals):
            y = (py + f) % 16
            x = (px + int(math.sin((f + i) * 0.9) * 1.4)) % 16
            cv.set(x, y, (255, 195, 225) if i % 2 == 0 else (255, 145, 200))
        frames.append((cv.to_bytes(), 220))
    return frames


def render_fireplace() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = Canvas((18, 6, 4))
        # Logs
        cv.rect(2, 13, 12, 2, (92, 42, 16))
        cv.rect(4, 12, 8, 1, (125, 58, 22))
        cv.rect(0, 15, 16, 1, (55, 26, 14))
        # Animated flames
        for x in range(3, 13):
            dist = abs(x - 7.5)
            h = max(0, 8.5 - dist * 1.5 + math.sin(f * 1.3 + x * 0.9) * 1.8)
            for y in range(12, max(1, 12 - int(h)), -1):
                ratio = (12 - y) / max(1.0, h)
                if ratio < 0.35:
                    col = (255, 240, 140)
                elif ratio < 0.7:
                    col = (255, 140, 25)
                else:
                    col = (220, 50, 15)
                cv.set(x, y, col)
        # Sparks
        for s in range(3):
            sx = (5 + s * 3 + (f + s) % 2) % 16
            sy = (9 - (f * 2 + s * 3) % 9)
            cv.set(sx, sy, (255, 210, 90))
        frames.append((cv.to_bytes(), 140))
    return frames


def render_cat() -> list[tuple[bytes, int]]:
    art = [
        "................",
        "................",
        "...bb......bb...",
        "..bppb....bppb..",
        "..bbbbbbbbbbbb..",
        ".bbbbbbbbbbbbbb.",
        ".bbwbbwbbwbbwbb.",
        ".bbgbbgbbgbbgbb.",
        ".bbbbbbppbbbbbb.",
        "..bbbppbbppbbb..",
        "...bbbbbbbbbb...",
        "....bbbbbbbb..b.",
        "...bbbbbbbbbb.b.",
        "...bbbbbbbbbbb..",
        "....bb....bb....",
        "................",
    ]
    pal = {"b": (245, 222, 195), "p": (255, 145, 180), "w": (30, 30, 35), "g": (110, 220, 190)}
    frames = []
    for f in range(8):
        cv = Canvas((26, 20, 42))
        blink = f == 3
        wag = 1 if (f % 4) in (1, 2) else 0
        for y, row in enumerate(art):
            for x, ch in enumerate(row):
                if ch == ".":
                    continue
                if blink and y in (6, 7) and ch in ("w", "g"):
                    cv.set(x, y, (45, 35, 50) if y == 7 else pal["b"])
                elif y in (11, 12) and x == 14:
                    cv.set(x - wag, y, pal["b"])
                else:
                    cv.set(x, y, pal[ch])
        # Floating little heart on some frames
        if f in (5, 6, 7):
            hy = 1 - (f - 5)
            for hx, dy in [(12, 0), (14, 0), (13, 1)]:
                cv.set(hx, hy + dy + 1, (255, 95, 150))
        frames.append((cv.to_bytes(), 300 if not blink else 180))
    return frames


def render_hearts() -> list[tuple[bytes, int]]:
    heart = [
        "..rr..rr..",
        ".rrrrrrrr.",
        "rrrrrrrrrr",
        "rrrrrrrrrr",
        ".rrrrrrrr.",
        "..rrrrrr..",
        "...rrrr...",
        "....rr....",
    ]
    frames = []
    for f in range(8):
        cv = Canvas((28, 10, 24))
        pulse = math.sin(f / 8 * math.tau)
        dy = 0 if pulse < 0.3 else -1
        col = _lerp((220, 45, 110), (255, 130, 185), (pulse + 1) / 2)
        hi = (255, 220, 235)
        for y, row in enumerate(heart):
            for x, ch in enumerate(row):
                if ch == "r":
                    c = hi if (x in (2, 3) and y in (1, 2)) else col
                    cv.set(x + 3, y + 4 + dy, c)
        # Sparkles
        for sx, sy, phase in [(1, 2, 0), (14, 3, 2), (2, 13, 4), (13, 12, 6)]:
            if (f + phase) % 8 in (0, 1, 2):
                cv.set(sx, sy, (255, 220, 160))
        frames.append((cv.to_bytes(), 160))
    return frames


def render_starry() -> list[tuple[bytes, int]]:
    stars = [(2, 2), (5, 5), (10, 2), (14, 4), (1, 8), (8, 7), (13, 9), (4, 11)]
    frames = []
    for f in range(10):
        cv = Canvas()
        for y in range(SIZE):
            cv.rect(0, y, 16, 1, _lerp((6, 10, 32), (22, 24, 64), y / 15))
        # Crescent moon
        for mx, my in [(11, 2), (12, 2), (10, 3), (10, 4), (11, 5), (12, 5), (11, 3), (11, 4)]:
            cv.set(mx, my, (255, 242, 185))
        cv.set(12, 3, (12, 15, 42))
        cv.set(12, 4, (12, 15, 42))
        # Hills
        for x in range(16):
            h = 13 + int(math.sin(x * 0.45) * 1.4)
            cv.rect(x, h, 1, 16 - h, (12, 28, 36))
        # Twinkling stars
        for i, (sx, sy) in enumerate(stars):
            tw = (math.sin((f + i * 1.7) * 0.9) + 1) / 2
            cv.set(sx, sy, _lerp((60, 70, 120), (255, 250, 220), tw))
        # Shooting star on frames 2..5
        if 2 <= f <= 5:
            sx = 1 + (f - 2) * 3
            sy = 1 + (f - 2) * 2
            cv.set(sx, sy, (255, 255, 255))
            cv.set(sx - 1, sy - 1, (160, 190, 255))
        frames.append((cv.to_bytes(), 260))
    return frames


def render_coffee() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = Canvas((24, 12, 16))
        # Warm glowing bokeh halo behind mug
        for y in range(2, 12):
            for x in range(1, 15):
                d = math.hypot(x - 7.5, y - 6.5)
                if d < 6.5:
                    cv.blend(x, y, (145, 72, 42), 0.25 * (1 - d / 6.5))
        # Saucer & table
        cv.rect(0, 13, 16, 3, (92, 52, 30))
        cv.rect(2, 12, 11, 1, (235, 220, 200))
        # Mug
        cv.rect(3, 7, 8, 5, (250, 238, 220))
        cv.rect(4, 7, 6, 1, (132, 68, 34))
        cv.rect(11, 8, 2, 3, (250, 238, 220))
        cv.set(11, 9, (24, 12, 16))
        # Pulsing little heart on mug
        hc = (255, 105, 155) if f % 2 == 0 else (255, 185, 210)
        cv.set(6, 9, hc)
        cv.set(8, 9, hc)
        cv.set(7, 10, hc)
        # Bold animated rising steam ribbons
        for i, sx in enumerate((4, 7, 10)):
            base_phase = (f + i * 2) % 8
            for dy in range(4):
                y = 6 - ((base_phase + dy) % 7)
                if 0 <= y <= 6:
                    sway = int(round(math.sin((y + f + i * 2) * 0.95)))
                    alpha = 0.45 + 0.55 * (1 - abs(y - 3) / 4.0)
                    cv.blend(sx + sway, y, (255, 248, 238), alpha)
                    cv.blend(sx + sway + 1, y, (255, 210, 225), alpha * 0.55)
        frames.append((cv.to_bytes(), 145))
    return frames


def render_aquarium() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(12):
        cv = Canvas()
        for y in range(SIZE):
            cv.rect(0, y, 16, 1, _lerp((10, 58, 110), (6, 26, 62), y / 15))
        cv.rect(0, 14, 16, 2, (195, 168, 112))
        # Seaweed
        for bx in (2, 13):
            for y in range(9, 14):
                sway = 1 if ((y + f) % 4) in (0, 1) else 0
                cv.set(bx + sway - (1 if bx > 8 else 0), y, (42, 185, 115))
        # Orange fish
        fx = (f * 2) % 16
        cv.rect(fx % 16, 5, 3, 2, (255, 130, 45))
        cv.set((fx - 1) % 16, 5, (255, 195, 90))
        cv.set((fx + 2) % 16, 5, (15, 20, 30))
        # Pink fish going opposite
        gx = (15 - f) % 16
        cv.rect(gx, 9, 2, 2, (255, 120, 195))
        cv.set((gx + 2) % 16, 10, (255, 190, 225))
        # Bubbles
        for b_i, bx in enumerate((6, 10)):
            by = 13 - ((f + b_i * 5) % 12)
            cv.set(bx, by, (180, 235, 255))
        frames.append((cv.to_bytes(), 220))
    return frames


def render_rain() -> list[tuple[bytes, int]]:
    drops = [(1, 0), (4, 5), (7, 2), (10, 8), (13, 4), (3, 11), (12, 13)]
    frames = []
    for f in range(8):
        cv = Canvas()
        for y in range(SIZE):
            cv.rect(0, y, 16, 1, _lerp((18, 28, 52), (32, 46, 78), y / 15))
        # Soft cloud
        cv.rect(3, 2, 10, 3, (120, 138, 168))
        cv.rect(5, 1, 6, 1, (150, 168, 195))
        # Falling drops
        for _i, (dx, dy) in enumerate(drops):
            y = (dy + f * 2) % 10 + 5
            cv.set(dx, y, (110, 200, 255))
            if y - 1 >= 5:
                cv.set(dx, y - 1, (55, 115, 175))
        # Window puddle shimmer
        cv.rect(0, 15, 16, 1, (48, 86, 130))
        cv.set((f * 3) % 16, 15, (140, 220, 255))
        frames.append((cv.to_bytes(), 140))
    return frames


def render_snow() -> list[tuple[bytes, int]]:
    flakes = [(1, 0), (5, 4), (9, 1), (13, 6), (3, 9), (7, 11), (11, 3), (14, 10)]
    frames = []
    for f in range(10):
        cv = Canvas()
        for y in range(SIZE):
            cv.rect(0, y, 16, 1, _lerp((14, 24, 58), (44, 62, 105), y / 15))
        cv.rect(0, 13, 16, 3, (215, 232, 250))
        cv.rect(0, 14, 16, 2, (185, 208, 235))
        # Cute pine tree
        for y, w in [(8, 1), (9, 3), (10, 3), (11, 5), (12, 5)]:
            cv.rect(12 - w // 2, y, w, 1, (28, 108, 72))
        cv.set(12, 7, (255, 225, 110))
        # Falling snow
        for i, (fx, fy) in enumerate(flakes):
            y = (fy + f) % 13
            x = (fx + (1 if (f + i) % 4 < 2 else 0)) % 16
            cv.set(x, y, (245, 250, 255))
        frames.append((cv.to_bytes(), 240))
    return frames


def render_sunset() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = Canvas()
        for y in range(10):
            t = y / 9
            c = _lerp((72, 28, 98), (255, 128, 86), t)
            cv.rect(0, y, 16, 1, c)
        # Glowing sun
        for y in range(4, 10):
            for x in range(4, 12):
                if (x - 7.5) ** 2 + (y - 9.0) ** 2 <= 13:
                    cv.set(x, y, _lerp((255, 235, 120), (255, 150, 70), (y - 4) / 6))
        # Sea & shimmering path
        for y in range(10, 16):
            cv.rect(0, y, 16, 1, _lerp((98, 42, 110), (22, 18, 62), (y - 10) / 5))
            w = 3 + ((y + f) % 3)
            cv.rect(8 - w // 2, y, w, 1, _lerp((255, 200, 120), (255, 110, 130), (y - 10) / 5))
        frames.append((cv.to_bytes(), 260))
    return frames


def render_clock_frame(
    style: str = "pastel",
    temp_c: float | None = None,
    weather_code: int = 0,
    now: datetime | None = None,
    blink_colon: bool = True,
) -> bytes:
    now = now or datetime.now()
    hh = f"{now.hour:02d}"
    mm = f"{now.minute:02d}"

    styles: dict[str, tuple[Rgb, Rgb, Rgb, Rgb]] = {
        "pastel": ((24, 14, 34), (255, 160, 210), (145, 235, 225), (255, 225, 140)),
        "neon": ((6, 6, 18), (0, 240, 255), (255, 45, 175), (255, 230, 80)),
        "retro": ((18, 12, 6), (255, 155, 40), (255, 210, 95), (120, 230, 120)),
        "minimal": ((0, 0, 0), (245, 245, 250), (165, 180, 220), (255, 140, 175)),
        "sakura_clock": ((46, 16, 48), (255, 200, 228), (255, 145, 198), (255, 235, 160)),
        "space_clock": ((8, 10, 28), (150, 235, 255), (195, 145, 255), (255, 245, 180)),
    }
    bg, c_hh, c_mm, c_acc = styles.get(style, styles["pastel"])
    cv = Canvas(bg)

    if style == "pastel":
        for y in range(16):
            cv.rect(0, y, 16, 1, _lerp((28, 12, 38), (56, 20, 52), y / 15))
    elif style == "neon":
        cv.rect(0, 0, 16, 1, (30, 20, 70))
        cv.rect(0, 15, 16, 1, (80, 20, 95))
    elif style == "sakura_clock":
        for y in range(16):
            cv.rect(0, y, 16, 1, _lerp((42, 14, 46), (92, 34, 72), y / 15))
        for px, py in ((0, 1), (14, 0), (2, 14), (13, 13)) if blink_colon else ((1, 2), (13, 1), (4, 15), (12, 12)):
            cv.set(px, py, (255, 195, 225))
    elif style == "space_clock":
        for px, py in ((1, 0), (6, 1), (14, 2), (2, 14), (12, 15)) if blink_colon else ((3, 1), (9, 0), (15, 1), (1, 15), (14, 13)):
            cv.set(px, py, (255, 250, 215))

    # Draw HH:MM across top rows (y=2..6)
    cv.text(hh, 1, 2, c_hh, gap=1)
    if blink_colon:
        cv.set(8, 3, c_acc)
        cv.set(8, 5, c_acc)
    cv.text(mm, 10 - 1, 2, c_mm, gap=1)

    # Bottom bar: temperature or cute divider
    if temp_c is not None:
        t_int = int(round(temp_c))
        t_str = f"{t_int}°"
        # Tiny weather dot on left
        icon_col = (255, 225, 90)
        if weather_code in (51, 53, 55, 61, 63, 65, 80, 81, 82):
            icon_col = (100, 195, 255)
        elif weather_code in (71, 73, 75, 77, 85, 86):
            icon_col = (230, 242, 255)
        elif weather_code in (2, 3, 45, 48):
            icon_col = (175, 185, 205)
        cv.rect(1, 10, 3, 3, icon_col)
        cv.text(t_str, 5, 9, c_acc, gap=1)
    else:
        for x in range(2, 14):
            cv.set(x, 10, _lerp(c_hh, c_mm, (x - 2) / 11))
        # Seconds progress bar
        prog = int((now.second / 59) * 12)
        cv.rect(2, 13, max(1, prog), 1, c_acc)

    return cv.to_bytes()


def render_weather_scene(weather_code: int, hour: int | None = None) -> list[tuple[bytes, int]]:
    hour = datetime.now().hour if hour is None else hour
    is_night = hour >= 21 or hour < 6
    if weather_code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99):
        return _GITHUB_THEMES["hd_rain"][3]()
    if weather_code in (71, 73, 75, 77, 85, 86):
        return _GITHUB_THEMES["hd_snow"][3]()
    if weather_code in (45, 48):
        return _GITHUB_THEMES["hd_fog"][3]()
    if weather_code == 3:
        return _GITHUB_THEMES["hd_cloudy"][3]()
    if weather_code in (1, 2):
        return _GITHUB_THEMES["hd_partly_night" if is_night else "hd_partly_day"][3]()
    return _GITHUB_THEMES["hd_clear_night" if is_night else "hd_clear_day"][3]()


THEMES: dict[str, tuple[str, str, Callable[[], list[tuple[bytes, int]]]]] = {
    "sakura": ("Сакура", "🌸", render_sakura),
    "cat": ("Котик", "🐱", render_cat),
    "fireplace": ("Камин", "🔥", render_fireplace),
    "hearts": ("Сердечко", "💗", render_hearts),
    "starry": ("Звёздная ночь", "🌙", render_starry),
    "coffee": ("Утренний кофе", "☕", render_coffee),
    "aquarium": ("Аквариум", "🐠", render_aquarium),
    "sunset": ("Закат", "🌅", render_sunset),
    "rain": ("Дождь", "🌧️", render_rain),
    "snow": ("Снегопад", "❄️", render_snow),
}

THEME_CATEGORIES: dict[str, str] = {
    "sakura": "nature",
    "cat": "cute",
    "fireplace": "cozy",
    "hearts": "cute",
    "starry": "nature",
    "coffee": "cozy",
    "aquarium": "nature",
    "sunset": "nature",
    "rain": "nature",
    "snow": "nature",
}

from themes_extra import EXTRA_THEMES as _EXTRA_THEMES  # noqa: E402
from themes_github import GITHUB_THEMES as _GITHUB_THEMES  # noqa: E402
from themes_glam import GLAM_THEMES as _GLAM_THEMES  # noqa: E402

for _tid, (_title, _emoji, _cat, _fn) in _EXTRA_THEMES.items():
    THEMES[_tid] = (_title, _emoji, _fn)
    THEME_CATEGORIES[_tid] = _cat

for _tid, (_title, _emoji, _cat, _fn) in _GITHUB_THEMES.items():
    THEMES[_tid] = (_title, _emoji, _fn)
    THEME_CATEGORIES[_tid] = _cat

for _tid, (_title, _emoji, _cat, _fn) in _GLAM_THEMES.items():
    THEMES[_tid] = (_title, _emoji, _fn)
    THEME_CATEGORIES[_tid] = _cat


def list_themes_meta() -> list[dict]:
    out = []
    for tid, (title, emoji, fn) in THEMES.items():
        fr = fn()
        preview = [
            [f"#{rgb[i]:02x}{rgb[i+1]:02x}{rgb[i+2]:02x}" for i in range(0, len(rgb), 3)]
            for rgb, _ in fr[:8]
        ]
        out.append({
            "id": tid,
            "title": title,
            "emoji": emoji,
            "category": THEME_CATEGORIES.get(tid, "cozy"),
            "thumb": preview[0],
            "preview": preview,
            "delay_ms": fr[0][1],
        })
    return out

# === CURATED_SPRITE_PACKS ===
from themes_glam import decode_pack as _decode_pack  # noqa: E402
_CORE_PACKS: dict[str, tuple[int, str]] = {
    "cat": (125, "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"),
    "hearts": (115, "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"),
    "starry": (140, "eNqVljuP60QYhseXeJ34El9iO7HjJF7HHid2NggdWBAIKKA+EhL1qYAKiQ7BP+D0UCJRwE+gpuBHUNMggURBcxCsGL7xdcZ7QTvdTGbsvH6f7/1GfwkhEyHjs4/Sj99fSsj46hObkGfkxYe//JAQ8iUhX//43TVC8w/esQj5lJBvv39+iObmy4mrywb5+11Cvnjx8xPyx1uEvEfIG7//VJB/rslv628+dwm5IuRV8mdKyJvk5kT+OhNy/fbZIjfXhDwh5HVC8ufPLgh5DSH95tenCNnk31dQMwRRkhE7JsqFCMvDgjqdacyCbpjzmYX07jyylfnUdFA/dxdTz7SG85Jimorfn3cCUVSWvttsltXVUguj1dptj8eb7Wa9S8Ju/yTwL9NoH8NzMtuRwtDyt/lq7cDOJMKrAuNtWhyOdGu8KXIY5f4QN//XCHebzWGtGt27q+w4OWYCK1e0uLlgLL2TxG4wFCqXGep8NhV7/UgXvZmn2Ixe0zMV5oQF8pdhtxsZCy0MEr/+6IJQqUniq7vVujPheCiofrX7U6KqBTjCcTNzxb2qRbhYw/uk0FLTBG+3uNHvwqPKKI/yWj/9AFJ42Gw2u7DRI+jINSbxxOD9lkQbDWoQypbUPGZB9OaaPCxU4DcFoh+VP596wyeGOfivDfNM8RTF7156lfmni8VyZ7eb1WIZakEtqBYYb/La/6pqXh6Bv2laxsjVREmy0n2Ot3kB/iMxSYpiizE+t/4fDyV1H/yftFLU9eHA+o8c6Sg5rHoB1fwzCIiUf51Z0IB/geE/Y/gXat5H/Ac9/7pcA0T10/OCbbjI8U9Kw7+gO46sJlR/0vKvoxjvLxn+dUvzL3cp8C+LhpOJYWGpPf/5tijxHvP8R8XAvzriX7jNP9S/y8m9Q//84fpfzD0zq38S+vqn/suZ3NY/1Q8/OAIcy4LTabFc9/VP9add/Quo8799n21p4H9d/2IG+v0gxLjXj0E/HunPG/2o0X8Y6z+O9AP/Lmph6/gXKZlDIAL/+r38Vw3/2X38oxH/4P8F+J9S3qsrxwb+1ZZ/Hck2GvFvhHif7lr+Dcnyy3PH/6Tm/4xxdBf/Va1/zeuv+c84/GVrlP+WyeY/2BbOQC4DhOSx/qNR/sN8OTWbCHEzd/AfHulkvP+yC/4XrP80//cbnv+w9d9wIP/VAoCo/UdxEqRlMeQffLoV5T9/VP6jjM+/yl6Yls7mn2Sy+VdVUO+N/1VbsiGff6jxX0e2S2lADvU/kGEuw+yqqf+0zT8E/KtD/rl273/zuJjmX+O/aklil3+7e/IPxuPyr0Ii8K9XXLsWuYKg9a8zBdHkX3Oarrunrv6bB7on8F+rv4xrVzT/qP9VjXvW+V/nv+7IqPG/0y9XI/0Z5b+tf5p/PjR83PFf7ov9edA/ofVflkWv/zb/df1XLP+uxfdDQav5HzYI/oh/kedfcBTQz3xUR6n5p3nX7If+r4R1/tEeTPWfmPsPm3/w84h/JPb3n8x2bUMLrbDjvwzSYsXcfyyc5FHU5p8Az5Ju8W8cY04/yBj3P+nO/scsZAqf/+D/1OP634zLP+h//P3PgvvfjtGvqVHX/wQhxvz9Lw78tOl/k7r/sfe/kva/W/e/x/W/anT/FWI+/9A4/3TJ/N/8G99/FUZ/BvffJdf/Hrz/Dv5Ldf71/tP7bzS6/654/dJD+fcfW+3iyQ=="),
    "sunset": (145, "eNq91kts3EQYB3CvvfGM49faa3vsdfYdb22P3aRAhRDh0UPLS/RSkRMtFXBqEQdEJZ7ihjjAvUckkBC3cuOCxAEh0RsgTlxA4sIBCXGsEOGbmbXXu1k1IQI+KYr+cRLt75vxfGPsbqvBqztP3th54rvLb95+9q0v9l/64fLVn6/v//76xZ9uvPDKeO+b/Rf//Pj8wc17fvvgyjVr9/P4gdvnnvn25WtfnblwcOvc12cf//78xYP3ik/sc19O9p6S+j9eevp5NPsIP/yY1P+wvXdBij/r3v+udPYdafeSNLgp3/u+dF8pdT999KG3dx65c/3MH889+MuVq3+9sX3w62u30j2p1ZKhWvyr1ZJkpd0oRZbbGypCWNvg1ZY39TYyDNPijyHbels1jI7jbvDc4hl3HZc/V2TbsTQP+YHSZv/YtSFbJAhDV4mctuX2bF914tgPNB07iqH17KDr+3HXV0I/9A3U24qiqBtHvhuGfcdAg62oA3kYamE49DVnBLkTBeNIHQ6Hk+m0tz0ed5LJbDZJkmQ6nfTY8+E8zyazgdSDGkCJb9KpNMsyeV7gT3NaFMrCn+Yxwgt/axqjFb+Glv2Q/4nfqf3Bqt/5X/xQVQtaspSaZb5oAfhJnmOMrcq/SfN82Y/zZT+mK358hD9YWn//eH7U8HfAry/8Y+6fJTPm317nHw0GI+4fSVIqKhM9kNLTnknKkrcASk4h5tCCWNXBr8gZNYlhYKvK9oZZMr+ms4Ksk9zAEWQFssv9BvhdKF3XmB8zv6ZFjmupbP8Lv4MDteF3w25z/3fBPwwMJNZ7xR+t8yeH/ZPaDyW+SafYB1u0APxQHusBa0EBfs8zCDHYrohVVc6wZzI/PI4hZ7bjEeYnlD2GrEM/wI8pgqzBc4sYqBtoVCtUJPxY+H3E/XHtR+DfmvtV4R9Ufm3V3w8TX/NH2x2+/h3wJ2vXv7N4HybTNX6AN1ogpcT0Fi3AGWTTYFnsimyTQvYMr8q2Y4A/cryyZC1ifsL8Fo+Y+U3wO7jEOaXcT7if7Ph07g9i37GCph96s+JHR/mT4/tHI9EA5peydFGw/hnNy5L3AIQE/BBzQlhLWEMyOy5hv1s8ww9Se4NA7rrs980Ssk74+nu8QySdr79jsN8u8dzf71tmSEvwVX4jRkHe8ONV//gufv8k/pHww6GX1SXD/FPUoqBQsHy0yGRFjzHNMbRhvt6I8v1fMi7zivOPd6zK4DdFh2o/YbvKtKr1B79rmF7Tj+Oy4c/H3ZA2/Bj8tOHX/qX9z/ww90QTZFnMf0Up5iW3xPzHVBTsbwUxf57zDQ9Zo/z9L3ml4vyPWDY9sf6Y73/COmLV7z82Hcga80Nxv3Xaa/p9BwZH0x+u+Pn5N/dHh/zV+ddpnH9r/XXx81/cf9jRD3q1vv9YKvuYcZFV959FP1w+/4nYIGk1/zFvR+UHS8k6hBv+kPL1d/j5x/Z/bDXOfzz2Q61x/rP1R03/4fmXnGj+yUtV3f+UedV+Pt50tfarvIrab8G9iMZIZHb+5axwWs1/OP/Ab9Xz3yI77P2v5j/8vdj/TT9tzH/2/sfCf+j+01k//5Jj+cX9V67uP6v339Z/df91I0dZvv8GR91/g7vc//QT3v/+BsM7P7I="),
    "sakura": (125, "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"),
}

def _pack_fn(_k: str):
    _d, _b = _CORE_PACKS[_k]
    return lambda: _decode_pack(_k, _b, _d)

for _tid in _CORE_PACKS:
    if _tid in THEMES:
        _t, _e, _ = THEMES[_tid]
        THEMES[_tid] = (_t, _e, _pack_fn(_tid))
