"""Extra animated 16x16 themes (cute, cozy, nature, retro) for Ditoo Studio."""
from __future__ import annotations

import math
from typing import Callable

SIZE = 16
Rgb = tuple[int, int, int]


def _clamp(v: float) -> int:
    return max(0, min(255, int(v)))


def _lerp(a: Rgb, b: Rgb, t: float) -> Rgb:
    t = max(0.0, min(1.0, t))
    return (_clamp(a[0] + (b[0] - a[0]) * t), _clamp(a[1] + (b[1] - a[1]) * t), _clamp(a[2] + (b[2] - a[2]) * t))


class _Cv:
    def __init__(self, bg: Rgb = (0, 0, 0)) -> None:
        self.px: list[Rgb] = [bg] * (SIZE * SIZE)

    def set(self, x: int, y: int, c: Rgb) -> None:
        if 0 <= x < SIZE and 0 <= y < SIZE:
            self.px[y * SIZE + x] = (_clamp(c[0]), _clamp(c[1]), _clamp(c[2]))

    def rect(self, x: int, y: int, w: int, h: int, c: Rgb) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, c)

    def sprite(self, rows: list[str], pal: dict[str, Rgb], ox: int = 0, oy: int = 0) -> None:
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch in pal:
                    self.set(ox + x, oy + y, pal[ch])

    def to_bytes(self) -> bytes:
        out = bytearray(SIZE * SIZE * 3)
        for i, (r, g, b) in enumerate(self.px):
            j = i * 3
            out[j], out[j + 1], out[j + 2] = r, g, b
        return bytes(out)


def render_fox() -> list[tuple[bytes, int]]:
    art = [
        "..oo......oo..",
        "..opoo..oopo..",
        "..oooooooooo..",
        ".oooooooooooo.",
        ".oowoowwoowoo.",
        ".ooowoooooowo.",
        ".wwowwkkoowww.",
        "..wwwwwwwwww..",
        "...wwwoowww...",
        "...oooooooo...",
        "..oowwwwwwoo.o",
        "..oooooooooo.w",
        "...oo....oo...",
    ]
    pal = {"o": (245, 128, 42), "p": (255, 175, 195), "w": (255, 244, 228), "k": (28, 20, 28)}
    frames = []
    for f in range(8):
        cv = _Cv((18, 30, 32))
        cv.rect(0, 14, 16, 2, (36, 72, 48))
        wag = 1 if (f % 4) in (1, 2) else 0
        cv.sprite(art, pal, 1, 1)
        if f == 4:
            cv.rect(4, 5, 2, 1, (245, 128, 42))
            cv.rect(10, 5, 2, 1, (245, 128, 42))
        cv.set(14 - wag, 11, (255, 140, 52))
        cv.set(14 - wag, 10, (255, 244, 228))
        frames.append((cv.to_bytes(), 260))
    return frames


def render_bunny() -> list[tuple[bytes, int]]:
    art = [
        "...ww....ww...",
        "...wpw..wpw...",
        "...wpw..wpw...",
        "...ww....ww...",
        "..wwwwwwwwww..",
        ".wwwwwwwwwwww.",
        ".wwkwwwwwwkww.",
        ".wpwwppppwwpw.",
        "..wwwwwwwwww..",
        "...wwwwwwww...",
        "..wwwwwwwwww..",
        "...ww....ww...",
    ]
    pal = {"w": (252, 244, 250), "p": (255, 150, 195), "k": (35, 25, 40)}
    frames = []
    for f in range(8):
        cv = _Cv((34, 22, 54))
        hop = -1 if f in (2, 3) else 0
        cv.rect(0, 14, 16, 2, (62, 128, 92))
        cv.sprite(art, pal, 1, 2 + hop)
        if f in (5, 6):
            cv.set(1, 2, (255, 220, 120))
            cv.set(14, 4, (255, 150, 200))
        frames.append((cv.to_bytes(), 210))
    return frames


def render_corgi() -> list[tuple[bytes, int]]:
    art = [
        "..tt......tt..",
        ".tptt....tppt.",
        ".ttttwwwwtttt.",
        ".tttwwkwwwttt.",
        ".tktwwwwwwtkt.",
        ".tttwwkkwwttt.",
        "..wwpwwwwpww..",
        "..twwwwwwwwt..",
        "..tttwwwwttt..",
        "..tt.tt.tt.t..",
    ]
    pal = {"t": (235, 155, 72), "w": (255, 248, 238), "p": (255, 140, 170), "k": (30, 22, 24)}
    frames = []
    for f in range(8):
        cv = _Cv((26, 42, 68))
        cv.rect(0, 13, 16, 3, (68, 152, 92))
        bob = 1 if f % 2 == 0 else 0
        cv.sprite(art, pal, 1, 3 + bob)
        # Panting tongue
        if f % 4 in (1, 2):
            cv.set(7, 9 + bob, (255, 105, 145))
            cv.set(8, 9 + bob, (255, 105, 145))
        frames.append((cv.to_bytes(), 220))
    return frames


def render_butterfly() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _Cv()
        for y in range(16):
            cv.rect(0, y, 16, 1, _lerp((28, 18, 56), (62, 34, 92), y / 15))
        flap = abs(math.sin(f / 8 * math.tau))
        span = 2 + int(flap * 4)
        dy = -1 if f in (2, 3, 4) else 0
        c1 = (255, 120, 200)
        c2 = (130, 235, 255)
        for s in (-1, 1):
            for dx in range(1, span + 1):
                col = _lerp(c1, c2, dx / max(1, span))
                cv.set(7 + s * dx + (1 if s > 0 else 0), 6 + dy, col)
                cv.set(7 + s * dx + (1 if s > 0 else 0), 7 + dy, col)
                if dx < span:
                    cv.set(7 + s * dx + (1 if s > 0 else 0), 8 + dy, c2)
                    cv.set(7 + s * dx + (1 if s > 0 else 0), 9 + dy, c1)
        cv.rect(7, 5 + dy, 2, 6, (245, 235, 255))
        cv.set(6, 4 + dy, (255, 225, 140))
        cv.set(9, 4 + dy, (255, 225, 140))
        frames.append((cv.to_bytes(), 140))
    return frames


def render_frog() -> list[tuple[bytes, int]]:
    art = [
        "...gg....gg...",
        "..gwwg..gwwg..",
        "..gwkg..gwkg..",
        ".gggggggggggg.",
        ".gppggggggppg.",
        "..gggkkkkggg..",
        "...gggggggg...",
        "..gglyyyylgg..",
        "..ggyyyyyygg..",
        "...gg....gg...",
    ]
    pal = {"g": (78, 196, 98), "w": (245, 252, 240), "k": (25, 32, 28), "p": (255, 138, 175), "l": (165, 232, 135), "y": (235, 242, 178)}
    frames = []
    for f in range(8):
        cv = _Cv((16, 48, 66))
        cv.rect(0, 12, 16, 4, (32, 128, 152))
        cv.rect(1, 12, 14, 2, (48, 158, 72))
        hop = -1 if f in (3, 4) else 0
        cv.sprite(art, pal, 1, 3 + hop)
        if f in (5, 6):
            cv.set(1, 2, (255, 140, 190))
            cv.set(13, 1, (255, 225, 110))
        frames.append((cv.to_bytes(), 230))
    return frames


def render_candle() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _Cv((18, 10, 22))
        glow = 0.25 + 0.1 * math.sin(f * 1.1)
        for y in range(1, 10):
            for x in range(3, 13):
                d = math.hypot(x - 7.5, y - 5.0)
                if d < 5.5:
                    cv.set(x, y, _lerp((18, 10, 22), (255, 150, 60), glow * (1 - d / 5.5)))
        # Wax body & holder
        cv.rect(5, 8, 6, 6, (245, 225, 195))
        cv.set(5, 9, (255, 240, 215))
        cv.rect(4, 14, 8, 1, (195, 155, 85))
        cv.rect(3, 15, 10, 1, (145, 108, 52))
        # Wick & flickering flame
        cv.set(7, 7, (60, 40, 30))
        sway = 1 if f in (2, 3) else (-1 if f == 6 else 0)
        cv.set(7 + sway, 4, (255, 230, 110))
        cv.rect(7, 5, 2, 2, (255, 150, 35))
        cv.set(7, 6, (255, 245, 175))
        frames.append((cv.to_bytes(), 150))
    return frames


def render_boba() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _Cv((36, 20, 42))
        # Straw
        cv.rect(8, 1, 2, 5, (255, 120, 185))
        # Cup lid & body
        cv.rect(3, 4, 10, 2, (245, 238, 248))
        cv.rect(4, 6, 8, 8, (238, 195, 155))
        cv.rect(5, 6, 1, 7, (255, 225, 195))
        cv.rect(5, 14, 6, 1, (220, 175, 135))
        # Cute cheeks & eyes on cup
        cv.set(6, 9, (45, 28, 30))
        cv.set(9, 9, (45, 28, 30))
        cv.set(5, 10, (255, 130, 165))
        cv.set(10, 10, (255, 130, 165))
        # Animated tapioca pearls
        bob = 1 if f % 4 in (1, 2) else 0
        for px, py in [(5, 13), (7, 12 + bob), (9, 13), (10, 12), (6, 13 - bob)]:
            cv.set(px, py, (58, 32, 24))
        frames.append((cv.to_bytes(), 260))
    return frames


def render_garland() -> list[tuple[bytes, int]]:
    bulbs = [(2, 4), (5, 6), (8, 7), (11, 6), (14, 4), (3, 12), (7, 13), (11, 13), (14, 11)]
    colors = [(255, 110, 165), (255, 215, 95), (120, 235, 210), (145, 155, 255), (255, 155, 85)]
    frames = []
    for f in range(8):
        cv = _Cv((16, 12, 26))
        for x in range(16):
            y1 = 3 + int(math.sin(x / 15 * math.pi) * 3)
            y2 = 10 + int(math.sin(x / 15 * math.pi) * 3)
            cv.set(x, y1, (65, 55, 80))
            cv.set(x, y2, (65, 55, 80))
        for i, (bx, by) in enumerate(bulbs):
            c = colors[(i + f) % len(colors)]
            tw = 1.0 if (i + f) % 2 == 0 else 0.45
            col = (_clamp(c[0] * tw), _clamp(c[1] * tw), _clamp(c[2] * tw))
            cv.set(bx, by, col)
            if tw > 0.7:
                cv.set(bx, by - 1, _lerp((16, 12, 26), col, 0.35))
                cv.set(bx, by + 1, _lerp((16, 12, 26), col, 0.35))
        frames.append((cv.to_bytes(), 260))
    return frames


def render_lava() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(12):
        cv = _Cv((18, 6, 30))
        t = f / 12 * math.tau
        b1 = (7.5 + math.sin(t) * 2.5, 8.0 + math.cos(t) * 4.5)
        b2 = (7.5 + math.cos(t * 1.0) * 2.0, 8.0 - math.sin(t) * 4.5)
        for y in range(2, 14):
            for x in range(4, 12):
                v = 1.0 / (0.6 + math.hypot(x - b1[0], y - b1[1]) ** 1.3) + 1.0 / (0.6 + math.hypot(x - b2[0], y - b2[1]) ** 1.3)
                if v > 0.58:
                    col = _lerp((255, 70, 145), (255, 210, 95), min(1.0, (v - 0.58) * 1.8))
                else:
                    col = _lerp((38, 12, 68), (92, 24, 98), y / 15)
                cv.set(x, y, col)
        cv.rect(5, 0, 6, 2, (95, 90, 120))
        cv.rect(4, 14, 8, 2, (95, 90, 120))
        frames.append((cv.to_bytes(), 160))
    return frames


def render_aurora() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(12):
        cv = _Cv()
        for y in range(16):
            cv.rect(0, y, 16, 1, _lerp((4, 8, 24), (10, 22, 42), y / 15))
        for x in range(16):
            wave = math.sin(x * 0.45 + f * 0.55) * 2.4
            yc = 5.5 + wave
            for y in range(1, 12):
                dist = abs(y - yc)
                if dist < 3.6:
                    c = _lerp((45, 245, 175), (155, 80, 255), (x / 15 + math.sin(f * 0.4) * 0.3) % 1.0)
                    fade = max(0.0, 1.0 - dist / 3.6)
                    cv.set(x, y, _lerp((6, 12, 30), c, fade))
        # Dark pines silhouette
        for x in range(16):
            h = 13 + (1 if x % 3 == 0 else 0)
            cv.rect(x, h, 1, 16 - h, (6, 16, 22))
        frames.append((cv.to_bytes(), 180))
    return frames


def render_galaxy() -> list[tuple[bytes, int]]:
    stars = [(1, 1), (13, 2), (2, 12), (14, 13), (6, 1), (10, 14), (14, 6)]
    frames = []
    for f in range(10):
        cv = _Cv((8, 6, 22))
        for i, (sx, sy) in enumerate(stars):
            tw = 0.4 + 0.6 * ((math.sin(f * 0.7 + i) + 1) / 2)
            cv.set(sx, sy, (_clamp(255 * tw), _clamp(245 * tw), _clamp(220 * tw)))
        # Back ring
        for dx in range(-6, 7):
            rx, ry = 8 + dx, 8 - dx // 3
            if abs(dx) >= 3:
                cv.set(rx, ry, (235, 195, 135))
        # Planet Saturn
        for y in range(4, 12):
            for x in range(4, 12):
                d = math.hypot(x - 7.5, y - 7.5)
                if d <= 3.6:
                    band = _lerp((235, 175, 105), (195, 115, 145), ((y + f // 3) % 4) / 3)
                    cv.set(x, y, band)
        # Front ring
        for dx in range(-5, 6):
            rx, ry = 8 + dx, 8 - dx // 3 + (1 if abs(dx) < 3 else 0)
            cv.set(rx, ry, (255, 225, 165) if (dx + f) % 2 == 0 else (210, 160, 120))
        frames.append((cv.to_bytes(), 220))
    return frames


def render_synthwave() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _Cv()
        for y in range(9):
            cv.rect(0, y, 16, 1, _lerp((28, 8, 62), (255, 65, 145), y / 8))
        # Striped neon sun
        for y in range(2, 9):
            for x in range(4, 12):
                if (x - 7.5) ** 2 + (y - 6.0) ** 2 <= 13:
                    if y in (6, 8) and f % 2 == 0:
                        continue
                    cv.set(x, y, _lerp((255, 240, 100), (255, 80, 150), (y - 2) / 6))
        # Scrolling perspective grid
        cv.rect(0, 9, 16, 7, (14, 4, 34))
        for y in range(9, 16):
            if (y + f) % 2 == 0:
                cv.rect(0, y, 16, 1, (220, 45, 190))
        for bx in (1, 5, 10, 14):
            for y in range(9, 16):
                cv.set(int(7.5 + (bx - 7.5) * ((y - 8) / 7)), y, (0, 235, 255))
        frames.append((cv.to_bytes(), 140))
    return frames


def render_arcade() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(12):
        cv = _Cv((6, 6, 18))
        cv.rect(0, 2, 16, 1, (45, 75, 255))
        cv.rect(0, 13, 16, 1, (45, 75, 255))
        # Dots
        for dx in (2, 6, 10, 14):
            if dx > (f * 2) % 16:
                cv.set(dx, 8, (255, 225, 185))
        # Pacman
        px = (f * 2) % 16
        open_mouth = f % 2 == 0
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                if dx * dx + dy * dy <= 5:
                    if open_mouth and dx > 0 and abs(dy) <= 1:
                        continue
                    cv.set((px + dx) % 16, 8 + dy, (255, 230, 45))
        # Pink ghost chasing
        gx = (px - 6) % 16
        cv.rect(gx, 6, 3, 4, (255, 115, 195))
        cv.set((gx + 1) % 16, 7, (255, 255, 255))
        cv.set((gx + 2) % 16, 7, (50, 110, 255))
        frames.append((cv.to_bytes(), 160))
    return frames


def render_vinyl() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _Cv((24, 18, 32))
        cv.rect(1, 1, 14, 14, (52, 38, 62))
        for y in range(2, 14):
            for x in range(2, 14):
                d = math.hypot(x - 7.5, y - 7.5)
                if 2.0 <= d <= 5.8:
                    ang = math.atan2(y - 7.5, x - 7.5)
                    shine = abs(math.sin(ang * 2 + f * 0.8))
                    c = (24, 24, 30) if shine < 0.72 else (78, 72, 92)
                    cv.set(x, y, c)
                elif d < 2.0:
                    cv.set(x, y, (255, 115, 175))
        cv.set(7, 7, (245, 238, 250))
        # Tonearm
        cv.rect(12, 2, 2, 1, (220, 225, 235))
        for k in range(5):
            cv.set(13 - (k // 2), 3 + k, (205, 210, 222))
        frames.append((cv.to_bytes(), 170))
    return frames


EXTRA_THEMES: dict[str, tuple[str, str, str, Callable[[], list[tuple[bytes, int]]]]] = {
    "fox": ("Лисичка", "🦊", "cute", render_fox),
    "bunny": ("Зайка", "🐰", "cute", render_bunny),
    "corgi": ("Корги", "🐶", "cute", render_corgi),
    "butterfly": ("Бабочка", "🦋", "cute", render_butterfly),
    "frog": ("Лягушонок", "🐸", "cute", render_frog),
    "candle": ("Свеча", "🕯️", "cozy", render_candle),
    "boba": ("Бабл-ти", "🧋", "cozy", render_boba),
    "garland": ("Гирлянда", "✨", "cozy", render_garland),
    "lava": ("Лава-лампа", "🫧", "cozy", render_lava),
    "aurora": ("Сияние", "🌌", "nature", render_aurora),
    "galaxy": ("Сатурн", "🪐", "nature", render_galaxy),
    "synthwave": ("Синтвейв", "🌆", "retro", render_synthwave),
    "arcade": ("Пакман", "👾", "retro", render_arcade),
    "vinyl": ("Винил", "💿", "retro", render_vinyl),
}
