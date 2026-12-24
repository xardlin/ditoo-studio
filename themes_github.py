"""Open-source 16x16 themes ported from MIT GitHub projects (zero numpy).

Sources: LoveBootCaptain/unicornhat_weather_icons, sderosiaux/divoom-timebox,
haithamexe/divo-sys, matths/rpi-ws281x-tixy.
"""
from __future__ import annotations

import colorsys
import ctypes
import math
import random
from pathlib import Path
from typing import Callable

from PIL import Image

SIZE = 16
ASSETS_DIR = Path(__file__).resolve().parent / "assets" / "weather_hd"
Rgb = tuple[int, int, int]


def _hsv(h: float, s: float, v: float) -> Rgb:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (int(r * 255), int(g * 255), int(b * 255))


def _pack(grid: list[Rgb]) -> bytes:
    out = bytearray(SIZE * SIZE * 3)
    for i, (r, g, b) in enumerate(grid):
        j = i * 3
        out[j] = max(0, min(255, int(r)))
        out[j + 1] = max(0, min(255, int(g)))
        out[j + 2] = max(0, min(255, int(b)))
    return bytes(out)


def _blank(bg: Rgb = (0, 0, 0)) -> list[Rgb]:
    return [bg] * (SIZE * SIZE)


def _dot(g: list[Rgb], x: int, y: int, c: Rgb) -> None:
    if 0 <= x < SIZE and 0 <= y < SIZE:
        g[y * SIZE + x] = c


def _rect(g: list[Rgb], x: int, y: int, w: int, h: int, c: Rgb) -> None:
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            _dot(g, xx, yy, c)


def _load_hd_sprite(name: str, delay_ms: int = 120, max_frames: int = 18) -> list[tuple[bytes, int]]:
    path = ASSETS_DIR / f"{name}.png"
    if not path.exists():
        return [(_pack(_blank((12, 18, 36))), 500)]
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
        w, h = rgba.size
        count = max(1, w // 16)
        step = max(1, count / max_frames)
        indices = sorted({min(count - 1, int(i * step)) for i in range(min(count, max_frames))})
        frames: list[tuple[bytes, int]] = []
        for idx in indices:
            crop = rgba.crop((idx * 16, 0, idx * 16 + 16, min(16, h)))
            bg = Image.new("RGBA", (16, 16), (0, 0, 0, 255))
            bg.paste(crop, (0, 0), crop)
            frames.append((bg.convert("RGB").tobytes(), delay_ms))
        return frames


def render_plasma() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(16):
        t = f / 16 * math.tau
        g = _blank()
        for y in range(16):
            for x in range(16):
                fx, fy = x / 16, y / 16
                val = (
                    math.sin(fx * 6 + t)
                    + math.sin(fy * 6 + t)
                    + math.sin((fx + fy) * 5 + t)
                    + math.sin(math.hypot(fx - 0.5, fy - 0.5) * 13 - t)
                )
                g[y * 16 + x] = _hsv(val / 8 + 0.5, 0.95, 0.95)
        frames.append((_pack(g), 110))
    return frames


def render_life() -> list[tuple[bytes, int]]:
    rng = random.Random(42)
    board = [[1 if rng.random() < 0.38 else 0 for _ in range(16)] for _ in range(16)]
    frames = []
    for f in range(16):
        hue = (0.33 + f * 0.04) % 1.0
        g = _blank((4, 6, 12))
        nxt = [[0] * 16 for _ in range(16)]
        for y in range(16):
            for x in range(16):
                n = sum(
                    board[(y + dy) % 16][(x + dx) % 16]
                    for dy in (-1, 0, 1)
                    for dx in (-1, 0, 1)
                    if (dy, dx) != (0, 0)
                )
                alive = 1 if (n == 3 or (board[y][x] == 1 and n == 2)) else 0
                nxt[y][x] = alive
                if board[y][x]:
                    _dot(g, x, y, _hsv(hue + (x + y) * 0.01, 0.85, 0.95))
        board = nxt
        frames.append((_pack(g), 210))
    return frames


def render_matrix_rain() -> list[tuple[bytes, int]]:
    rng = random.Random(7)
    offsets = [rng.randint(0, 15) for _ in range(16)]
    speeds = [1 if rng.random() < 0.55 else 2 for _ in range(16)]
    frames = []
    for f in range(16):
        g = _blank((0, 6, 2))
        for x in range(16):
            head = (offsets[x] + f * speeds[x]) % 16
            for trail in range(7):
                y = (head - trail) % 16
                if trail == 0:
                    _dot(g, x, y, (205, 255, 215))
                else:
                    v = max(0.0, 1.0 - trail / 7)
                    _dot(g, x, y, (0, int(235 * v), int(65 * v)))
        frames.append((_pack(g), 120))
    return frames


def render_hyperspace() -> list[tuple[bytes, int]]:
    rng = random.Random(19)
    stars = [(rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.15, 1.0)) for _ in range(26)]
    frames = []
    for f in range(16):
        g = _blank((2, 3, 12))
        for sx, sy, z0 in stars:
            z = ((z0 - f / 16) % 0.92) + 0.08
            x = int(7.5 + sx * 3.8 / z)
            y = int(7.5 + sy * 3.8 / z)
            lvl = min(255, int((1.0 - z) * 320))
            _dot(g, x, y, (max(40, lvl - 50), max(80, lvl - 10), lvl))
            tx = int(7.5 + sx * 3.8 / (z + 0.12))
            ty = int(7.5 + sy * 3.8 / (z + 0.12))
            _dot(g, tx, ty, (lvl // 4, lvl // 2, lvl // 2))
        frames.append((_pack(g), 95))
    return frames


def render_tunnel() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(16):
        t = f / 16 * math.tau
        g = _blank()
        for y in range(16):
            for x in range(16):
                dx = x - 7.5 - math.sin(t) * 1.1
                dy = y - 7.5 - math.cos(t) * 1.1
                r = math.hypot(dx, dy)
                ang = math.atan2(dy, dx)
                depth = 8.5 / (r + 1.4) + f * 0.45
                band = (math.sin(ang * 3 + depth * 2.4) + 1) / 2
                lit = (0.08 + (band ** 4) * 0.92) * min(1.0, max(0.0, (r - 1.0) / 3.2))
                g[y * 16 + x] = _hsv(0.52 + (1 - band) * 0.28, 0.95, lit)
        frames.append((_pack(g), 110))
    return frames


def render_synapses() -> list[tuple[bytes, int]]:
    nodes = [(2, 3), (7, 2), (13, 4), (4, 8), (10, 7), (2, 13), (8, 12), (13, 12)]
    edges = [(0, 1), (1, 2), (0, 3), (1, 4), (2, 4), (3, 4), (3, 5), (3, 6), (4, 6), (4, 7), (5, 6), (6, 7)]
    frames = []
    for f in range(12):
        g = _blank((8, 4, 18))
        for idx, (a, b) in enumerate(edges):
            x0, y0 = nodes[a]
            x1, y1 = nodes[b]
            steps = max(abs(x1 - x0), abs(y1 - y0))
            col = (48, 22, 74) if idx % 2 == 0 else (20, 48, 72)
            for s in range(steps + 1):
                _dot(g, round(x0 + (x1 - x0) * s / steps), round(y0 + (y1 - y0) * s / steps), col)
            p = ((f + idx * 2) % 8) / 7
            px, py = round(x0 + (x1 - x0) * p), round(y0 + (y1 - y0) * p)
            _dot(g, px, py, (255, 110, 220) if idx % 2 == 0 else (80, 240, 255))
        for i, (nx, ny) in enumerate(nodes):
            _dot(g, nx, ny, (255, 245, 255) if (f + i) % 4 == 0 else (150, 220, 255))
        frames.append((_pack(g), 140))
    return frames


def render_ai_snake() -> list[tuple[bytes, int]]:
    path = [(x, 2) for x in range(2, 14)] + [(13, y) for y in range(3, 14)] + [(x, 13) for x in range(12, 1, -1)] + [(2, y) for y in range(12, 2, -1)]
    n = len(path)
    frames = []
    for f in range(16):
        g = _blank((4, 8, 12))
        _rect(g, 0, 0, 16, 1, (28, 42, 90))
        _rect(g, 0, 15, 16, 1, (28, 42, 90))
        _rect(g, 0, 0, 1, 16, (28, 42, 90))
        _rect(g, 15, 0, 1, 16, (28, 42, 90))
        head_idx = (f * 3) % n
        food = path[(head_idx + 12) % n]
        _dot(g, food[0], food[1], (255, 65, 95))
        for k in range(7):
            bx, by = path[(head_idx - k) % n]
            _dot(g, bx, by, (0, 245, 255) if k == 0 else (55, 235 - k * 20, 110))
        frames.append((_pack(g), 140))
    return frames


def render_ai_tetris() -> list[tuple[bytes, int]]:
    palette = [(0, 0, 0), (0, 235, 255), (255, 220, 60), (255, 85, 190), (80, 240, 110), (255, 135, 50)]
    base = [
        "1122033445",
        "1122334455",
        "0220300455",
    ]
    frames = []
    for f in range(12):
        g = _blank((6, 6, 14))
        _rect(g, 2, 0, 1, 16, (68, 68, 86))
        _rect(g, 13, 0, 1, 16, (68, 68, 86))
        _rect(g, 2, 15, 12, 1, (68, 68, 86))
        for ry, row in enumerate(base):
            for rx, ch in enumerate(row):
                v = int(ch)
                if v:
                    _dot(g, 3 + rx, 12 + ry, palette[v])
        py = min(11, f)
        if f >= 10:
            _rect(g, 3, 13, 10, 1, (255, 255, 255))
        else:
            for dx, dy in [(0, 0), (1, 0), (2, 0), (1, 1)]:
                _dot(g, 6 + dx, py + dy, (0, 235, 255))
        frames.append((_pack(g), 170))
    return frames


def render_ai_breakout() -> list[tuple[bytes, int]]:
    colors = [(255, 70, 95), (255, 215, 55), (75, 235, 115), (65, 225, 255)]
    frames = []
    for f in range(16):
        g = _blank((4, 4, 12))
        for r in range(4):
            for c in range(4):
                if (r == 3 and c == 1 and f >= 6) or (r == 2 and c == 2 and f >= 12):
                    continue
                _rect(g, c * 4, 1 + r * 2, 3, 1, colors[r])
        bx = int(7.5 + math.sin(f / 16 * math.tau * 1.5) * 6.0)
        by = int(6.5 + abs(math.cos(f / 16 * math.tau)) * 7.2)
        px = max(0, min(11, bx - 2))
        _rect(g, px, 15, 5, 1, (85, 235, 255))
        _dot(g, bx, by, (255, 255, 255))
        frames.append((_pack(g), 120))
    return frames


def render_ai_pong() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(16):
        g = _blank((6, 6, 16))
        for y in range(0, 16, 2):
            _dot(g, 7, y, (38, 38, 56))
        bx = int(1 + abs(((f * 2) % 28) - 14))
        by = int(1 + abs(((f * 3 + 4) % 26) - 13))
        p1 = max(1, min(14, by if bx < 8 else 7))
        p2 = max(1, min(14, by if bx >= 8 else 8))
        for d in (-1, 0, 1):
            _dot(g, 0, p1 + d, (0, 235, 255))
            _dot(g, 15, p2 + d, (255, 95, 195))
        _dot(g, bx, by, (255, 255, 255))
        frames.append((_pack(g), 110))
    return frames


def render_ghostface() -> list[tuple[bytes, int]]:
    mask = ["....######....", "..##########..", ".############."] + ["##############"] * 10
    frames = []
    for f in range(12):
        g = _blank((6, 6, 18))
        for y, row in enumerate(mask):
            for x, ch in enumerate(row):
                if ch == "#":
                    _dot(g, 1 + x, 1 + y, (255, 110, 195))
        for x in range(1, 15):
            if (x + f) % 5 < 3:
                _dot(g, x, 14, (255, 110, 195))
        dx = 0 if f in (0, 1, 2) else (2 if f in (6, 7, 8) else 1)
        blink = f == 5
        for ex in (3, 9):
            if blink:
                _rect(g, ex, 7, 4, 1, (24, 16, 36))
            else:
                _rect(g, ex, 5, 4, 4, (255, 255, 255))
                _rect(g, ex + dx, 6, 2, 2, (20, 20, 40))
        frames.append((_pack(g), 220))
    return frames


def render_shades_girl() -> list[tuple[bytes, int]]:
    base = [
        "....HHHHHHHH....",
        "..HHHHHHHHHHHH..",
        ".HHHHhhhhhhHHHH.",
        ".HHHhssssssHHHH.",
        ".HHhssssssssHHH.",
        ".HHhggggggggghH.",
        ".HgwwwwggwwwwgH.",
        ".HgwwwwggwwwwgH.",
        ".HhssssnnsssshH.",
        ".HHsssssnnssssHH",
        ".HHsssssssssssH.",
        ".HHsssmmmmsssHH.",
        ".HHHssssssssHHH.",
        ".HHHHssssssHHHH.",
        ".HHHHWWWWWWHHHH.",
        ".HHHWWWWWWWWHHH.",
    ]
    pal = {
        "h": (110, 52, 18), "H": (188, 98, 38), "s": (248, 210, 184), "g": (26, 26, 30),
        "w": (16, 16, 28), "n": (212, 164, 138), "m": (225, 95, 115), "W": (240, 236, 235),
    }
    frames = []
    for f in range(8):
        g = _blank((28, 16, 38))
        for y, row in enumerate(base):
            for x, ch in enumerate(row):
                if ch in pal:
                    _dot(g, x, y, pal[ch])
        gx = 3 + (f % 4)
        _dot(g, gx, 6, (255, 255, 255))
        _dot(g, 9 + (f % 4), 6, (255, 255, 255))
        frames.append((_pack(g), 240))
    return frames


def _render_pet(mood: str) -> list[tuple[bytes, int]]:
    coral = (255, 115, 78) if mood == "happy" else (180, 72, 48)
    frames = []
    for f in range(8):
        g = _blank((14, 10, 24))
        dy = (-1 if f % 4 in (1, 2) else 0) if mood == "happy" else 1
        _rect(g, 2, 2 + dy, 12, 9, coral)
        _rect(g, 1, 3 + dy, 14, 7, coral)
        for lx in (2, 5, 9, 12):
            _rect(g, lx, 11 + dy, 2, 2, coral)
        if mood == "happy":
            _rect(g, 4, 5 + dy, 2, 2, (16, 10, 20))
            _rect(g, 10, 5 + dy, 2, 2, (16, 10, 20))
            _rect(g, 6, 8 + dy, 4, 1, (255, 230, 175))
            if f % 2 == 0:
                _dot(g, 1, 1, (255, 235, 120))
                _dot(g, 14, 2, (255, 155, 210))
        else:
            _rect(g, 4, 6 + dy, 2, 1, (16, 10, 20))
            _rect(g, 10, 6 + dy, 2, 1, (16, 10, 20))
            zx = 12 - (f % 2)
            zy = max(0, 3 - (f % 4))
            _dot(g, zx, zy, (175, 225, 255))
            _dot(g, zx + 1, zy, (175, 225, 255))
            _dot(g, zx, zy + 1, (175, 225, 255))
        frames.append((_pack(g), 260))
    return frames


def _render_tixy(mode: str) -> list[tuple[bytes, int]]:
    frames = []
    for f in range(16):
        t = f / 16 * math.tau
        g = _blank((4, 4, 10))
        for y in range(16):
            for x in range(16):
                dx, dy = x - 7.5, y - 7.5
                d = math.hypot(dx, dy)
                if mode == "rings":
                    v = math.sin(d - t * 1.0)
                elif mode == "spiral":
                    v = math.sin(math.atan2(dy, dx) * 3 + d * 0.7 - t)
                else:
                    nx, ny = (x - 7.5) / 6.0, (6.5 - y) / 5.5
                    s = 0.85 + 0.2 * math.sin(t)
                    nx, ny = nx / s, ny / s
                    v = -((nx * nx + ny * ny - 1) ** 3 - nx * nx * (ny ** 3))
                if v > 0.05:
                    g[y * 16 + x] = _hsv(0.55 if mode == "rings" else (0.78 if mode == "spiral" else 0.92), 0.85, min(1.0, v))
                elif v < -0.05 and mode != "heart":
                    g[y * 16 + x] = _hsv(0.95 if mode == "rings" else 0.48, 0.9, min(1.0, -v))
        frames.append((_pack(g), 115))
    return frames


class _MemStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _get_ram_pct() -> int:
    try:
        ms = _MemStatus()
        ms.dwLength = ctypes.sizeof(_MemStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        return int(ms.dwMemoryLoad)
    except Exception:
        return 42


def render_pc_monitor() -> list[tuple[bytes, int]]:
    ram = _get_ram_pct()
    frames = []
    for f in range(8):
        g = _blank((6, 8, 18))
        cpu = max(8, min(95, 28 + int(math.sin(f * 0.9) * 18) + (f % 3) * 8))
        # CPU bars (top half)
        for x in range(16):
            h = max(1, min(6, int((cpu / 100) * 6 + math.sin(x * 0.7 + f) * 1.4)))
            col = (70, 240, 145) if h <= 3 else ((255, 215, 70) if h <= 5 else (255, 85, 115))
            for y in range(6 - h, 6):
                _dot(g, x, y, col)
        # RAM bar (bottom)
        filled = max(1, round(16 * ram / 100))
        rcol = (0, 220, 255) if ram < 75 else ((255, 185, 55) if ram < 90 else (255, 75, 95))
        _rect(g, 0, 9, 16, 4, (28, 32, 52))
        _rect(g, 0, 9, filled, 4, rcol)
        # Pulse dot
        _dot(g, f * 2 % 16, 15, (255, 120, 200))
        frames.append((_pack(g), 220))
    return frames


GITHUB_THEMES: dict[str, tuple[str, str, str, Callable[[], list[tuple[bytes, int]]]]] = {
    "hd_clear_day": ("Солнце HD", "☀️", "weather_hd", lambda: _load_hd_sprite("clear-day", 120)),
    "hd_clear_night": ("Ночь HD", "🌌", "weather_hd", lambda: _load_hd_sprite("clear-night", 120)),
    "hd_partly_day": ("Облачно HD", "⛅", "weather_hd", lambda: _load_hd_sprite("partly-cloudy-day", 120)),
    "hd_partly_night": ("Лунные облака", "🌙", "weather_hd", lambda: _load_hd_sprite("partly-cloudy-night", 120)),
    "hd_cloudy": ("Тучки HD", "☁️", "weather_hd", lambda: _load_hd_sprite("cloudy", 120)),
    "hd_rain": ("Ливень HD", "🌧️", "weather_hd", lambda: _load_hd_sprite("rain", 110)),
    "hd_snow": ("Снег HD", "❄️", "weather_hd", lambda: _load_hd_sprite("snow", 130)),
    "hd_fog": ("Туман HD", "🌫️", "weather_hd", lambda: _load_hd_sprite("fog", 130)),
    "hd_wind": ("Ветер HD", "💨", "weather_hd", lambda: _load_hd_sprite("wind", 115)),
    "hd_raspberry": ("Малинка HD", "🍓", "cute", lambda: _load_hd_sprite("raspberry", 120)),
    "plasma": ("Плазма", "🌈", "demoscene", render_plasma),
    "life": ("Игра Жизнь", "🧬", "demoscene", render_life),
    "matrix_rain": ("Матрица", "💚", "demoscene", render_matrix_rain),
    "hyperspace": ("Гиперпрыжок", "🚀", "demoscene", render_hyperspace),
    "tunnel": ("Туннель", "🌀", "demoscene", render_tunnel),
    "synapses": ("Нейросеть", "⚡", "demoscene", render_synapses),
    "ai_snake": ("Змейка AI", "🐍", "arcade", render_ai_snake),
    "ai_tetris": ("Тетрис AI", "🧱", "arcade", render_ai_tetris),
    "ai_breakout": ("Арканоид AI", "🏓", "arcade", render_ai_breakout),
    "ai_pong": ("Понг AI", "🎮", "arcade", render_ai_pong),
    "ghostface": ("Пинки", "👻", "arcade", render_ghostface),
    "shades_girl": ("В очках", "😎", "cute", render_shades_girl),
    "pet_happy": ("Питомец", "🧡", "cute", lambda: _render_pet("happy")),
    "pet_sleep": ("Спит Zzz", "💤", "cozy", lambda: _render_pet("sleep")),
    "tixy_rings": ("Кольца Tixy", "⭕", "demoscene", lambda: _render_tixy("rings")),
    "tixy_spiral": ("Спираль Tixy", "🍥", "demoscene", lambda: _render_tixy("spiral")),
    "tixy_heart": ("Пульс Tixy", "💓", "demoscene", lambda: _render_tixy("heart")),
    "pc_monitor": ("CPU / RAM", "📊", "cozy", render_pc_monitor),
}
