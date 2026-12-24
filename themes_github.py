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
        "1122003445",
        "1122334455",
        "0220300455",
    ]
    frames = []
    for f in range(12):
        g = _blank((6, 6, 16))
        _rect(g, 2, 0, 1, 16, (72, 72, 108))
        _rect(g, 13, 0, 1, 16, (72, 72, 108))
        _rect(g, 2, 15, 12, 1, (72, 72, 108))
        for ry, row in enumerate(base):
            for rx, ch in enumerate(row):
                v = int(ch)
                if v:
                    _dot(g, 3 + rx, 12 + ry, palette[v])
        if f >= 9:
            col = (255, 255, 255) if f % 2 == 1 else (255, 105, 220)
            _rect(g, 3, 13, 10, 1, col)
            _rect(g, 3, 12, 10, 1, (100, 245, 255))
        else:
            py = f + 1
            for dx, dy in [(0, 0), (1, 0), (2, 0), (3, 0), (1, 1)]:
                _dot(g, 5 + dx, py + dy, (0, 245, 255) if (f % 2 == 0) else (255, 225, 65))
            # Side preview piece
            _rect(g, 0, (f * 2) % 14, 1, 2, (255, 85, 190))
            _rect(g, 15, (14 - f * 2) % 14, 1, 2, (80, 240, 110))
        frames.append((_pack(g), 130))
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

# === CURATED_SPRITE_PACKS ===
from themes_glam import decode_pack as _decode_pack  # noqa: E402
_GH_PACKS: dict[str, tuple[int, str]] = {
    "hd_clear_day": (130, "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"),
    "hd_clear_night": (140, "eNrVlkur5EQUx/N+v9PV6XR3Op2qyrPTNyoiuBAVEUXRxejKhYwI4t4RhNk4yOhCcaErcSG+QAQ3gitXLgQ/gB9C3M8gzmA8laTvvX0ZRFBwPHQu9T9VNzm/U5VzYt3DcdzKk958xfvyneq7Tx/tb17q+8t9/+oDudXfeKzvr/S33+hvXun7a33/fn/73b7/pO+/7n+/1N96qe+f+enHt55+8r5bP5P+l33/x/2//Xqlv9GalsdxdpRRjtM5TuCU9eqRFx68+vG9r3348PWvHn/7i4euffbEe988+8G37eWrr19/8fLnP3Cc8vzLTz330fccM14QRYHnJuMlWVFVRZZGj6arhgmmKrrGZnXVsh0w21J0WCEplut5vu95thpIMB3arut7lu+6RqDzwiy0kSYZsjef26EuiDPVDCXkRT4Sw1AXxVloLGTfjTx7IcuxKMSyYdtLK1zapirHAr/QQ8OWwGy43YLnxJg5VN1QAz0WIZ4o1oMwkEOQEYtYi+JYB1utIm3kEaMVWCSeEQpgp+pf4w/vyK/a87lryZKGJn5bRL63QJJ64Nd14Pft6P/O/1/v/+qu5P/b+3+3nP/1MT8vH/EnunLELx6ff5g+4p/D/p/nn1/gn5/nD2NxowcDvzXxJ4vZMb8w8Fun/MlF/nW0OuZP/4p/yyybM/7tZAkmlqrCZo6ejObItG3bUHWNzdKiRI7nObYB/NstzoscTfuvSLC6rCrk+5ACx4QFm7KssYbMEM0lN5wJGHQz95yFt5OMcCZiUtYt8rwIXDLkY0MI/L8H7ws8MIiFjJIyRwj4XXjegt9iQgiyl7oBMhYhnoZSpCgzZeAf4qVFPAMF/BMPRSP/gTDDjH8Y7vfpfp9hfCJowxCurIEQKgv4QYBkqspbCEfbpymTddfVtQsJ4dM9HiQ4WsdQJFhdDLJqK2TDiYH0dHhNq5KmJ44K/KAJrmpa4Z2pAn+e123b1k3XogA05IvdLy+7ejnyl0XVNWCtqcxW/B6XpKhq0uRICWJxn0KCSFmAM5wBP4uXEgq/XRxH2gjQkJKQBfBPgCMvPwwTZqAxzpLJsgZCqKqyGT0bUjODHJANmyV11Q3ARV6sk6QB2XZtOzhOYLpiuWD8dVWSDc6rDnOMn8N1WcwhXV3RdB2tm6IryxM2P/G39aCH/FXwt64ImbPzVHcU+OuqIIRPcF6yW9BBnkA8wF9UBUsBJWsWLwVawnIwxMt4SMmsWR8IN7hp8DiZpvAb+YchXJummPhBJKlWnPKDI+F3+YG/oFmSSuf4K5xqKIezceCnmQD6jL/ciG0O/PWBHzN9xk+wsCsZf8H4AXCjSeSUHwizVCzO8eMU4gH+YuSHeCBeMvFD9geA9YE/mwDTkX8Y7plpAuPfT8ZLAcqrnEweLTDMOq+qoqLMAeXQRBAcPD9nDkk1HX98A8oc7zWob46HIClFNfAHhrPTUEcaDsN+bsTAcGXJb5saFzUAsH6gB6AZP2hBV0zXaUuW9ILQjbaCBR47/1Ve0ibbi3qgoqqgTBIM8Szi2bIsCcMfAoT6r5PxHRgBeHElQRUhzRnhxAv0UAHH+r/JhiFcwA/lzypwAmLLaVD/WflbAi6US+h/EKAH9b8lNNmy/udA+YMCiGiJWXu0l8h3LB9ZLaUJ9D8X+A0Z8RKidDPwSr4feUhfEgr8oSkHvhl5rr6kFAsxJMhxl0vXsdl6fjVTDAfqH7ItQpsE+p+sGK6hmypM46n/KWEYznYwvd0e+l8cURYv4xnq/6JosglwqP944v1H/T+98P23G/v/kvW/JWtYwB+6Ox5ZwL+D/gf8oR1JPtR7aQExz4f+L8PHn+cu5CCeD/0f8CEB8D2hb4b+7w78RhBHydD/Vej/Jut/wqH/h2P/S4/7P3/c/7d36P9/AlYVM7k="),
    "hd_partly_day": (135, "eNqd1smO40QYAOC/ylVOXE7HjmNXvMVDlo6d7qSbKxfgxpVnQHCEAxISwwVpEBKcGF6AF5gzR54AbjzAgAQSnEAjGEYMo+Kv8hKnFwZwS63YcZx89W81ehHAB/BsNj6djd5/jX19Fx58QJ9+RcAKAYKXTv3HX4D68XX1M1XfwsPvvvnywadvvvcxwEQ9JEqpx0qNx/LJ0x8eKfWHUr8p9eorLwNMnyj1zr3P73/y1qNnCkj4/TP1i1Jv37sPEAGMP3tj9pdSvyvF4eTXZ0r9efcnpQDCdz/8CMxBCHRH/3V7hVrtZfyhDIDb5PDegBHOYGg5zSVmDwa2cBnoeywm2OhkfDLw/AkJAhAud0/G42kYhaEP+BEiB+PxaBYnaRpmTk5A8OksTebzeRoWMAQxuOMlc/xL0tCT4Ig7YYpv6hui8IVsAUW4XK5Wy1WUrpbzSUDkpCjW6wKPdTEZwrUjWOSn3RH8Kz9Y8uAXFmwQ190tBkJy4Vhi0Tys1H7mCuPfWFbnD7R/0Pgr9Afot0Ttj7Zx7Q+O/ES63NNnjT8QozBu/VWK/knr366Wyf/1H2mvhR+0pblOLMAg0sPbtnsmOJWlOK1vtnjt7zIE/dMT1/fxx+j429o/DvHwhk4gGRtMtX+7PQ8nzkI/sPP76Aeb7yrj34ZeBoE8+JMqnJySSbVH/36v/fMigOEE+a1f3uQ/8JuQXQ/5cfil1VsWfGFz/LepzyjmPrOBceuivlDyEv22rb+qzgcdf174lxg9sEpm/DPtl0GA66H9XhzH52HhXBi/F2seenWBCHtn0j/ZVssMHOKGq0Qvh16D8NIh2ergj338YcZvjmJ9gx/yi/bIL5xb/aT3StDjrHAZlkTtR5AFNgPOHUc/jGxc4+ei9hOgtvGv/UL7iRCdfykDB+tB+3fxFv1+cEGktKd4ZtJ7qb/grNzNI70CURJj/Ek5WyVtAoS+A5lOfvRvo3i58vArss6/LrIb8jm/yK/6r+PJocFhiR/fIV1sAaK5QwhKuaBumQ+N3xqUJv66QhyzeLV/UvvhjA6030P/eYZ+t/Wn56Hn5FII9Ke1/9yUL9tVtT+qJvgAgb2ia4B+YPz7eL9M0b9ftn6d/bf5uwaQL5xbw3/wg5Rw1B91bYt2TTAPBJfYBHMTf2ADgX5uGqT2k7LzZ3VBGP8O/UkGueQm/3db489zYTN7OjL+ZJ6a9BWjamsqAP05BEMv3HZ+D6OxjLV/j/699pMrfvgnf36Ln/TT39LU7sKG8BJo2ayJ/ldyWrqLejGx/C3tF41fNzzjv2zyv/G38Sd1/9vFaR1/zIej+OP9ohd/54of87/xH8W/aPrfc/1OayBX0r93tqH9C1jQONqE3Vshzii3wQl0dCljVPst0vTHsvH7nl/76/yf4QDU9Q/UzD/M/0jX/0K6rq7/qK1/Kqxsl9T+eaw5clltu/ovMNxxW/+rXv3/Bz8h11tA/5RqPT20A5x22PHIpr3HcoU0GwLjFxbV88+SdYOk3C37fmwctb+KTf/HO7TfQ7Hu/4sNd4/6P65ntoua/r83/j2mQ9f/c5L15l/qQ5D35t/N/b8bgE38r5YAuZ4NtDfwGdMd8OBnLhWubMcdIVL7ca6f1YvDzf7H9bxLPf9BMOMP0xXO/yDQ9VDv/+b1/Bcc9z+N3wdcD17uosP8x35fJdFh/i9Is/8x/qgIgufO/8P4z9st2/EGiFzdD2EL6F3BgYcdsN0ObYjLseibajdkE3+bm49iP6v9O8/s/6jd7P/iCovXfKTxR/X+j7Lj/a/t3vGiw/7PsSZd+SdVhPu/dc+P+z+Qff/wefufvwFLaurJ"),
    "hd_cloudy": (135, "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"),
    "hd_snow": (125, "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"),
    "hd_raspberry": (115, "eNrtlLuu60QUhpdvseNL7PHdjsdje+xsJ3Z26Cl4BUCngifgEejQKZGQzguwJSRAdDwAHUh0iOJ0FJS08AZmzTj7QgMFp4Cj4yLJ3Jz5/v9fy33LADABNgAewBbgNEHjKy++U559oNy9hB8/TL4F5z0wvvkNvvwFPvlUW6BcYvtXcO6+V776GZbLzXL3fAnMz3+Cr1/CZ18Yi0+WY7d4+sdgLhAtjrq8fVrefWcBZQF3+ejZYhkm/qbxohl/lM7C89+fv89xJkt+iLegAD6qCo+PKqY0ZR3ohgagbHBdkXvwXZplbm3HxY04tkzD9HZ+QEioiYlNFO/ibWwnKck0ccT38iLPy31FaQ0arhdxvLVZ1bQdXgIsD4de2adtMhxuQPV3221p2z2hlDc16H5kezbrRtJl7XDUVOPE7LFJW5JOycxqAIcOXcM54ZQeAwd0jQ8d74aGpEkf1Hilc3g8tF3PboMg1FRxxzrsjywMQ+csRqq60l+JN/LDsgS2mDVLbVMWXnTC3Tru3kRm5MXRiU2kxh0KGB4SFbvT0B1c0BXwd0hU2oSMNFMU2MjVkrVVlpAzCublsbnN+2Fo0hFFtOLSs29J33CSERwbp33U9mkydVmWCcXCfTvRbprSZhhC0FW3SbtmzAg/JEmv4QXqAyFpy4eBM4a31sFlLAhYVTHUQ1gI4NaOE/bM0SXp1VpNk24burDVsgy5U9XL3DLKYpfbCKyICWtXeMIyQpEPpzaxQPJs/MOzPIAWFqZ9mhKSYXaMXVwUOzOoxqYhri4CEJeR2c9DM4816mMLR0lPCenGGv1hpNxPKammjEtJm2ogWdcMKa9QIAQWi2PW0CZNanH7mvNh5m13uEWDxQQCsz4Zeha4K7Di1iHrg8CRiCvwuXbch4jrD/kGqzTQ79I0N2Kjqm782MdIRzYLz+tJCx0uoom1meDFBCBvvjWrdKJCf99D4Nzec0II8mww/vnWswPMIKFCj3JX2uXpdhYW4fELy+0+uW14Nk0HNNjZt5jobhoQMRO8NO04p1WaVVUo7uRMpJsbyvk8XGR5On3V8XY+7FeDVXBDhO3Q9vqe91yHj/ygCA63dp8Uub7WvS4qWPKXG/EmwV+s/L1z5fcl/7hP6FlsMPJ7/jEU9SQq/Cl/IflPleAPscKv/NUsKhOPXxiGKdkjfyX5Q8nfSn4ZcJFmTpOUVtNFwIQVwYLGIk8HR/BrTp8I/uPKj5lGfvbIr0r+/gm/yL32F37lyq+CYShrkejrt+9LOfyz1BH9K/zI88ykX+MgeGMpR4tyoLBGLIZCDkJ15SEODBsSxvlRjrmROPdyTAOfuxBWOWQcsGNcHuMwzqShjpAjk3EYZ9oNMg6XilRzlnEux6qiO/2IFZMmxz68l+MYBG1wrX8ph+v0jDma+iAH6nF+qI3/Uv/P/7n/0/9n/29f0/6/e9P/3/T/V9L/s9el/5uvtv8f/q7/3/yb/v8n9rDwrQ=="),
    "shades_girl": (120, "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"),
    "ghostface": (120, "eNq9VjuP7EgVLr/t40fZ5XKPPX519XjabtvTTUhAQkJMgogJSCAjWYmQH0AAPwBWC/8ALT9gSZdoEUJXgpV4CLga7V7dB2gvo+GU7e7pGV0CJESpr+d+p+pUna9OVX3H+xIhJiGOrSU//uGPfv3xx8+ePfvVRx998+vfIMTatV++v79//c9/vHr56s3r1xe8+8uf/vji5cvnz59//tln3/7Wd7/6la/99CcffH57+/73f/CbTz55+8UX9/d3v/zZz//w6afvfe+9Fy9e3N3dvXn79vb2lhDjz/F3CIH7f90R4v79r38jJHr15s2Hv/iQEJ8Q+/e//R0hnBBGCFGIqumGaREbAbEV4hjgej5otiItSkAhjHxgEOMIk5NkdZFml3nmF7ajQ66GulVmvuVXNU/ArHWvAlgDgB+ltcm9UGhanudJqTNRccINsDZXV1d8ozOcrCElGBbiq+SaOmTbKPwybBHma2Z2im0TNWKheXVF2UrDUPGXgAhX1a5oraaR2MkY24kibbnsn2ZsC8NIi74cyMSvpIiNwuu7mSLheWqYidUQe7PZkM0miLVY3UgwYv+oiboGg29sMm7wgwuKlmaegyPjwLYAQgHQ1v1GjUHbpJkGcJNDmyE02nIXxQDmBbSeZtASmKjBW2fAqlaA1mhCCIo7EoqKtsne3pR1FFI9rJiIymajbDhEInQZE8zYb0Z7E0SVQMCE6BFhkH0dMcZC2sYy4lE6sKpqU1oGGC7aNIjaIk1TSgNJzx4SURgFLUxrJDNfK+l7zTogaJpmO2ybYWiObYv/hum3wH1ppj1fDIMS6AA1QDkbhqYHUYUsBD7Mk5jAfN9n0M/+nEKF2POZZclJrKkbB7B5Dj51+ztGe0uu7dTV3O9ZUxjmMr4VsZy/s5LZwWDWHF5n1Mx3qdEmsYMeOCPuNcV8t8BnItxglNIoneaXBrXszaQMJOy6bo/t0J3afvqeDIeOJ0l8Muw7TDZArx4WQwmu6+JlWfx4XWd17YK+OBTg1hL3Sz+V3XUG1oJ1QOzXR/fOxPF+lhyOEWmQ+QbEx+7OQX+NOyeM60MfPIS772JdoHv3EH8XPKATv1M3tv30mb5zU4NAPVn2ey2Nsra3TgMTl+EBADNYDAdOWe26UAT7xaB5HrKC/ujB5SXIsrUzz3hwKINLnMJasKpXdQ5mFh8WQym9V+AsGNeUK2qHhyB5WTpn8HAicjj5POl9Z+v+Z+1sz6cj1Z2nAFvg7E+Ql7Gjl50qR+F2myCvVJloc35KigcYfB/KspTYvPFvbiBzixaPEeIezBt5bITBYoktqLMMf7Tq1eMRxWOCd8RZMm7pbl0ZSbAkH78O54H8j23jK28P6mDboz210Q60tEjLbjYoYyDloAZTVcZpdI7RhhmFRHoqduBe8xZMCzIH0YDPY3YjrwiGPw72MMbAsovSKqq6x8kHO8bnu3TKXchEv7fHIPWYh+y9sCqgH2ytDvE5qVhYeWYC8WCkZiZCbMxLbC0eitgBib221WR8wWDjC+R5wih6R5URjgHNWnwA0jQrJR0FZarF579o+2CmZKuamepJPNijbM04bvfTnwU6iY4v3mTYKs0YZ7j5GdJpRgW7+XVWCxdD5og0ZzRbS8sgpmCOSYyXMUsvkhZyPxNc9CakUizWa8iEKEDjososp7y4sIJ85xnO6PSQSz28CmirBeMw4g3vJU6v9UYur1KvnvRwlTRbDGhEOaJ5vqJRvB2maOsqXK/bVFhT+NuxhIjepEZhaurMp6S0KArK+r0iDcrIE1OX+jcqKPcKmV54a1LPSVDxUZKnTxpURwkK8FD/Q7Ckthao/6W+Rv13DVJqScijo/67XNdLoGF40n9IVN0XFxdJnmgx6r9wSNAf9T+d9T+G4lz/bY50EOqo/8Ok/y1qXa6Hgp30P0K+4SP9r1b/hf4rZ/p/Xv+MKP64JXP944E2Thsi659dtJvqH5ybP/AvtknsJqqH/NfIP3R50eu+7i/1zw7rHzwQIfLH+kfD+mflc2KlZ/wtsn3MXwpmHa6W+mfAdE38Zf0jHtU/4eP6J2T/mX9zxl+WN2R84D/O/Of8T7WPnDCd8o/LKbgAXieoRDjxx9K1H5OVVriXerYzmoCXmRPpHJ9rjvWfkxhapu8iHwUPwGO93/PaF0nem1hvpGyFR8jSgS/1nzBKMiD/lEv+2jVFApL/jk78K3O78N/lV1c34eos/3T1pP57B3/jHfkfn+R/fFL/2spU/15O9S855f9Y/zZK4pzXv2UCD/mvMq4buvso/7lVP6l/H/KvH8//ef27bf6/9e+/AQnRay8="),
    "pet_happy": (120, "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"),
    "pet_sleep": (125, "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"),
    "tixy_heart": (115, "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"),
}

def _pack_fn(_k: str):
    _d, _b = _GH_PACKS[_k]
    return lambda: _decode_pack(_k, _b, _d)

_GH_TITLES = {'hd_raspberry': ('Клубничка', '🍓'), 'ghostface': ('Призрак', '👻'), 'pet_happy': ('Единорог', '🦄'), 'pet_sleep': ('Панда', '🐼'), 'tixy_heart': ('Огонь любви', '🔥')}
for _tid in _GH_PACKS:
    if _tid in GITHUB_THEMES:
        _t, _e, _c, _ = GITHUB_THEMES[_tid]
        if _tid in _GH_TITLES:
            _t, _e = _GH_TITLES[_tid]
        GITHUB_THEMES[_tid] = (_t, _e, _c, _pack_fn(_tid))

# === V15_EXPANDED_PACKS ===
_GH_V15_PACKS: dict[str, tuple[str, str, str, int, str]] = {
    "sailor_mercury": ("Сейлор Меркурий", "💧", "glam", 125, "eNrtljGvrEQUxwcYBtgBdpdlgWUYhoGFXViYZ160Uit7CxMrY3dN3hewM5q81sLYmGgsba3tLK2tbKz9Hh527y7c93zm5mmnZ8ks/zlnzpzfMIFZvIFIiqzMsGMNJ5rFrHc/sd//3MzeonffDx891wlznn5QHd7+8sO7PhRf//grMqKPP/th994znWyIQZHJEH9n/elP2uakWbFmcewWyNyVX/y8YE+RESO8y+++efPb39Pv/kDGLnn+S/rVbwi5iGSahhGY4SJ3j/QE6RGyNui1TDtfM9ONuRebxLRuEZph2o5jL25ug7qeNwUskO8tl940AK9A67d0GLlLbx1MbsPzPc9b4GvAmMDboFsJxsIPfR8Zr67fAEP/wF7if5Bua1BiRsYUTG3ixMl1iIYs4Kf0qvGL/IuR391d+TD2197SQemEO/KzG+CZ30e7Gf8mfCR/9jjbai/2zDo0bDD2wEmJbabbayDlthPY9H6IlplL4HfzDF8CjMxfAj+76gwvQAdZeps8i7z10sdXv5HpwOtnkx754W/SYegbxqtxRv7LnThbMbWpljsyJnbsuIgJgdKgLMuqqqB10r0oGK9jOppseC72Iq9rS2wOB1HYjSOQCCr7uGu77iRoFWMhZGXjVRtCh1VVoGljYtR28HObugcte6GdujY85E18FEVPqBCbrt2JHa8TKKiHudouPBzpRe+FLA8dISRuJIOSi6JPVq3ZSF5SKPBiG02a8KZJL1yF+AsrjgO0KtMUJZKynOYqVUrAK6VsylLWHHgHNQinrIkZN3HTlK4aFIsbUymV9JYtZTGopG4ShQ7QRWxyhISyiQ4d4CqzgnoVlg3tRusl6SHeauqkHXVLA00oiIrRaVyvQy8jyE+r2lLAv1IRNwuhGG8iBf4nA4ntoxIZ5C9gvUQR1wT8MB9VMKFaxQ3NBvDXNYHtR0nNXVUMGS3LpuGAVErgURqLHIcGNpcBY2q0bGz252u82as+imAl8LlnYIkDg2UgpZOzvcowrEcMiwEJeb8fVM5r8wjPKCIxzJcp2tTpqjtJXdlVADrhsTp1VmmdgBQywnpEXdgdOp2A3irYP1HbttRNiDTBD7smBf6TpHFML5rB+ugysJtRQz7zCY5sTpWVqOFSD+clT84c13odiw37/Y0HX/GuvNm9+H///7f3P/53TF88UPB0NzMdjrj6TI8LEM7iRzn5U9jTfBaOd2s4D2gzf1ByNp9wpbcP6wn1Rxb+Wp//7cvnn7kX9XD+uX3u0TYldmCTaQSG849r9tPxxR2/f9MAzDxvydDt+4/ytVx7bLG96BQ5a89Z52h7S+B43oPTiRXR/m/PL/h4f/snL+bWDQ=="),
    "sailor_mars": ("Сейлор Марс", "🔥", "glam", 125, "eNqtVs/u4zQQdtIkbdw0SdOmTtI2sZvGf5J0QcsBJI57QmKfYF9gV1x4BSQuSFw4wyNwgStXrjwEEkceAG6Mk7ZJ2f6gWu20ajL2zDf+Zsa18Yc+8gLke8iNUfoifB4i/3X58bfqo5eC//j609Nq9Vmm/vrlmxBtQhMsvXK2mpqOh2Y+WixQ4KPZAs3nyA2Ru0ZugLCP5j98vrOQ9efXh+8+SX5+ufjiuYMQCtDMQzibLH59hX9/g356Nf37++arF9Fvb9YemiI0maP5H18W6J4YBjJuR8wbbWJZlj0yd6aOYw0uhjVzZ/iqG2jueR5G9kWdWK43nUyu/ouZ67lz/6wFKJx6njv1B/yl67rRKB6yLGeCVsPIAq0N9B7FMP4TLp5Yk5G66vivzi4rZFuWOx/4IxNr/ushe0vgu75m0Ld0PizrwnDT8ydXfzsB+3S8IstxbGPgH7zFP3uU6fau2FvbuBmIb6eh/tbVwLYXFiRgsr2OYMd1rTOCvZ3u9sB/Ri7Qu7ygnutYk+2qH5ozTdhZX/DWB8dzD8vsGiCG+oejFRkOdOB2pC+228XNCo3tg0K0mFFskrOY5bF/OWbxZSytcHoxqCgXQgohuGRxRAhTnDGMMaMq1x4po0LkSghaYxJpj0MnGFSNwerDcq91qUQC9hig8lzlgouCdBHTFOBwWKVdvDLDkh0OqWRppvU4y5WOJxTuzCOCCw4IlB2vHAiJyehdhyFJORoipkmeEjMqy4hEZRJF92bNlBWcAueCYR0+EYqyqgR+XDESRVEBTATw51z0CdB0ZkxS3AEwfM6HbLr5XV4XUgvV/hmJGKs5l3Kn8wf4R7yTEuxZHz8C+nVds1rhJDnTp6LJ5Q39sURJkpRmVpIHpW3juG3LEn7uzoesLhgvaM1SnUWsRI0PTFGZ5xW4VELzhwaggicdAmb1zmW8rvr+4eJ0Aj6tbGjaav+G8o5/rtJj25lL2UjJWKUbpiW4y1hbl0TDxaZUDBKwU+yo69qaVa0DQn+Q+xlogUpsJg8mAMqflNABURzdn8c1hdUWs355WDc6w9XhIPIKXLBu5KZpci4kNC/0HYaC6oq1+yQjXUMUzbkHah5CeSqV6wzor8L9FoMIO8gCdJh5xJTzFPqlPOnoyVEqCmhM1SQuY8Crar3hOEueoN/VP86S+3Q37yRkvyfZ+R2eti7oM5T0Q1m3vw/leb7a92RZQ3GQJYEUDJYPSaFKBmm2CanU+7fhtA43HUIFDQX7KezRglDlsOFZrsJAT2dZV++c11k2rChIh/ekd0zGKx7bjsV+J9kul1t/pAPF06D3/JdXtedPLjo53Uzb/h7+EZcjtA3xT6cxvL28NfCXdrb07fchD95/Nm/ff67H7+p/7z/43/cfOO6sxTDtAsDsgmfD6V5Mp86zIV76geuS4bSHCxJ84Pn0aR88etX5Bz//xHo="),
    "sailor_jupiter": ("Сейлор Юпитер", "⚡", "glam", 125, "eNrlVruu3EQYnvHda+8xHo/H9/scX493ESEpEBKiQAJBGQoqEAUtFyGeAQmEKADxAClp8gKRqCjSUPAqKaDit9dnj/ckUlaBCj55Z/391+8fWxpvXkaGhkzdzhJmb19l5GN/+/W9TjB1ZOgbQw1l4Zcvv3jvlfHnX39DqoKpjRT5zlefI1VGuoo22sXdO7jJo88+xZGHLfOtP35/7eFD9tGHbz56VHz/XfD+/Q8eP7774IEsCAgjpEiCKCBNdt95W3jj9Xs//vDJkydIU5AqvfvtNz/99SfaqOhM4Of4BXHNJFlRVO1IdaDy5qaWKhmGKZ3wrSLfGPQL07Be2hxbS4q9Nc0bDaJkGoqonjSU1hJV9fmK/xGe2jdRvzW/vIqZ5lc2q2xZMSTpaFB1mN/YyMcSOlIMkRz9WDBh/tWAomnC/uFb8680qc6/Pf9/9flT12YqpZbnU40CcBBGlMVJquGJgjHLozwqokCdOcXUzS3KwiUeEtKU0iD2nZlrmlZ4tKyqqqRHzssKLHw2BDSNLkpTLKvLpYFvl6VYlpeHBIBTQjxVr7mm0bI6OmdA9Al3Soe+GGqAAz/sN/GBaaxu4yJKEhdT8FAnTpIo9pu0C+rZX9vedOf2qcumbMrgjg66W4TuoVwcFjBwnLC5dA2zw5X1HeQCrsrLSuiSsMFzPwB3uyL2cr/25/wgT9qqEmDXm1lAC3Wrqq7h35n6d60KFa9oncRTuJayq5KUZe14dn0Ka14dZ6HOLTcYyBlwsLMsz8JA3LFByB1duAU6DMkuF6pml8Dt7G9CC96Hvpn9sGS7sarGXTZzhzR91AsCLA2ZWjhW2u96uFLLOcSz3oWn0bPr+lFedF2XR4f6Dhl3hW8Vu5FcK7SOy6LQgevQfTFcL2cB2iBEhoGcFjjCskhmk8pf9Pl5GGeRV8A8iJA9EXZdXhW7DgRiMhm6oor7LAutRciQ9pkUJezQYU+yPPPGseuWelbvjSzPmz471GO7PudjGC71YD9jMuaW61nD8EyF+8k+DPvzJ/7/zD9w1/P5hIZxwjlME3YBCrI0bBFwsMVhmiZR4fXZfpgNPI07l/Ou4xPnmEcszVnAi9QCOiBcCD7MWEQNJnPpKKsqeKubKddqPSitlrzhc3obFSmMVrE2bskkgO95ZSdFkhQNBBDOks5vkt47lOIkaHuvt9sEz/IgIGhDT2cJO6iZeoQx5kLByBLQJswi3PL5wl3vEDbhBQ/Ap85/LDorpsuyIq2PJzj/pVWAKBuGvPpi0JXtVloZdBMOyOMBh5FrZKbhHjXgQIEPiBsRGPmiYGn4RJ961vn9N/LFxAQ="),
    "sparkles": ("Искры", "✨", "glam", 115, "eNq1VrmO7EQULbtcXrq8lpe23e19mdduj42EyBAxCQEiJ+IHSMiJyF7EB7xvIELiByAl4icIIIGIpqq89rxhkHjiSOPpW3XvuffYluvo7wFgJ4711acIQ/fHNyYCRAbkt++lD0q9jsjtVxwY7g+v5b9+wR+/f/jsI+t2Cz98dCFwiGp//YX1+0+2BIgI7DffBLcb3W1FQG5/KLc/ybdf6obs/fyd//knR0WguwICvgAIBK4CKIOHQCADXwaBJvoS8AFwBOCAFcL2U4QAQAktoayoAGgHvCTqhmICy3YAmRZcxSTAsz2wVIguAIpNOwTHeSUIo0McnubI0Y3ocE5iQ6f9tfRoSgcWn2lMgGnQjEyPDoeUjnEUcrsoZQD8SmF8lhGdKwkjkFYi6y9r+Vl0SQCsymTxcao/As2YBQnekc0JdQTusNML2Zh4i1OX5QdLSPVt+o9AVQxF3Ok/CoolM/1HtKtX7Hyn/8j1L4Tqoj90+HzOnX6fT8v0y4xcsoua65cYn+NT/Xq26keCxPSTTb+jPNEvzvrJc/obihNGzQ6nJnWbRvZOS0j1nxrsZw1bISeT6W8c22lavk80xXogYly08syQ4qaR7LyRZc5xgk0jRue4mHbJCYd+lFD9fijwfSE0oiQ5n42UxRlb86LEEHl3NXyF5LbJK71B8qmFUlQ05IF4lcX6nRotRW2DGuesNoTzQ16GFbc57VQ9LHruVpuWIhDkdoegTTG9wDXEihkEMKx5iAKuvxUMlsT2ZVWxIKL341U9l+j40nqx12ZoYsBtqxl2rK2MFn3giR1L1sSAijyhN8SYYwb1ECnqOhKCLX3eLWR8ARusQ2al1mg3s7bMMwOmqL1D1j6Hy9vAxaXcouvFyellRdZbcd/3u3w9LpZUul3kkR2HznUuyTz6aM+5dS0vrjDx5JXIt/qMJ1yKw56vvDgKzbtuLbFIF8vy8r+gpujqO2CvLreoqx1/n5F1RZyV/S5fir0ps+PFeZTQB9vNJThl+pWiK2tV5DydX035gsrirC4O7o6v7Bylu658NEVI9/PQlax+GV39TvgX/SXV35e7Pov+aVtc9fcCzdjpF3W3ZCU519/VptjP+rOX9XtP9MPuicIn8Tvqz6w9Q1er+b1+K6m5/qVrGBdb49KS+PtPN132fEuRfuoOktn1ZaoIXL9UibzaSrOSv0/GteQCe0ZA77fU3enF1lNdGr6bsMP4P78Qjyu6xxfQdY9wizKa26fXNS67wnENvFB0JfZ1NXbKbKXWsjAON7bpLck92M2xxw4EZYkZpErf9YedU6klH6GDE6OC70bO0icCsseXMaW3/4TA2X4j+mV183791qqQ/iVaW68rfW3F9LVZCjrcUr0tXBdaK4nihTGAHvve2+wGsJDGfkT1HxRv6dEWSWKYUzZd62CrVynjo6dRQS9lXVRmLU/nD59QNYR2fx5gCd7peXSelTkwjOwChzvAMJh/jYMqDwM9X6a8cXQldRhM2xmCdT8g9Lwj8lIckIH6n4EgVkHYSsr8z0LI/E/C/Y86jNgiqsTOf+Z/VDKoOU2RQ+Z/KH/g6rbTPgwD9T/DgEaBvjjnlMijV4msH3LDswlJMFiVyuah9QqfSTNcPu/omoRNQP3cvUCXX5/1g8KR+d/F/41jKjD/J4BxMoCiQZ3p5v9GlArjSP3fOPm/Ebho8r/j6v8I93/jTOis+p1x1Dzuf8/J2/5Xftv/mtz/utz/jZv/Jc/635ENv/q/e/87avz/32kuaVI="),
    "crystal_ball": ("Хрустальный шар", "🔮", "glam", 120, "eNrFls+LHEUUx6unu7Z///6xPT2z6a1sbe9UZqrbPyAEL948R4OSEBT3KAFBSPAQ9KA3f6An/wLBgwT0YAK5SY56ylFNgojmIOhBEdf3qrsnu1ETSFC/MFDfV2+63qdeNV3eE4TEhCQWqU49+fqp5umEbhOSXnj77rvv/Hzp4ndv7d+9cPrW51/98dOvB7e+Prj4zLcaSavs5IfXDy4/e/vNc98/f/aLT6/+9vL52+9/8vuL53+4cObOudPffPScuPHqGzc/uPHxez9eeekqIeH1fXHlBVgruvzUa9cu/fLKmS9vfnaHkODsyX1C/Gu3DwjxCHEJsQkhGpnoum5QGKA2iG5atuO4OgyV9fzADcPQwUBE4sQPLDeFQBaTaIPkXrGJ02GY5vAIapab00oFKpcCrmlONyvXrfAH7BT8tEK51QzW3MjXfppvaBGsPp1OZ7Oqmk0NWG5DJUBgNtU1KEjTIgygjTRNlT/fOlZvb2/NGVpG6PFeOxQMKJrPd0BzIyKDqAGio+v59aP8tr15mL8CuiP8yOeM/M59/ABziN+eblaDFP90ze8e5a/W/LP7+GezI/x2b+/xb28/Kj/nnHCq+DkazjWuWyhbh6GywO84jmVhIOJx6Qd1BgHbMnikceRHCxk5JEzsOkuzDCKZY1POY9tBq2THnNPNMB0DME+03AlTtXupk2sk4oYTVjM8L6EDz+eapjsz8K4L01AQ8OQO8ju70VD+mh8t43Rn5AcDioyRnw/q+dWQMcYZ1Xd3dcrQMEaYXjdNU1s6DJUN/AADBQY0ZhTKggoDdpztLRa9bWobEiZOs5ZFGYubxmmGmBUzRjMnq0LcH1gC1iR7TeoCfJo5tU04PB89Hjen1mE5QnJ1vFLbyqG7QBTllltNp9ZeNJSP578+tjUXaAWb9Pw7OxQMJhjqAMyNng/U86uhEIIJemI316ngAsXFiXqxWBSFrgJc7Aa+34D3cjBEGAvkxwTPEISLvaBOQ0cFTEiYNI3rho7asIQKETcZlK9wiyQWgqLHE+DURUkF41mThmidOjE5I0JvHDhAcNzKRBea4Dyv1emzkpxDQYxFe7WFs3Y0lA/8iwXwL9EuxcA/36FgMGHkZ2JQzz864FfnX7CBH/oPK26O/DoAp1la2XrP3/j+InPCwjb1nh/6n6WWH5jITxu0wFOUZqn4G+WhZH+l+HtfWKW/6vkx0ASlNfDX6iwVlrnmt2ogtmF64C+tsiwTM+Jr/qJYbM0lWikmx9f88qH8UsqlpCdy6D8MUExi/wsv0WGIdui/v8IAl9B/fwHt9oPSkJzJbeRvIOgHNiRMmv51KALPMqmU8fgy1JZdxlLS8d2wLNgfuWSKv3HQmnzJZc+PHiogkjHkVw03GRS0XG7kCTiwG2ypyp9vLRR/i7aV6/5PwGDCyN/zgXp+Ney6TnZUR/6ul+x0LwiClad3/ewuoHkrUA5m2RmwHQEmrFZGt5RdrZwKlJAwKUbrrzx4Zlx48Dj4Cz4h7jqqvEr3EpiXtYcBnF2Vy07A6pCBLljpYKW0Vx4GvJXZl8uHgMmHioEftDUf7FLxA/NkCCj++dzoRlHcgJ63bVvZ9t8/GKBEq5cFnC9Lh6GyUD34ssAAa40VbEcBKhOjZaK1g6BIPIwkNiRMSi8BAAh4SUnbNk4S8FB+kZRl3La0TIZ58LCmMFUC/D9JTCF5qycYAAfvf8tbIfJEqUxyAQVJqQ0BW5NSlT++/x3arr3X/xbxWjny93ygvv9q+Mj3n/TQ9//h95/++/6P95/p/3//eQT+I/e/9PH5q0P81WPw7/wr/A+4//21/9Xf8FdH+OFC86D+/1f8fwKsMDo7"),
    "party_popper": ("Хлопушка", "🎉", "glam", 110, "eNrNVruu5DQY9mTsxJkcnySTm8e5nNzsJOfsSdBWIC0djwANDSCkbXgARE1BgbQ9j4BWNDwGJWIlGhp6nuHwO5nMZQsKCpZ/RlG+/+b/s387vnmPIN9EPkWehbxXnxtvvkOvv7YY8XbIffpl++370avnu9++SIV58+s3+Q8f8Zeh9/QHe/r52dNf2evPrK9e7Evff3nPn2d7E+0NdEuQu0W3Jgoj5BnI+/DLT9PHDzBiz83g9xfCRC5G7ps2+/P7jzHyfvrxE4x8rKMgliF0g/6NbDZX0ID/5m37SbHdYEJMa1VQhO2dc0PYdlFsqH27c50bU6fRuTx/v3NdlywRFJEgILudc8SI2YHtk5Ac/VEU2Lbt26Z1LOrWB/OOraPHvk0SdC4wxlyPearu8B+IcYXiawUmYXSpsG8dgs8Kau9hts6K2A5MmIxkVfAgsMNdaK7+83QQl8Qr9m0txFrjzTCKeHz4D4X+49yYZnQ1O7Yb4osIDt0Rhuf5SIK9uwvP8xEFPrQT4ati5u+6pwjNH/5kxbFphhhHfM0nQNJMnCXLc9AIWsRYgP5OlJVXCMGcms/2hDet5xkyVot/w7y2a7uLDAnpnBazJkEa1Slz2rbvidt7otYKgTUGqcQAUDF/Rv19BaOBOQz2AML7UmSZNtuBT+5LkAeIlmAGRr4JWDAmIBr4kUjklaeSRAgcaCSUkN6zR6jbtqNMZLVOLZKdirEl5jJElkLxapyqfJpqr2smzCctZTWJrm0d2CmUp4xNdPKAcRhOU9Nz5wZcgHHX1bTo+3iiUVRrPFPaTfWEzYk1XQfATaYRfgzjeOp7a3I8ME/MDkOCy3hiFFLVU2QnDrT8NDm7sqzqiQSw2x2zrHKgWIF7QJKdo/mXUOmUBD7s7yTEORTO2WQG8wLbc/FhVO81JDAi7diUWFyD2UYdOrmc4USDepy5TmOdl/m4COb6eVflo6oprJkzNolKtLKuu9Yhrdv3irNxVGPT0sZp+5KqkeJYAm7azvG0KyN8rEeYQEBWvSQmBHvNWNNwW0MuTICvCbCB0ep6Of8IHou2rCDU8/vEBY/tqPnXIwn8ECaAyDHPweF0/oHrWLDxdP5B6jsvHOfzz4lhWCbHJImh9xPwpLDEtAaMF0L1yAqdQVTl3BrQE2Z8MFSRz12YSSE4BbUTi+PuwLFw3Xh+rTOmO0T2fSPiKJN3Cug6yyaIiN4UbaEfDDYS5AL+bXNHRXfDdQNj23FawjLpeZaCkY7nP4zl6XHh/E9cmBAqqKoepYDz39T8oRroCFGs/IW8uwN84i9lJlgojuf/3OEi3unz34N3mnWQvXGBv2YHnLxGM1NVpR6UFoopPIsTTrmEZ8xUOkNVwNsBKW1NU1DGXFtSQynwk9oJGW6jMJ/tKvWKVPVcMZYC/9BSbQfNoxMt3z8LeoY3SEnjyF91XaOkVMv3D9bba4vNo1Qrf6NodPRp/TXIK7XyZ1LmqizVkf9Ss5XM/OFNFp4uS6+/Lloq5qmNOhRDng9a0sFK4DEYVT48LJhrbBX6eSFIG7XKitP0MKsM+KdHN8mtxa4VsEUHPvM3rSHdDLwvwOX4/ZfGwDkErPwHuml0rpW/NdBGpsag+evvP2264uFxOPEfWEMh25k/gKoajvx1LQdUljN/XWPBZjrAH2qjcmgaXaC10pIDY4M805RDzC/xlUi5uBxF81/B1jraj4ptTOXCHxR6ruXKf2sMSQIOJ/6GpNsr/kOh8crfGpjme8G/K3I5nPt/Ow94wf/hoazm+4+ukUKVD3k+89cDFXRZznd4/zsUxdX9L4/p1f1vu97/Fv5L/Pn+t22Kx8PF/W/b0Lfvf1V+ef/bPFb52/e/d8Pf/d/cf/8GOhwOxg=="),
    "gem_stone": ("Кристалл", "💎", "glam", 115, "eNp9ljmv7EgVx8v7Wm7b5d3ltb13+T7EByAiReIjMCRISCQk5GhiBCIhJYMhGxIICBAjkhcQIERCOEgTgUYELPMYc8rd7dt3Zh7V13197G53/c/yO8f+EkIWQg5CJ4RwxL727R+9972f/c6Ivvybbfv9tn2wbYJ6/skfPvrrtv36zfb+J9v7/95+/sn222377kdb8q33vv6dd7dt+9W2/fLT7acfb/6PP66/8s4ft+37f9+++eftG6/f/ODDT/+ybf/ctnc+3L76wVb94r8//M/2etv+sW0IuX/btjf8xEYoeP1m+9O/4FwQ0W2JErzBISsqLEXmhiBpqm6YsAxdtSRBFG3sOCf3dPJ8EiARhRH2vFhPEjPNshzJ1CvKqqob3HrnrtfkjhSk64axnQpSFDKS+45Uhe5RSoYkRzPKs6ykxkh1bwzBnFGQ9S0s3VDAQJIIF9JoakwVzfsGhTnroqWx532/IABZGb3UFpzcdCCtxho6dMFZnj+Y/Cv3DzMmiey2BOn6Xw5D8ECowT24qyn6aIAHDEe1mCAyFbug33U9swtEgYWNrqcnXY992vUBYzYdcdf3BC94IOecqct0qbPeM5eGDLYmaV1NcQ8O8P0h1ZjI5L6vakobPOo5m+GV91kZTZdlDMFgcAR9t0xTo7CV7w72G/RP7aSy+bpfSVrBQfYqCHcdzKqwxu4m4z+Ss0Mm/wq73+UeONzCrkfO9Su5xg0migo1Qb/h6xW4mCGF6+cOMM/BilYFJ4l3isEBRtoFq4UNr0mzvnfG0SuKHIV4uUx91unxmBbqKqx2g6M6O8WJHtcrhEGrPcepmwYvLo8ZxMpLB9wuLeXZgeAIE0ifZQp3k19QPH2K1JsJW5xVPYJ0YEd0rbTRjnTg8Zdfxp9dtR6iH04ltMqhYqtKKK9giMiypwhW4xsqv2DZLewFO57je9mKLBXyFjfxaXTLvlCtUE89z0gJSeu+Pw/arCYeXZqyqoehO4cIcf24dcthGHSFZ7RV+/pI05ND7VVifK9ekiQjpU8aL0ZeIVBdxlOTH/pDMzGxcuifkapTGxLlLkNaU99i0qN++a36JemhKvb613IIvxLmUPw8PrZr+g13gQKEkOZXOHHotCxL5AVIENSmqI0JVlRlZ0UKPULK0luW1uyy3kZWNZAy1emEi6E4B/DwukhHX18MwEFlSVyuqYMH6pJUPGYgN/F1My5LcsQfbK8C2hzxH82UHPolUVDp0K3iXYggWekDDr5Av7T/3dPn+Ngt/zUuX+H8g2cxTT0ZvADGRZkFJgr2FHP+uU/RAPqREhl1GsdJfNn5l+sFqaoqxctEuj6b5QL80ZGkiSjgr1uRnAznEkpmSc5lJXO5vgfBHinpKp6kXC69TNHYlcFNv2Isy6W+mbBfQFC7kEy4JbzAVhs+vjLhiKPW1C/59xn9z/z7nH7E+Q9LVa71L1nKlf8m8B/gg2x8uvKfFgF8N48W98p/h+u33N0BZFza+Fz2mlaTM6m6wl8uAylKDaI7FBWJvRgX511/aHrDOI7U4frn/UI8tVNUd3f9kN1t2zzrn+1xAW/fC56X0LR0zwkP/G/c/8v/5/gz9szJK/9Flj/wH6oq9A3Of3PnPwDfvPY/1+iCmfM/jtNTHMc6LXf+j97QZ31F8ZX/ynAuyiyrfdpA/C1JcwGLWWWckpHAngHNDY1rIEDjdjKY8HsYmgGsMr/xX8FAmCUNdpNJM8S/wU1w8B+YipdqvbcvEKRRx3rB//wl/4UH1dKLtgCHcOe/xPufIKmjydufaVb7MxUfxPMUMItsZauKkzjh+hMnhYagTdQz077va8dNgf8spIlJAQVx7KRFIPL5wRzTrDZi1+tXeLz1qsUN4LLm7hC4Q9rp4lQlKeV9z+CQqHVKQq7u2B0SPVXFzR28IcIzSQfjwLP+V9VL/bL82f4nvVW/uPMvDHORG0yzY3MHgKHO0HtXmyYOvE6OOShgqvEAvAb9aZcR4L9XDEPidl1HoOml1poB56e26rthKLucsTWDUSh66gGHgyrNM/TqiI8IMDRBdvD4y2m0RGlXVfIt/jluL3VXPusHhwAODv2QEBHJxPmuRBLXVxyth66Z65/fpl94yIr9uhaqu/5rmnD+Q/gNw+fziLC+Av4lCfT/EUIgwHxT17sD9C7rFJZ75AzjH/DMhSlIZVZWFHwapM1QAP8ZXChTjJvGBzBWGuxdy9wLxktalhBwge+1h27S1hW5539AogmXJDj0BzQyz8qR//OsRm73mP+WWz/G/4v0P+f/4SdRuum/8f/KBE1NePgNI1YsAXqNvfDx5zr/QnqEEU09yP7EqLNMZvmYEj7/Qo8fyj6zrvNv5dELLshANLbPv17sNT7Mv3xXMP+mDfDv5I3X+S+A8XZqF8c45r/s6TJRX7nVvzgHZbRQVbwlvADzH25tS3qY/+pGe0j4z81/z/X/P4/lYRo="),
    "high_heel": ("Туфелька", "👠", "glam", 115, "eNrNVs2u4zQUttPEcf6buEnqpo2T5nbiTNKUQYjRjEAIiRGIJUu2rHgC2CHWLHmOeRN4B14CsSzH+WvvRfyJDZbuVb/jE/t85/j8uO/YyLWQ+8Nm+wlyPeT9JLLrx/2PjfzKZtcv3lzfP756+ZGLvOt331xfFL/Uhfnig7fP6xgkr6UP/1/W19enB+S7yL1+2Pz6bv12t3utrZ99+fW1L67vHb912fdvPpUvXv3WiJ8/fxMinyLnMzt2QP9VYyHHR4GDvED99z20RghrK6zjeenYICa9E1DLdswVdmdseX6wDiMXjTCyLJ85jjYrbGJiJ+HaTPF2FGicJbu1k81H7mPftg5rcz8pRHGQk8PaCbE+HikKzS4PxzLDGxBscU5T3zoc1yXcgQBXFOf2w8ExeYYx0hXOuM/8POdBCnRoileCJ5ZnMVINl4Is8C3P43F1wuoahJ/taVEUNMJgd20sxiq48h9u1mMJBHMnlAt/6llC8Z09lHl2ohwi5bTPWBKvbwqRSGLmrMPNqCBxLmzgWxajAvCpjKRcH+EKOfg/12ox8R9wVZxyxR+ispEj/2rg3xTqOBzUE3+fGxHg9IT3gnPPs2ISbMY7aSCUP+IqGj6R+PnCX+LIuFmP5fYU8NJc4t3i0IvN2VrFx/P8Zh2e5i9Si9jsuChIPQcHlOsQd+N7wAZLWLnEe4OzOIf9+UHAfg7xBv6jDRscZKn/8Ij/s5k/RE/KvMbBwD+missJoqdx0fi5YJkuB7rAnwB/+45/DPxjpvjjJ/y7s2FE+MZ/84j/BpseC52Ff3eyBv7RI/7OorDtqom/vPEHbK7GJ/SP+Ocj/9PE//nIv/5b/pr7F/ytP+HvSmN3l/BbaZBwyU6wp4AHfwxnh7iqADCnrGe+eEdEYh5njwE/SPihAMgRayxOHpb3rjA8X5Xv3aTvU4i3eiDu6A8DK77OGH/wh4YrSBh1wszfSKyyDJuB/1ZLccGFbfs+y9zR6Wk+89eVB8EhRk4e8cfpitKBP+xnzDSXhNex5pGwnD0iu0gF/DjHczsEvDmWk4cgffIkTu4rQt5AwsMH01Wu7wsCBWB0COjHmeJTUqmP9caODFUAs4l/UYELD/AgBoeo9yA1iDcIsK7yH8p1wWwrDEg2B2UfJzbhPhTErQqgxJoA/p4AjcmIFdxJgP/8ykFNeSDCCLUISpoPTxx+qXVGmpUkwdFE/YQLDnhtjttqH160ijCSIzbinJfrskauwlKKzCCAxwO3aB9HmSKoDfiMMgMB4eMxHL6X57yWUAHVC5BbpUBbpAIMGTBZ5CKDQ3ibph4EbotqkUA4E5EOFsA5daXqOzdGDJeeqEE4tyM0CxBKqUbRvOTEpldLP4s4BgrmaYDnnnLwIFjUDrjthZYKyElz2tZEX6geNWK9rWifJQqP+nratxXsQ8z7fpLkTLmE6uOB+qniwm9INu23PYUGlSQiugkaRUjrF8HesAjPZwxW9DRoggX36u591N+tc/90tfpTyWVc59NFS4Chc5lXpJrssZz3L3WTQNsOF7yPGTzrGYMgsyyb8xm3bZp7nr1gUFg1Hkku94Kc3PYvl9NlHzR3GDQu6eWJ4Mn6o+RfLsEhTg7hLNaGwyjj1kMsCOGEDoKM2LYqJkmwb1u4EJKVWxYxivOlVTwvEdUKmg4/L8v/S3tuZ0+cYbWX/+lizITJqjt302IJgVZTdGd3xIJBXijBpCJgklDNKDuNEr5SuQvT2a44d/BNXKeQSYdyx7goQBBkXcZtAvWJMAL3aIGb5kR51LMF7c77rOvqSjRkZxRpN1zqdihN0+3wq3PhTx9udmeTlFB3F/DfFrXLsL4bdxsSq8q7zIOqNM61e8Qw7ahhdcKEx1ALoTdtpnGQxTZ4EL4YNdI4V+MetPdJUFWZKh0OzBwbNYplQQTz7xEa4l51l6H8q/ZekiRTY0md4xUcSXKY7/K9hN4WwYhuM+VAEkCDWG1kaogG5ps8oHN131O6WqVTx1qMv021W13XXYV+B2fLJW4="),
    "rainbow": ("Радуга", "🌈", "nature", 120, "eNrVljuv40QUx088HsfvPK59ncQeP4Kd+JFkO4otKGgokGgoEDRb8AHgM6xEQwUlBaKCAtFAjbQlHwIaypUQFCAKxCWceTixt1hgpUUwUq7vf/5nHj9PMue494BEMLn99gQflxro4Uu+fX4TQN+c34HzR3D3DZzv4MMvX0nqt84vwu/fw9c/6g8ev63/8PNr7312/8Gn55fh/qOv4Lu799/9XDeT8xfwx69w/gAAbgCWvuYCLM6vwieP/dfvvUEe/XJ+CL/9hO4twAzAA/ABMMYGcEBz4Lm3yeSpLmhE1wcd1CD4MmDaa2KYhA58zbBsx/W8foxvWjNnvljeBGKMHgp9G62kXofmJnbmy2jlSZ9oWuK6QRBIzf5GS9OxfMJllAwi0jQLw/zakTLNIPicTProwkwSe30J941k49jM82QEFQDbF6KSic0Ro9rEu+0yupEBmpHYnLdceYxrxR+tVmyPsuY6Fvx7bmdXfhGeIn8l+UV8Lltd54M2VjkqSvP6KjNEuug6p6GhDcZmYVFVZEZZKm2tqPDIZrSPLkyUMV2XQc4wnPMj4CJacp1L/jkCr4QmheBHoJWXoh7wczv3pUY736NsfDOZxTw8SLnG97HZSX7h10Qjil8Mb2Vr8JM1ba+atiNaQZqmN4lfGCQTYfgn0wrDTGhGGyl9PFLLnjlOxseirBJcdOZSYUv+3Xw79QLWtAiIO95tcY/LEppG8W+jqLwNWmHjAaK8QWJcecC/b+tWMyo7Rl7kb+u6bTl/LPhbhvKAWvHXDJfv8Pug+FuuG0IU/xonQ1+2I34ySrSDVMfuQDQ/LPyDMokfGmZlqthM48rabMhBSMWPyCccq/hjJM6OaCM/bhHVduGlx27IH8HxOORf7aXd8wdph/zWTvEzXH3A37V11135uxRpBL8ID9q84/rC33F9vPJ3dXdpip8cx/zhiB9fwGHEb2+ezj/fnsb8i1zxx4I/Kvecv3pW/uYJ/mbE3/wVf/sf4U+eA3/57/Cf/nfnT8ff/0Y2/uT8UmP3UfIflcnvP8Ev5IBfyAE/jh3xoy3uvzgW/GnXDH7/UTkRAAP+ZnT/4X2J+c/q7z+Gq1Et6fmbNsfpqaX4G9byrROLuHN+/m0qNnui9s7l/E2qYAlpOH9T4//XFJfz+6/u819LtLAwilaZBIVZJeZJ5b/CqBLBL/Mf8m/sWYz83MX8Z+H9L/hxLnn/S369FglO8i+X5RR9ujFIzz/l47Hg4XKF/Hs+v75zJP9Ebo44rivyH8+H6BMn95Ye5rdUwpyydO3lORslccaG6Z3tL92Xmobzp33Bk0n+XJmKv9KFvPLrPJhyYMveIb8uC57EMndIPN8KP8MjYXPBP5XLkZ0r+deyYtqJhM/5UevMdSgC8vMHuR5l5XLteddqTS8D/tir3etC7Nk/b9fCUs8I0QaVKOX8mSxSdVLgzwb519LLCjxEK7E3SkMGZEZ0Z6a0DgTPzJ1v10pmzgxfwGKxvsy+dm8D5FdyCl6ER3hz0XoQYanuXeJhOr3WxP2YJ3ueof0JyYREoQ=="),
    "bee": ("Пчёлка", "🐝", "nature", 110, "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"),
    "octopus": ("Осьминожка", "🐙", "nature", 120, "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"),
    "mushroom": ("Грибочек", "🍄", "nature", 120, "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"),
    "rocket": ("Ракета", "🚀", "retro", 105, "eNrtlT2o5FQUgO9JcicvP5PJZH4z72VmXpLJz0xyRwuRrQTFYkVstBCVRRRsxUYQ3VIEC8FCELFYK8VS7ASxEXZrwUJEQdhaG8VuPefeJG9mkAWL7bwMQ05ufu53zzlf3IcYcxhzGQteePmVgbdkzOsz5zXuvW96M+ivlvUj119kbPDBKLh3fXdPuNNZljz65Dcfv/2U7t/86Na1G2/cuvv3vWujO5Pplz/c/fTOry+99e47X92+cf3p977/5blPvv59PPvj4VUJ/s+6+93rr/4ZnT//7DO//fX57W8//OKxx59Yrn786TOzN7t5803G+oz5DDTdAM4Y/nrmmQXMdnB5GPb6njcwGQ3f5mwYYDgYMQDmj202mU5ng9kcr+f+2KcwXHiDM8Z0WzcoPJ+EF5HFdL03MqPlIhzri9UQL7bm68vwAk+EK4cBi9fzJJ1eXCyWqwmzAUb9/tk42FxcrCaangG+PMrTJFiuHK4NGTMgzoskHUflGS0s09l2lxTFaL0ZVbVGYZnv8u18sx7VtqEz2JZB1mP9Tb+2GbBmgGXqNiIiM7TDBeiZfQs0owl7/cFsZsLQETi1h2E6mCE/CJrdw2S6kPxCgGFQqPhxzq8r6PjB8eutGeHs+DxcDcH143VyuVgqfnyY4h9Lfg0fFvfnyL+W/Opd20Lxg0sLcSEIJD8SyOkqTXY7c70xMRxqeHmeS/4Y3EzXXDCC1ALkH4rKaVlFbDr2FTeAdsVPR9kQzyh+zeYABu/4qyHnxO8sEJfyj4NrCBwqfk7POuDnij9s+PcQecll2PIDxMkBP/iZ5E/nih98m/i9ZIz8Lj4b3wWBp/jBxTMcKi/Z5chfVlzyWIp/s+XgGHSL4jcBhrQdcvDYbBaqwsP800Bmyv9sNjBpQteRsM0/hXjrZKHyj1cbFIZhm3+Q/GHLD1T/Hb8LMdX/tOHnx/nHl8VY/3XLb9Raxx+5gH0H3Mq9JJD8XMcQsmKeF8g/IgwOVlHI+t/EQLsD1XZbNvxXg/gPBpVVpnX8vK1/6n/JbxN/4HX8e0q46v92Ozr+TCf+sOWHihH/ouOX/d/m3z3l55h/s+OvZC9min+P2+H7nApI9j+GNtiw9zZFRv1PIZKgLjIg/nMKOZQRIiC/VqlS50Qk+VW9CJEZQkXSfyB8bBqDd/w4iYaDxn8YuriOjl/g7hgGnLf9v9f1o/of6kD+WyI/+o8SdOA/XP6h/4STCeJv+5/LCrUC1f9y9cifBi1/RpvNvaQIlP9sW4cq2uWFhf2/xe3A+8U2xQ1A/pqKRShk9J9mKP7//f+A/D/WT/w/WSj/z4/9P2/4F8r/kr+4PPF/euj/XVIe+L9XrNPiyP9t/9/H/9aV/0/5qRMyAwkb/rbhW34pPJf81/kfjvyv/Nfy417Fyn+K36gP/YfLvZwnZcsPhh+fSf6x5Pdr6f9gnar6H1INF/m6lPWvPgfbfO3J7x/sOQmvzNPWf3Jsy8Z/3PGb1aFEkYvTbmH7C8HpzxWC+GVYUajqn450rD3R+I9CXWii9X8bNv7D2/Fmgduh+OnJjf+IH+8+9J/YC/wcXPHjxbL/G37hO3jGqhX/Xhhjm3MRNPwC2xDXus03Xo31b/LaxsfzdNePBPFTgKuPSvxH/pZTolpmcygemP/b/FdwwP8v/j/kb/zf5b/xf6r4G/9nRZN/5X8oNt6J/6NT//Nj/6OEH7z/x6f+15X/e/f3/0j6//LE/+mh/4sj/4tgHRz7f/df/P8PNY38dA=="),
    "robot": ("Робот", "🤖", "retro", 115, "eNrFVkuv20QYHU9sx8/Ez8SxEye2Y8ev5IJYF/gFsEAsWCCxQkJl1Q0LVnQJZVFAVKpQd9BWKgiQSluE1KIuyqY7kOA3ICrxD/g+j+3cXC60QpU492o8x/NNPGfOPD7tGUKGhEjFmZcIUUj2/PXzFwhRCdGIHDz34suvnX330u0HV+4+vHz7ASHCq8bsk2/vXfzqh/NXb753+dr71777+Ou7Fzjhz92zD3/+9dEfv1+6cefDG99/ce/hB9/8+OnN+1fv3D9/66cv3zr32e0HZ147+8qb7xAiv/7R54ToF69cf+GXR5q1JMQgxPxNkm5VR+feeJsgOEIpFB0GhBcEHh6MiUNREgQJHoM+BOIZOI7KVJYVRYYH5TgiqRpAbUpdIqOxYVq247qObZnGeDSZGpY384PAn82txXQymS7s2cyz4OXMDpEbztILBCHwlo7RtBuOvYqihe0YLN414lhV49hwGQ/m8APQfR4AH43dIFw2CAN3PCKSrulqA12LJcKJibJuoSQix+RLlErHJoAkgpD0syGKIhUECo//V3/Q6jfDOET9bqvfXM48/FuarX533ug3W/1xpz8+RT8g5SSeUl6CSoMBx2eCkPFQaehG5BPbTnhxw14gZLmtpCmoZ/phBlL4LV3T5pquQwH6OdDvWraP+nOmP7TUIvMDqyjyZvyhXRSFb62KwlYbPX5W4PchiOkz/DyMIjX3e//1UNfD0D3uP/z3/uvMfwP1c4f+c+mhfia5LCkty15cRdF/ummnQ9zwuB94WP9PR//qFP0OFMz/x+t3wxj064bZ+e81E7Ds9LuN/HmnP36M/pQr0f+y9T9NS6a/TJsX4lDikfPSUHwa+o1/1v+k/qP+OGz3v/uv+/9J/E953P98u/xBQoL7PWk3hCjWFP2ntbjXT2lXO9APAaW71z/nuXScG4Gdu6Zp574qj8ZbYQWCHVSNeoEvsqLIdCwYV6Epj7BYNXzl564w9X3fYFw1wzBU0f+GRyuX+e8FwAcTARZEgzhQdyOOD3v9Oo5nI/f610nNDRDlgFIoOkhsvUsNEYfDmsfzn683G7ELkeU+mCKYfhm6JIFt2SGefnNtrkBkdBRFINd3A3sJfLLdbnerfFUYoFAgLReKYnWc51kh2MWq44vQzyMj13uOSwBOwT2HFeB5GvDxbreLHHYEavC9xILxGGCIrqs4njIBrNkcKOVgw0DppkO14SXUL/FQRV5LUikIpSRVVR8ky321ROPXa5yFErk9n4fwScuyHAU72LHhCFEDpWnX4iDaNjgqD7nNn2iXTvCT/evTuB46wg4RKTUbj4ujAWSNVEVZJwwgOkUMUkqh6CCmqB8eTZsIKwD9H26Gwz5GlrtaDbq79S/X0BKg+7D+NS2eJyn4D26YLmwAM9CP0vF2Ow0MBncVjU/n7n/mKbpvtlCPRmkSsNWI1zGMJwX/+/W/LtMKUVeyDEWHukL9/Yu6rtF/ePQRVZLsg0sZ1z/MQold6koJ2GwHStOhzlr3hQx5KWQ75tYuw2bqdTxCXktH9kF7VR3GV9JhfJVox9thOHa0Y/ZnbMCZw8bjNLyuaWv/mkJ0e+TBeZb2hxskAKC/vf7h/Nvnf38//7nNifOPzpupRv91i+dGsurYtgmb3zYDYcxNpit/5tkuFup0OwaOmc8Ci5bn3jKPfEh/QsZNK8invoXpX8N9zH8g/TNbDsef1xx/yEdHatAdf0E0AWVzXW/TnxDGw9V799dyzT39/Fff53/qafnfosv/PMtg999h/rfY539ul/8tWP5r9vcf5H9w/zHu9Pefe1r+G+/vP8hHueFh/vsX3TI2Tg=="),
}

def _v15_pack_fn(_k: str, _b: str, _d: int):
    return lambda: _decode_pack(_k, _b, _d)

for _tid_v15, (_t_v15, _e_v15, _c_v15, _d_v15, _b_v15) in _GH_V15_PACKS.items():
    GITHUB_THEMES[_tid_v15] = (_t_v15, _e_v15, _c_v15, _v15_pack_fn(_tid_v15, _b_v15, _d_v15))
