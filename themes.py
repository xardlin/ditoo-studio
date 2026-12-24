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
        cv = Canvas((34, 20, 18))
        # Saucer & table
        cv.rect(0, 13, 16, 3, (74, 46, 30))
        cv.rect(2, 12, 10, 1, (220, 205, 190))
        # Mug
        cv.rect(3, 7, 8, 5, (245, 232, 215))
        cv.rect(4, 7, 6, 1, (115, 62, 34))
        cv.rect(11, 8, 2, 3, (245, 232, 215))
        cv.set(11, 9, (34, 20, 18))
        # Little heart on mug
        cv.set(6, 9, (255, 110, 150))
        cv.set(8, 9, (255, 110, 150))
        cv.set(7, 10, (255, 110, 150))
        # Rising steam
        for i, sx in enumerate([5, 7, 9]):
            for dy in range(4):
                wy = 5 - ((dy + f) % 5)
                wx = sx + (1 if (dy + f + i) % 2 == 0 else 0) - 0
                alpha = 0.25 + 0.55 * (wy / 5)
                cv.blend(wx, wy, (245, 238, 230), alpha)
        frames.append((cv.to_bytes(), 240))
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
        for i, (dx, dy) in enumerate(drops):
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
