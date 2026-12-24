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
    for f in range(10):
        cv = _Cv((16, 8, 20))
        glow = 0.45 + 0.32 * math.sin(f / 10 * math.tau)
        for y in range(0, 12):
            for x in range(1, 15):
                d = math.hypot(x - 7.5, y - 4.5)
                if d < 7.2:
                    cv.set(x, y, _lerp((16, 8, 20), (255, 148, 46), glow * (1 - d / 7.2)))
        # Wax body & golden holder
        cv.rect(5, 8, 6, 6, (250, 232, 202))
        cv.set(5, 9, (255, 248, 226))
        cv.rect(10, 9, 1, 2, (255, 208, 165))
        cv.rect(4, 14, 8, 1, (220, 175, 88))
        cv.rect(2, 15, 12, 1, (165, 120, 56))
        # Dynamic tall flickering flame
        cv.set(7, 7, (68, 42, 28))
        sway = int(round(math.sin(f / 10 * math.tau * 2)))
        tall = 1 if f % 2 == 0 else 0
        cv.set(7 + sway, 2 - (0 if tall else 0), (255, 245, 145))
        cv.rect(6 + max(0, sway), 3, 2, 2, (255, 185, 52))
        cv.rect(6, 5, 4, 2, (255, 128, 28))
        cv.rect(7, 5, 2, 2, (255, 250, 195))
        # Rising ember spark
        ey = 6 - (f % 6)
        ex = 7 + (1 if f % 3 == 0 else -1)
        cv.set(ex, max(0, ey), (255, 220, 120))
        frames.append((cv.to_bytes(), 125))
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
    for f in range(12):
        cv = _Cv()
        for y in range(9):
            cv.rect(0, y, 16, 1, _lerp((24, 6, 58), (255, 60, 148), y / 8))
        # Striped neon sun with smooth scrolling scanlines
        for y in range(2, 9):
            for x in range(4, 12):
                if (x - 7.5) ** 2 + (y - 6.0) ** 2 <= 13:
                    if y >= 5 and (y + f // 2) % 3 == 0:
                        continue
                    cv.set(x, y, _lerp((255, 245, 110), (255, 72, 156), (y - 2) / 6))
        # Smoothly scrolling perspective grid
        cv.rect(0, 9, 16, 7, (14, 4, 34))
        phase = f / 12.0
        for row_i in range(4):
            t = ((row_i / 4.0) + phase) % 1.0
            yy = 9 + int((t ** 1.4) * 6.9)
            cv.rect(0, yy, 16, 1, _lerp((120, 22, 140), (255, 60, 210), t))
        for bx in (0, 4, 8, 12, 15):
            for y in range(9, 16):
                cv.set(int(7.5 + (bx - 7.5) * ((y - 8) / 7)), y, (0, 235, 255))
        # Horizon glow
        cv.rect(0, 9, 16, 1, (255, 115, 210))
        frames.append((cv.to_bytes(), 115))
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

# === CURATED_SPRITE_PACKS ===
from themes_glam import decode_pack as _decode_pack  # noqa: E402
_EXTRA_PACKS: dict[str, tuple[int, str]] = {
    "fox": (125, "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"),
    "bunny": (115, "eNqVVsvLJEkRz6xH1ivr66zq7PrqEfWuqa6p7nEEL3sVBI8ieBXBqwfB457Em2fxtH/AevCo4G1B8SaKgnqY9bAruMIsrMPuzuwu63xGVlZ1fyMiWjQNkRmZEb+IyIgf/yIhISE3vpF++1vfCVlByc4g4qtf/vqTt//y2pe+8r3vvv7HP/35J2/+9LPPPn327l8Zkd/42jd/8P0fvnj69O+/+vVbb/3SJPGLJ29/+vz50/ff/+STFx9+9GHk13d3d+fxNUjmH//ojc//+fk777z785/94je//d3f3nvPJOKDf3zw0bNnHz//+O7upUViQnYmie5evjRI/OT3fyD4UWKYFrHJ9jHiuA4hjoc7WvYDk/DwZqcXmG0GIor30tZnDsSRUbK/9fQdeDzN8iQWWqSkAAgyt1wtsKqGxm9bPMcooXQnun5ww6wrtfUHRp2P6TGHoxCGXur6fgiPIQBX99Gd24zN0GZHCLS9CKamHbNb16GLLCA9RgG4hGjZl72MHraCHvR9xixKzzFWePo7Lb/tE+iMcY2H55qFbKtV40z83uySuMSdZf8USZns5eG06Uf9jQoHW9U5wO2N2LTRvbGDCDdmdWAuOhiiR2204D+dLJ8HbdqEMPl+hQtzwbN0wIhmAFIbkH2fDgPi75f7Txymh+00TV25XEhMGMfaVdE5aXdlICNoxXm+4PcU/pOK5vJVBt3R7WO0lEIMPj1sctTzJOarbNsWl/E+FptMrc5V20yLrOiaMO4s217kHa3BdZuK7r7AFu1dBrwGXx+lbOfztM2alJdOhXdTyw9CN00BcmhKVDhQJ5B9Oo6IX2h3uuYIw9S4daFMHGwHprzuoab26mAPUArwDxrTgZp1X5p8Z18g0uIeXoUgqk3ubQjmXdSnyaOIzquCwHzu49JeADCjTqckaVf1A+XgplNUaJHRCvMUAOJlttKu6i5vQ+26vcht42I2eekZasHeRW7Qj48ghEDhOdNydLG+xwnAW9AYLtb3kEPnW+qSMzVhSk0OXONdFMKihGjW/qJC1BUe4rU3fNvfBli5yi4rjFEvEma56uCmKdPktsObNCIzQPy35iLPaB7CJIlNqvNZAnRD6ivAKt1lPeX9OGyWDCGDYYBsqB1UQbzUT8c0RXAArsoIVlcg23AccwCFbz5HcGwaN2/wObOlGsNpyjGkXOfDpm4IkSXBOTMtR74sGXdegbicvOBDrIzR//J5nrfBp+fZNuWQ3BR6QYUjiPdJb9g6uk7Xpvtk0OVAqQOQhgmvlhDbRoUPj0NtUKtSh6uaj24eTjnvsQbO57MYmjabskeIXy6AStn2bjhgx1sCzKjE93B0M6xntX22fcjCqWvBt2f9OmECx4SuWvLLqCP7jpbevXIuVCrs++F4Ff51S/ccJgzPufQ/RsyexzfWunA6VV0f7x8bqzwTTw772MfGohtnxYcklrvDrBrciVkpjEunXrUjcHkjuag4dsST5XRZO+BbhhQbFGM7IYchbfIpn2BYLPhu2rYT9vNGKBPYzsJ2CoMRu5/axoY4QNNLnAbsrB2Q7UNRmmax7DNSTf1Y3GvshSMcgpE/vdrul2+NBsbjdD8+tLxUA8PXRKv4pliDhuXmlnWSlGt9nanf+/t9Yl1ej9d1ScL141G3210a35SYyLV+IhiAF5V+kzadEUnQpCGvCqVdiCwMprBpIG9K1U2xgNosO47TpJompr8Ph/boHrMQyuU+D5sFBG0zeosL85lD2DoS1v41U78LOhMie14hGbZTVuUl/0s0dtfIVDh2nNS55LfuCvY45qus2IDvJUl9kUvJI2wHZN7KR/R9kmzT8sRmzBVcts84ngau5h9bFM44/9y6mTpP2TqdDJx/Q95k0IgliUbFcdinGfb/xln88bLAnbCG8qXKsOB6yB62OQ5ARxsQcBxED72e4OcTzr/Oh9bZXLCu808zlNK7VxpYE3VnsVpamiBQMnNZRbfxxmDIg7oTyf6xdeVHHd/H0XXAj1OKD8Jej+NACKAv1mA/QP6T+SMOZ6b5j9n1rdvk0VqyzMJ5n+K0Dxxn9bcLkP/kDUC98p8M58Nl/jNSwxQi/ttg5T8epBlvYaAr/zEV/4HUJCv/sXbCK53iwn8owdd/uOInRsdnUpargq0yTPw4rvSCbXu9b95eAoAGe8X/TB2AAxFhOCa3/sb/EH+fYfR19HBANKE/IDk7HPA48j8ZtG0z1ZW2btvROKaY7cH015Bwxf9y5H/dch/yv6Pif+OGP4I8bI9TJj2N14E0R/7zb/xvEPbG/w4q/1v61I1YaodX+K+wSVVe+2Hga/z2hf8i/mSNIPLf3r/iX/jvffwL/21Xdrzk/8p/yf/Mf/N7/Df8D/z3mF3y/3/w338BFozqfQ=="),
    "corgi": (115, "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"),
    "frog": (125, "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"),
    "boba": (125, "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"),
    "butterfly": (110, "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"),
    "galaxy": (140, "eNq9lr+P3EQUx8cee/1j12t77dv1+sfaa6/Xu7bPAQk6WgrEX4BEnQLR0lICQopQJARKARQgQYMEokIU6YJAggIJiQpCFFACBSFIEEQU8974xy7J3cERxBS+fTcez3zmvfd9b/QAISNCxoTohGibhx87++y5Vy+88MSjj8zChx58/OyTTz1DyOTWH9/Wd96vf3vj8ptPn/vo849/+f2dn+unX/uwvvpifflcfeeTaxefs7R5ffV8fe1CfeOtlz+7WoZJfeOV+vvz9c3Xv7r+dX3zvRvXL1767ptPv7wkKuGV27fqH16qf3ybkOG7V36qf/1AINrtL54nRCVHDo7nOHzyPDPp3pMNQRxIhMiKCOspHQ5G2nisi4Y5sWAVGWi2bR9MZ4Ip4irnwLbnrudNfQUsjgaL0HUjb7mUCA9vE1FzozhZJW7AwRZDS9W1ZJW6Cx13XFuZaKwSb3OgOxRsa+JbSjDQdclhB5KFdXco2h+ecpRytDPI6UfDT4/nVxt+9UR+2RT5nn8bJT7eNs/4o0W0NBUwYJsB8k9XaRTgpmtD/Au/Afzmchvu+I2/4adw+H/Mnx85wPMwgwHQmPgg3G5eVqUgz9eyIuAsJwL/YiD6xcTAl1UtBH4N+A05J4zfdrfe3LDWec7nwQJuw4sSU8S1OTcYu15ULldxAJO5kyL/cpVEOgdnkFeZmGarJJzPghxsI8tMUdB1feCgmcuK3B2qZwF++DJpSbhjGE8a4FTC/jRrKXvwu43WguTkeAFrNqsutbGtqobv+2hK2sK2Qy1VzIkKbx9WGwiAbVypE6XlD7cxJIAv4EeHjN9LiiXjlwtx5mE4xLNDMIUiU9MsG23DivEXWZYZ4qya6czMBVXBMzjOHj/Bk7au5Zknc3LKS2jfb1c1/Bxtf6FbAnYbfGMqabmoJMWyDKvhH9v2RktFE+OBMn7bLWeBCQGA/JAOcbwoJ+IQomVtjEENoniUKbhY9sXK88pRNqrOwPULfibMRlmWuJWEu/sT0zSN5KDSpY5fWOeHQUB3/P0pm0iGACD/kr/7HmH8KIntl9fO3ru5YCThTFJEyxIbfm1jL8apZU4wHg5nEA72vJwdmuBx5n/gL704K2TG74E4Rt40s/A6hJ7fxVxSClNG/lFsS6Tl963U7fhBgiEAnCA4zO9C7OMf/IbacD/8FHMBP3Us/1yXBNEwVOQXSm2zAX7I1QxOQDv+PAMX87mzQTksYy8zFSCUjfEW+KNpZqyRvxCr2CunKzM50/MviyIJJdQh5C+MdFtVO36ZcyTJOYYfBiVtPt+n/3lQ1ZP8bxhG73/gX6JW4Trkn0P8D82C+R/4w8jzYpRH5v9tDFbSpAP6H/hHxara50+34f/pf3pE/mMxIM1/qQz7wY9hM9vkvwr8d+e/1ec/+F/Yy3/w+BSBeeCPt3FZTqEe4rU3+T9dFkl1hm/yPx2ZRdrn/8RE/dvLf3mI+U+Ozn/QP2Q5bfhzrGqQrog0N0nu1f8hm1VXqP8i6D+rf5IWMX7Qf7HT/9D1QP/Vnf7H5QjUgEP915jV6T/QxV7S6b/sZ0qaofsb/Qf+iaUif6v/KH8n6D/q3+n1H6KGsojndvx0v/5LWP+Hbf2n4rKr/35f/22s/74M2uFUrP7HrgHx3tX/uJxCdwSlOueh//PGff1n/U+8hHZIxzPIBta/VTIPof6DbUwKH+r/TNeZCfwybRWK9vUfj83RPZKTEv3o/o+/t//j9vs/Ffq/NQTf8f0f8lvDvv+Ly7b/I9j/bSHDof/jaNP/LiJwuNf0f1bb/0V393/Brv/T/7P+708n9HO5"),
}

def _pack_fn(_k: str):
    _d, _b = _EXTRA_PACKS[_k]
    return lambda: _decode_pack(_k, _b, _d)

for _tid in _EXTRA_PACKS:
    if _tid in EXTRA_THEMES:
        _t, _e, _c, _ = EXTRA_THEMES[_tid]
        EXTRA_THEMES[_tid] = (_t, _e, _c, _pack_fn(_tid))

# === V15_EXPANDED_PACKS ===
_EXTRA_V15_PACKS: dict[str, tuple[str, str, str, int, str]] = {
    "gift_box": ("Подарок", "🎁", "cute", 115, "eNrVVr2u40QUnp/M2GPH9tjO2PFvTBLHvnYuz0DDA9BSIiQ6JAqogAKJYosV78BDwBtQUCMQL0BDjYS0QubM2MnNXhbtapFAWFfOfDM3Ur6fc86s30TIspD1GbFyzAniCNnv5tb0+ScTIk/eZtN9NfkrhDhF9vRONwk6bRyMrJ/fsv/4lk9kNSHrF2JNT9GvTz2C7GffqAmxZ1+T6T0xfYx+/whN34XTb3RC3oSiH95HPz2V0/eH6Qs0fYqmHw/TlwghMX3YTl99gBAmhAJG1HyuGLcsmwhBLMclaw8jAti1/MCXkiAc0ggOAASulBENcRzbG6VslahApduM5rlTJFFaVkmi6h3G26YuqjfgKfeH+ohR21SqOjVl12uM0PauKqo4H+rd/tDN2K7ist71M241PuVD19+cn/JU41SgNc8BN3naA95xTYSo6i4fhmFPMKAMGPK2SXcC2IWwsYYdxAWcZWuExnH0RpzBB8beeH08fF2N3CEakYQAGL3QsfxEiMh3JfYy+LLWJ03hLenoZVj4oI/lSMeVAnu4jO3A3TuB2gT7tPVAH5kk0nGiJNnXPcZpc1YXffojHo0+d02cdlqfcQT+CvgNPegzAN5qHJe91gdwKE7nQuszaH14Fo40Uue7PAX+CR0z/ZOpyE9pL6gmM44hvLAwSNNZg9EJFYITH/wOPeRY0nXvfWlZboAQo44VyI0vlXacIhzvbBnsbaUCqSrNpwwS7TfwKSrjd3Xxe7/4XbzE7+IFfnc3fhfa36vf7Yxv/C6M311i/PYufvPFb72DOMfzwjye3l+ZJZsfMH9ZZYw4RC+gHjBjoKdlBYlohQX6hB6G+vCD4P4MMknCcEYjKSX4bQe6HjKoB6XUXv+5qi9Bn1OlQJ90B/Uw61Orm3pgl3rojT6Mzf7O+gyAjR55WddGD3N+9Ts9MgT5Ly71UPMwZN5D/ikDCEx4e9L51+QYQ5op5J8x78IelpneDQ1/Hhn+mHO94SHfkgkXHMqeoixj1PJt91z6lgv8PS2XlBvN35UR83Ab29AJ5Ea57n5oR5o3jkoSp4LUq12n897P/FOTd9bGS96HG/7XvBv+hcl7PePtJR+dwZD/B/6DYBDYSPNPO8i/JpBpspD/7shngiGwpkeNtDbZmjgu0Dty4QSQfwadeSOlzr+j84+oDxjyv3GX/FdgN/Q7pSD/JfS77QbyX8bVS/LfvyD/w6v1u+K5fvfX/Kvb/KMl/0edeJP/lcn/yrTC+cnQo/zDRrYkIQTj8ew/Nf6zxJIcUw60wf1Q9zspy9j0uxB29LwILN/xA50HT5SQB9eXtiv3gxhp00B/SGz9Un2KaQr1IOOmaXZGH7bV/oNcsamHkJl+B3zres774n+32139Bz3KfvGfief0Af95ZL7fDYcDzxBsZCRqTulwJHiOuo5/u+OZWa4Qd+B3U0ojPyAo87LEcgL3/gyUgmS1yhDQd3W+ZSATtPLa2gZcFCpwVSUYbUrwP4nAfvBf8wO/nQYI1bP/wA/6U9OU6ex/O/ezx/PO8HuYbzM/k4fTPN9MHsRy3sz5uMnDoPNwNIOcX/uhsRm8pccc8rBaPNcvytE1D3ye/3z+fwaBdwnnBGhTFM73Afd81mOA6M5JdP8DPVx9H4B6L1UQqEOh313L5vmWVJXx29T7Mv/TZf7Peiz1fu3vj+eBqfebeuhfWA9HM/+v86HmaA33GcO/0/1vJkn59vH8Fxqt1qZaHu4/+Ln7D+Th9v5j3dx/3Jfdf8rXuv8M//795/H9z2Pkb/j7r8xf/Y/5/6f333/Ev34t/n8CcdgZ+Q=="),
    "love_letter": ("Валентинка", "💌", "cute", 115, "eNq1lj2M40QUx514N/F47YmzEyfedT5mxvZ64nxRACVCQqI5JEA6iQ/pCioKONEhREVFR4tEDRItOlGcKChBOoF00NGcKDkKhIQoOD6G98aO47B3LFrgr11v3ozXmd97/xk/7yELNcoevfbmHf3JXS2euP7wtbd/0PrOvT+01o+/+t7Zldc//FH/ovXXb32so/Hd595fPP3Gb1p/euPOV9/9+sG3v+tHXrn5vb6ttWW1LGt862ctn3xtuLlqWYOx5V//6O6Ln+sXvtDPfKavfqOvfqmfuvHT87f0ldv6HnzBY+8eHs3XL71jWR29fPmmfNa6SK09WW37oCH7sNN1SC2n6x6RrufTHqW9wPe6pNM/Jj7rGbEugRhuOyjjASFm3vEohoHnlPMhIUGvNyTEM/EI/o3QAC7+COLoePd9x44L6xltVzOC9fx1vRfqZE/n50/3BPzxDj8Ox30n2q0ncoDfgfVT8xM6hi8KS94wqvirmNX8wd/y+8hPK/5O4+sg4e4E+Gsh/3RP1qV0Ul9MgixrBio/oaZtLiTvt8xNJxM3SdMsS1PhTk6syVmaSiHyXOQyTc8mnTgRUqlMSpnnSYz5yQTlQsBAEpPO0ZxEfFgUNBUS83ME5R0ExZCqZETK+Dg8Dqiyu+G8jEMwhAdJ6mJ+jkhcZ8SJ0R9NPzqdsddtyOtPJ3vaJgjxGmpz3t4lo+Uin3tapQQQRS5Emphbpi7w5rlSQqbu1FqcpYCeZ5wrpYC/7yUyFxkvCkZ54gF/nGRK0QI1KPkFZdzEFX9cFFlgpss49G3FCxpW+QBbkRACNBryx7X9kN+Jd/wx8s99f27k+77XaR3uqXUffqBccD5pDCyhlOlyVYUTRMyEPGvPSv5U5bC+AphmwC8Fp6IC5MAPn9ZclYDIz+CvyDJW8QNfwSBbKa95YxUU8IgDsuWP6DqwnSY/C4/P1/88f/ci/tP7138C9Z/NNlU0Rf5giHjWbDPbBMgPBRrC3KYwOGAIWjCofxtCqkSmMsVzrP8ApxVnQqjc1H8glBAAVDAVG55IFAU8bU3jrf/xmWta8s+x/jDNorCKkZ/CJnC8f1R/vyGvM31w/Vc7flP/jeHfbDYr5JfuzPgfgM/SDHY4wJnkUJGi2TMlZel/rD2nkIXK/3lRigbc+F8F1cCalv5nZVT7f4TmCYIh29bfAT+kXdasv01q/v+n/pPtCbiCmvOU0c60GsASwwkVVPwurXBEtf9LnCIA/gT5zV4uhpyzgBl+gQNMgaOCJfJnMMBSOCOGZFn6P+dpDuffYMtvq2Tnf6/a/5f0/3hHPx4/gH9Bm/t/PcT8u1t/tEu6qv4rN8MEcHP+tcz5BwNMiTwTjC6w/lJxOPxzKZAXzj/YPTlKDYDXJxFO5nDZ+h/ugLdFstv/jp0k+/vfnH+X8f8Dzr89lRt/1wvMZgvXXTRagqVI0xxHTqoIFi/h/bfAs0KY9wESwT2nfTvJayU2rDdMZBnJJCx5ygEMS154ZeDb0dvye55MEul51f4fjYhjS4fEI8PfHW1xR9hv7UIY8Dv9uNkvREvY2U1NLup/Vos9rQ7DOIqjKMbfKPaO+t09v4G/fXsw7AVBbziwy/6PsGa/g8vamPig7n8IhsbXwINtD1n3SN3/zOt271z/E0H/EzZkt63VnqwT61/qkv0v+2/73+D/6n//BAPiDyE="),
    "penguin": ("Пингвин", "🐧", "cute", 120, "eNrFVjuv40QUnvgR2+PHjB0/ktyMnVw78XVixyBAsAUIBOKyYrVPHtssVKCVaBCCX0DH8hNotkBIVDT8DRq0xVZU1EiIhoYwzyR3WQmtxGMKy9/Mmcd35jtnjvcUAIEbzVF8CrQImMlZd+nSS6/fvHnjnbduXD4/BwDd++LL+/e/+fTjj5597vmi6m/fvv3a+ZX337vz8z3r609K3Zm8/Mqrl9+8/uL527vvtF++Qn88eGb367tXr167deuWHcw+/+zObvftw+/vAuDvdrvff/txt/vp4YMfAPCu37gJQPTBh3fTkxoAfO3KG9unXwC8DTQd7JthDi3b0QBkAMKB6/kBwkOohgdh5DijOAGqJ83G8WQ6kBMAOplOJ5ORqXA0m52cZCQv5IT5YrE4DYktDUq3Wq7qkOSpWO3Mr6pqRUjjiDOtc4qrDbGI2HEd1BS7gdUIDI2UGdSYqA1AwzrctBXjUPPcyHM1w9gTbFvfBEet2P91oMU4DVJN4Q75HkYN3ayTBgXOxqMpUrhDth1PJlu1wjo+oexje8ANqPmM8p+P86HELaW/mGfEKlgHxcvVaumGFkYCa4yel1p5IMc9ipep9A87H2PnYyL9kxTMYVUVUf/I5lZ15eVDTey41lyvzzL96IIRuNCStjhCbUgaq1dsQO95uB1iqQfqbrSxx/EoUBi0WZiNJrGaDucn9PonczEBAuOU8o/HTboW5skp40/vmxvQca9arVzKzxRYZ3xryn8oscvYOSQP12K+4J8q/vqAG9RRs1eky3EgT0D5u7mHyyP+rWFCpW/W9IEB963TetIQBDuBOuo+uhvWVAccbCLqEHOPA3tMBdEL3MFkOomZIAw53FP5T0Yj3HKDDm4X1CENFYTE9mq5WNjECnWxf8b0H5GmKZgBnc/5Ok0+4BN0g9Hzgj2GJpd7Luxhp/sel9C2lSeEAx3XLhokiiCEyDfFv3Dhsf7RZpP2qXaQt+9tESbGXv8tZnTbvYFpzyndQGKlf1JIvWtM/9HYFgZrgJj+Ix7OHcdM//OD/luh/zzvj/RfH/SPIk432jpiw+Kx+q89cqx/M8N/0X93kLw2OI6GPsvtNFHxn2w8N+hxr+w7vYnSNN6ulcMMJ6T5byQTRAcCkf9UggBzev9T286kQekuFrPTMVF8z9zVcnnK9S4x4xtSPaz5cvqGscPEykT+0nn+8wMir2QNQqF/olIUiESESP5MwNjzE707yn8bmf+4wuEjrQicoNiLxXS9KMVEqqfr2sy12hDvAwRqGROEige4jkdMEI6aj7j+41yTct1S/rNsnAdS/xHTv2VZjtQ/i++VTUMwERN4et9sG0voHfY8/6dK/zBhAVJvsNS/jKDKc2TAdZrnbWrvoH+e/5H4L8syQSjNer0UDRj0vtMA9yWggH1g6gd9vDUAMwZ9q5vZ2Kb3XZZ6C8o2CuPYHk2mqEWETUIRpTuJ7cbGIV0UlnMRAIQMDboA5O8fTYB5wPdblz7NfzQBMn1zzE9fp3lm8POUGpd3TkjCTlOCM68SCUDikr8Yld8UHNMdzZo239TEOKD8e889K1UzTA25Zgn3HRChYv+vN66fkaZV47rpuz3iXIRBiezMnsZJ2YmOwZaw91+Twz2eTKj+43HaUtgFIdM/45/jAJadBufs/mnAO8O8Z3vQ93+5mKf2sDRavdRLHs40ATi68A+Xd+VQPbAdYWlw7AYUs+mdNGD8+ZG7cqj4M8ze/8fy58fnTwrQjQvVgElImqj3ofBp/dOr+oe+P2a0SYPYPtQ/w/F4flT/tNNRPD2qf2zGn8f/vv6Z0fqHxj/HPP4XhKj3DvL6J8os/r5BUPD4d52c1z90eR7/ddDIeicxhtxhNP+rE+EnrX/+1fpv/tj6zzrUfyz/PVL/LZ3GulD/YZYPLtR/Cv8T9d//wJ/gv6l/rf+k/v0TMYD+bw=="),
    "owl": ("Совушка", "🦉", "nature", 125, "eNrVlsvr3FQUxzO5Se7N6yY3mWQymTx+M3lO5jdVRBBaFZ9IxYKKdOFKXIgoiK66KKViERciKLpQcFMKLrpRxJXw27gRXLly5aZ/gYhbcbyPZH4zI7UtuPHCMJzc5+ece773WPdLkgUkfHZRvvnkgy4ax85UkuxXzj1w7YUnrj738DvnH7r07NkqTH9698Lm6ydvffDid28/vbn++Oabl369cfXzK5euv3ru5IsPn3rksY+uvX/lrdc3J+89ulpvbrz858knm2+v/v7V5Tqr//j04s3Lb2x++35z6+bml+ubHz/b/PylJOG/fvgYAvLa8+clyd2cXLh88RlJMiTWRtJek4GiqKqiqTLv0CDSgY4MYCKLmZJqY0cHLiGGmCh7/tgO/NALxHzghROMo2nsCnuGkzQAWU77NTb/aO5hV8cegXw5xVwUZeyVRWiqfHnkF2lRVFXK95Mk6NdFExdNbrZigl9WtJW+ytajP5gtWUPcZA0588RxZWFrkjyNxuNxZHR9t7WaHB1NJkf0+BpvLW/a0FRtt7Uz07Jk+UiRocJMbYYCHSEdBcjitjr3cgQcDxsaXwN64cqxwygOxAKGF0bUH1Hsin4ZJ1kAkwTrvLuDblM7bl3ZsGPLWZS/KoqySPn6mqLndVU1ZZ0isb/lM6Nqcpmv12omx6+RWL7VumCeJHNb7u12Nh4vFuPIVHoga7US/APh3t/gj63V9f6Qlf68QJUhnM0Q5GM6wPyhB9ThbIlWg8SbG0GcYVnMC+JoSrxVlBlilyCLIkJC3+ttQPLMhFk2n9FNW03cB78oQsZP3SvuQ1PViB2kPYZ+XC2zcplBceRRUDP+ZjHq/aHYSZ7nDhz8wfkXY8ovoI56/q4VF6ZV5VZqt/e/lSBSpR1zBAMn6LYfFGA6sece9zM6YOr5NPQAt1QAqTv8aUhI19IRMrKT0CF5QjAb0I6OSD0JAxljz53xNV0vzYntVcWC7dpK1pxkcV02lW92zFb0tFiW9EMKpWOWrYy/TpsqtcShRyil+Fnsjvrzdi6P/0x00/hP+/j3QNv4D/kArJ3016QZMgN5SCaNbmg6a4rXfxiBMygPM2KJ7OtmyNDDiU9c3i8b7ty3cZpgjw+Qz5B04gcAExzw/VWShbmDSFy74kAQJ2SN46oIdYUlpOLG5bIsyyZnWzJ98JuqyugHDkTTeVFXTVM3p/mfLuMsy8z+hBrL/7njWnv5H+3m/x6/pkK28S4/MKzTDxLjx3D7ASKECcH9iJaORnOHrINePAOH2ARjTPjxZETWhAQG5ddZODqLEAfPTRIvXcAPBNYYc34ef8afVQM/10Pdp2K3y+8vKX/T5AM/oPxxnA36p90n+O9G/8SdheoBv/EPfrLDfwYl2/hLVA4Bj/8pv4j/ln/Zx18fCf4s8h2d8/P4gyH+W35v4Oe4yh354QG/dPf8vd4pO+JH1U82dp8ApvhUigaVbDV6x9cEbKfMkE794Qm5VSzZNEx/Eib2MRdNFNg59UdO1nyABUm8Cl1IL4jL9fHYiaPQAaQuF1zfqHwmiRc3TenrCldzFNPs5/nPd+gA41/S/Jc1voXiLqkAxku76/VPXeQ0/3f0j+f/bfVP23//RzPYKZalHsuzkch3ZBqIJjnSVeFOx3NMw6Hvt6b17/3YtsNBASWq7yuMp1E21AM4T3UjzrHRh4MmjxvQ918W+a1Tvfeo/p2+/+Xy9P2nDjl4/7uQiiN9EHff/zhextv3XzuM//hf83/npnNLhqNOURTN6usfgACk9Q8c6h/LJo5u0PoHbOuf8LD+WeMpq380IXB5Ghin9Y9FMHENnOCd+sdj9Y+xV/+Uff2jAcafMv7RXv1zmv979Y/G+JO9+mc8Prj/+/yjQ/6uY/Vfzy/R+N9z/bfeqf/gQf1n3Vv9J+Kf3rH+S29f/42je+D/T+rf9f+k/v0bA7TlPA=="),
    "cherry": ("Вишенки", "🍒", "cozy", 120, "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"),
    "donut": ("Пончик", "🍩", "cozy", 120, "eNrVljvM3EQQgH1+rXf9WNvn3bXv7Dv7zpd7kftDRQoKkCJAAYEUIYiiIKVMBUhIKB0FZQoQNBESiAoJSijoAVHQUVOkpqWjCjN+3R0IkFAaxr/tndn17/lmfDvjXTE029JsojmmRmyN+Jp368qqdCOm0cjgH9649vCde5/deunjN+++/8rVq5l88Nozn9+5/sN7T/1+P/ro5vVrl9Qnt1/84u6r391//cHtZ3991/np5o0v33jhraenX999/pt7L//26ezhB08++jF/9HPx6Nvc0IiB73Is/KNM85nGf/nqzvdvP8e0QNdsrZGRboy0XkZmezeN5oZXyyYOWhqV2oy5nh8AhQEHDyPXDXw/HicCVOL7THpJkoSJq7ime6nrZpPxeJJNpwmj3M1dlU+KYjLL86nHbcXmUcjsYJoHU3dsi1S5yo+i6VQpL4sFKVMV+n42yVxXJhXXJmU6T/y8yplMq9IZ8cWijNNUzapysRDgoiiXy0W9WC6XJargsyhikEK0AOYAisNVK7q5Ooquw+WS3tnWeCFWP4STF4HLAltYoOgrrqQ7Bf5qHHAwED8NPN9P/CwD/pUJMy5Lx5OJnLpRYHF35rr5BGSWTxXyJ2GYMNsOc6bcyhbzGGKVe9NpHgGT4CXEDoIXA3+WVEIfNzIbz5icV6W1EhNOxGTuR3FVL4uOgNcYgLoA90wdhJRlFRd0pa/OBNRNI7qz1Ted6P1Q3/amDYX8owVPTmyWYP4LstnCEajEdX3kTwSopKoriQEIpTsXm02xWCyRYQIplSHdQL6WiyH/sIDbRSECyD/D/LfvKzA4ystjgb5ZThH3+cdZZ1PEkP8I8m81jm546s+qGvLfOr4hXf4bj1GPJ5D/FuBEjswn/Bv9nH97zu+AcsbPQeu//81WL0rkT+TAv/w3/uKMH5zl5/yb7Tm//jj5dyDU2v1V9pbVmK0dDUhna9dRTmGW2jbZ7YfVO/+JWorWgMsoi5B/xwmqe4uHM/j+E9K9i+6Lywp+46Jbbu3CcazcsrB2hINm7SBkcV7Zw5sxhPD9D3oBelXT3WAQ4/HSPvoP/2hi76xTw253BmpZ8PThL0J4c9tT2un2MGWdLEP+w7637g8Nf2uASXJo+Q+DHiC/JMPzyO+qfoG17/iH+Y5/eHPHP+gd/9G1hv9w4ivwH+jhzHnrjNSCWcPY6kYn+hYucOqUgNBG2RrEDmQURTKDDR9UEc1VouCESyQMrubzuIovx1V1WUlJiqqE77CVsoztYImjelHXjbkQoHQLwLQUerDA7bpuNqxl7JgGD6qykSoT6BR6RkHwbqLB6RzWHaf33EQx/ou0G+Fad44FYN3tkvq63yQxIHTY/yEgiZQJhKPZ/4VUkQSJlGeDAcoBTMosgTVKrCjzYAr38BztVMDapK1/sCAStsrQHuC/BB3q3zyUGG8PzTOsf2kkQ5yUKin5Kq6h/iklIf5pPTFNUi/rKk3ncQkDbporEtcQUQhmHZOVCceKiAL3GNKwtNVtKHqatiFbTtaUEjrURR/bgoCtm1JpwoRFKM6um5qpJHwQsxDr/xrrLZORhHrkRdIGA1dRBs5hAwD82gl/0vKHR/7shJ/BLWv5mwDAY9mRP8w6fu2cfz064yejkXbKr43g0Hr+rv7rPabe9zwWMaD/6RsD+Jr0ptFJmgYHxxalliaE0zxA7YAlCQvyQtM1g9tMYa68KGHY/yg38Vp+6QG/Ffh9/yPDjCF/3vNDJwT1X7qq7X9Y1//M2/7nsmIn/c84S4/9D0Q8fkz9z0Uvo+PIvLgI6AX82BoVr9j/wc1sVKx/jEH/B2vgaPq/EOsfE6Bi/9fgMw/wLkzl/qn/i/r+Lwmx/4vCpv+zj/zY/8m/6/8u/rn/AxdP+UEFn3v+FsAcQHH4/+x/1WPrf/8Ai603Aw=="),
    "pizza": ("Пицца", "🍕", "cozy", 120, "eNrFlruv5DQUh513ZvKaceLJO5lknGRmMkmQoKBDotj9A6hgJRqERAWihgIJ0bAS3TaAtkSCHlFDi0SPBHTQ0NFDOHZy5869Wu0uq5U40jx+zrF9PvvEPuYLKkILhBpbfOfV9W8fr/75ejP+QD5/3dERGr+Nf//ixXu1MP4Ujg/vjD++O95/ZXw7cCRBQ+jlXB8fOuN3b45/fTb+eX98cGf88KXxl49+fUsZv397/OOT8a41vp+Pb2wSFX15Vxwf4L+/ec2AYe8hBaGv3qvGn48rkB/g8VNfQkhGSERgAvxKsqJqSGdSR6KmqupiseRaR8bCVCzbWVlrhKHBNU2PbPwgjFxBgIZYVYKQ+EmQSqw7ij3iZLm93ZKtIcIERbmzAju1SEqpY5fgUcSqba3CaONkixLhCiEjruua2HQXg0AYRi2MEsxFkwnC/EeffxEWKrCzfHZrmkZvmsLQZNltMCj4ErWFqaqm1ghcSqqpKJaT7JnGjXYwdzQldb7kz42DuiO+T7YB5f1j8M2dNKKRjRsYvoT1qLd2WAdRgaDlWHpWSFMno47BB2jE9uBHlPjOFugbVDXgcsryKCL7OYLGjet2Y29pwfwbBBG7pbxr4yPiDQ1mM1fr5tqwAE2ouTR0U07WdV2Puk5wJc3o+o7JrhM1RTVN1e0aJhFbDsVTrAJE369lU91ZxHFspptGNhc727e3dcD9JVM50Si1w20idTBy7FlWndtpYm+kTofn3sGps8Sqw80edN8Z7SIM0rBeRUzDEAWsh2+HxIp5QEJ3jFWaE0gXnTfAJGWdhWkUHOeIm86oqe9Y4qQ7GOcYL1ahyHy5QSDGjqyvnnPowoXfAQzBR2T8XIE8lvLCNE2DP+kGSQF+MHdoBhhJgzfgRIPAFkGjQWMJkEZ5bbnM34DVoWlqbzMqDXgYNGXHkt23yWbPNM+HmpDc4rpj+bDNoXsdLfl8g+El/oZkThLD3EOnD257sC3ih9mRNUAnMW6zU2rnxTDHr5eQUiRhATGDb2nhb3N31kMHfeQTOeuBR7JcD2d+2H+pv+IXJJnv/9BzaXimCfu/E5kGYMZvBZbNujPJgCd+eO4y6ad2lgUSG7mEZMmdKE0C/4I/SU504i9iJci2M38/80c+zcJkJcAEELrh2Yw/yHgA0Mlt26yF/XenBcPDMYYUIpbGJpiA9nRD8/2s2SDusj3MC8xbhuFoTIBPzV88kr98Wv70Bn/4n/gji17y7yZ+44q/eAR/SvMzL2S7S9uDNU0wNVUC8HfPkT94HD+/IB7Pn17n/8zPXsiZnxI4Mos5/xk/5L/jXvPnwD+9cBPQkqTW6rz/PVpLZGefNYyzdovy+e5/8KT9fzI/vuS3p/f/gv94yQ9H5JQPZ34izfsN3zTxnZV05u9FiXjRftCvdn8oXFGDgJlh+HD+hqkG9YXmMX6xRyCbXlocVM+zlmtwaBDeA6FD4FIvQON+zy/AaFU7LvOH+/AE51+UZ5bU630fs/Mvt/n5x3Tp0aCuabIKUwq9mwrqgzCM+JpgHgG7Dzd26CQrHoDQs4LBoXAkGjxUaCvbbEvbEq5DHnHTGycai/3Zql5aur3QnBsw5v0urCr4ZHMFBAWHVPD6BmEdkoWd/zLX8JGUA1QAC5mVHxjx+8+hDqVM65UM/IlvAz8vkLSDAsvBz38XHKod3H/8/If7D1VIaD2oBeqEQNseNHLhgtyGaZjFpYh5AOz894OymEueCsH5T6CQE/DUUkEFFaMKn2sYiL+4UdTAOMVMMw+CRVHAN3z0a4dn4LcewR/8n/z6JR2+XeVhXKyFGy3reYFYGbmubhhIV5MVWbxqAP7DQVWlyVGUzYNyattarI5MKpDwbRuX7uQsHxanNjaKua/rKW0rgeP6yLW482LxckoD5K0AjjfErYfPaEWxvqWnCP8FYsluPQ=="),
    "avocado": ("Авокадо", "🥑", "cozy", 120, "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"),
    "ice_cream": ("Мороженое", "🍦", "cozy", 115, "eNq1Vruu5EQQbY/f9rTt9vPOtN8zfow94+EPNiDjC5DgS0Ai5Q+QICBCItiIDAE/gISIICMCERIibYJMuf2ae3fvZbUrjq6u+3RVV1dVV/X09h2VI9sN0eCPI83d/qN37Q+u2xRb/RfK1++LP3+S9D9k/Y/Ns2LXf2f031j9c5NI9pa3FUT6/s/fv/+0/+v5L5+/p3J2/5UtIVNG5scfPuv7n1Rk9i++ffHrZxoyJWQoyOj7v//540sR4b7/TUJYRlse6QLSRaRLSOeQxiMN3YDjNjeM529lCESCKN1QWRIVdaWCqGq6tlJVVfTtzLkNVoytaWk3+qql6NqteVW/4YgjSNWkBx7ch21z6G3hDBBcz+GcCbYsYD9w7maqqqoIIA7T5RzNVAAaNy7gHKxvt1sdTwZASbEUU13sIbTTTUi5PXHOUQ3DxA4/yx0iSXg0/mrAufDO/4X9fm/TMAr2C6i996Ig5ugyQxI/nMfxXtZSPw1ETBjP9tjUhwwoEoyH5ZudYSmQA0LpqCAaOkCCpSOXBrE2ajNumKauxty8gaAYhiHN8j3dY1GV4tWdlxBnWbZ/Q+R5vslDN8j5fAYP3COUO0zcyQU3Chcx8NB1Ey/AOdOgOTkeYaJICYwHbnt+kXpbLaYDz+NcNRTLMtQ8Y+splXeQkJ3M1AFZDr1gacsGGRUNU9fo7MAhl6HiRDC0gMgkvwFlWrcTB5q/Fsqy5Fn8cTmDlp4blAtHZXisUnmZoGV69FOPlDmjNbULN4lcH+d04Pyg7rrVMYDhxN2jW/nhZIHSMB2yMxus61IxLAPX8wZZKZqWkpX1vGGNDUOJ63rx8CSJuFzpyzhkp/L10DSt3YTHAjfnZgGcv920bNieSehXlS+dL4zHoOxWbuRN8jPx3QTOPgqbclx7rKooqo7RaKEVkqpyqygJLmyDUyNuB+jyuOH5LFtQ/4bWjPbho5oWdE87+XNqoXpMbdqOGYD2UNvTxNuWiKoq37r/AO3pcmofE3Zd13aCF3bDaEJ9DaKwO8+0aXAUedn1OtK2kY/Hwuu6mXdhVBRJeG0ZPXd4SJDrCx2bqLvwmER+mmLGr83Bq/yi8CuP8baTmXqVeA2z2LZekkD/pJMHl060dgBFHu1dr/IOLlBDnR28dEP3KGT273IVjZ2pLO6DQ6CurfFczxIkbLTWPZaXvbCmDEq0FrzDkk/2HzsLxYCgCps9U27xcWgAKAi24tAM8ScQz8jPY/xFlJK2HVbLTL2KCoGd4aUJEkhAmgb1eawHicVvzUd8tjUoACiY81IQQ/xyu3LDMpXDXDHnBlvGWl9DxUiqOFtbGiHHDzpDEKYWO9Bxgn9lA9EyxAfuQOncerkX3mvF0vODUMLCtE0uRFXi+0US1HS+LqBDosTLayaXi2hoqDSEpew2UPUhfCUbL4ATFSAcQxdHMVMYGma5L7Ia4jcUujogDema1eHCOQzxP3p/8OSW5aUQlvS+Rv5wSZzFS/x1juVbGSq95A3jjx+J3xzjj9f4d0/EHz8Z/+u/FPgnHyG8IwjOPQ2brCt53r6h4yck64tLJnhezTvgnagVHh43tJ3hvQAJkBx7sqbB9bnVZju2I5rw8yrccN00dmTmvIMhYdrqHM9D/8/q6O2x+Y95wd5sNutjmpMI+xIBTZMQvywP/I4xDrMHJ0bj69ZGGN7SioLvuPnlLUIGNBBMcklVrJ08qQMf41+sIxY/4taH/RD/xP8FX9JQ+A=="),
    "cookie": ("Печенька", "🍪", "cozy", 120, "eNrllr3r5EQYx7OZyewmk/dJNi+TyeR1d3/ZvY0KyqGohYLI2ahwYmGjYCOWYiUIllrK2QkWcoV2dnq9nQgW2gnXCP4HKrg+k/29eFxxp56o+EDIfJPMzPN58sw8Y99n6ZqPtYcj/ao0XtsY156u+4Xm6trnL6Q3Xt7/8NZDh48eO3z25NuX45uv4B9ft355M/rpHfnVq+Ln9x44fPzg929sDx/e/+2L2jfPazeuaB88Otc0zdA0XdOuP9ccPn3i8MVTh5svHb585nD98cN3V3+9dvnwySOH91tf05CmLTRtpmmHr581Nc2CxrsRdJ/pCBs60gmaafM5WpiWYVLTtKlhOHPken4Qsig22DIMPYTdJE3OrsTFMyeDe+K68CDJcgLjEUJ0ZYTAXHPl4LlNan5h2j9unBec8xk4y7lQzYIXuIxlJS08Ca6zynBkXddNSHghCKubwGrtrjHNADplVS0taVqSOYYdCuJSGTp9bDVNtKqXOvJiYxnIrusa24oDjFy2pqZVVZKuSsfHKPVl7ziUmgZdBi4maeZLxiQ1HNq7KeEoyTwqW7pmQZLk4CJK0hTCnaZpkm8EOIgy9SvSNEOCC+XzBmEM8Z9zJY+A/PcNUUwmTuUJ5xtCBmhsQcGlh6xdMYPwSW5zy2rqrq5YXvCtKBYrx+mbbmeVywVMgHdNwFpqt6VDG8SLsOukZCW1o2XVuZd0f2eXZR/KupM98yEePQ0XEI+mbSd+iE/Uyp3dtm0Qg06CIDJLGNG0VsxFJHP71sSxHaOSqnjgJGHRkrbLgHkJBpY8SYO+7wMP4lEIcB+lU3amab5X7m+5nmdZlutkgpt4Z2Sj2LYX/Pp+akyGQrZasZycygv+abhzfnOdQxfFH7Qt8OPeRnzvdp0te5NKtm7qpAD+yjTZou12klJfxx5tF+UK+tsr0/ARVvkR2SocbbgAfjcIo9iktLX6SPGnPm1LFNsW8HupzvPEoyzuW1ZaQZJv+SxL3Z5SqgKQKapNniae76mEIMphznEGwcgw2h/5OScIoc1ZVtwtv70+5Y/O+Jen/PHEDwlbIT5M/Az4l4p/0P1u4pfA3yt+wFkYil+uyokf8uiMP1T8cRhZR/7j/7+dv/8j/Pw2/i3w43vBv/4z/N5f56f/c/57+//FkX9zuj+KM37Y/4SSA/BXwN8wh5+IkyKEcgD8Xa/yvwD+jrG2rewSs5XON975+g+qOiwQ7H9m2asdT7a2yn/Y/0p713VVa5bA78P6XwK/bGFfAO0G3ggG/FStfz0dxzRL/NFCIfVTcpJ5Onipw7bBAjcXnOz5SQFValx7STYTx/8JfmVQjmfgvpi2+ROBc0A+4beY+Bfwe2f88o787d/AL4QYhNjo+l5AWQQlCqH4JTN01YZnOes7KP9Q1AZVNRe9Y8hd3ZhQ/6Av3lWhJWUFp6WqwWII62ZlA78dRU3nbnRf0QSmfax/CI9u7mQjBFRO9T/PYGKBo10rpap/G/DnUjEbqbQs2bv46MPMG+F4Qf1EP7pYkGwMVf5PUn0j3In/VItLAsNyIOJMw7nFQftzef5UDMOwH4YZnBaGU9sPKOxhCZdoD2+G+WCwCvC7KIc2vM2ZEe/q2h6J6jmgnWUwu6qidJL7GMiq3rJXzl4NSVg1jmtmNg1S3Qc0jrAS3Wgc8aQx3OGr0c/JNB2Cx/P5oJPhwp/pmu+P6pbbPbE78ed3xb8859/9l/h/A9dMUiU="),
    "popcorn": ("Попкорн", "🍿", "cozy", 110, "eNrNlruv40QUh8eT8fsd24lvEo+dOPFjYhYh2IKCig6EWFEs3QoqHgUVxdIsoqFB0CEhSgokSuhWooCOlqVBsD38BwjBYs6MH8m9F+7Ciot2Eik+cybH55uxz+9YjyKEJIQmCC009b3rV5/TNBNJzDDau0/88fVjGCEVofana+2dJ1+qgx+uP93+8vwJQvdeuHr78W0Frpsvt999cO+1Z9t3Xm+//PjXT99of/6+ffNa+/knBLwf3vrtxjPtj3fap9L2qy/eCsz2/ZvtZx+139xub73SvvuqjNDdt19UEJLRpP39W54MRhMiE0WCrLrcVKLpmowMPmEgU7c0GyYc7pOQ4nqWpWmap+sqwpI/BRMW2JrnBb6Bwsi2wW1bM302D2G9G58sLH02Xa6SqYQoCtIkW2+Wm/UqDxCmaLsrVuVmCf58iygPUET5dDldR4mMYDeMrKiS6TIr6zSEbHiAGCKsynRFEQ+4TeNiXlZJ4YrlKIwhYp7mxRbIeM4q2VVlTFTUAcJQtsRHg2kYCDHkOBBKmOIAVMuTxQRGTLecib8nPgMfbAcBYFuXHQL81Oj5rY4fn+U3UDbwR8nUgBuN/BHwU3aan+HT/JAB7vnXO+DHIsDAzxNiHf9a8PPlKKzTnt+ggmfkN07zcxOfH5SypmlMk9HOOni6GWWiOo5MiPoId4fBXreShW55033gUxxWha27ntbxY4qzOM9qi/PnGcUmBv75EvjBDnBjYuCPys0V7t9ik/EAUcn5q0TGDdw0K2LYjznnx0wEqJP5OirTyMQ8IOdfreO8cMVyzPnBC/y04RlilaSCH48oikN8jCn+y3FffjUU/PLAH0dpceCP0yh1PfvAXwO//U/4y4eFH+BNs6Hn+JsDv+OEE3PghwyjItuP/LssdWeLLM8G/mK3WJ3nLwNscv4kEs+/4G84fzXywy2aY/7mYn6+fOAvgd/8O/7tBfyMdfyMddYRPzvHz8T5j/xs5E/jiPOzjj9OV2WVZ+y/5mcX8jOR4YGfneZn4njvP/jLYDZNb5jNMG/2l4qvwlA6t0/cvZtGWQ0/W7+h4n3YaLp+wp8H2lB3l89nw/vQmJTvx7rfDwhJ5V33/PN6QOEOfiT4s3VcyNSEj1tA/VtC/Yt9CGdS4IcIFfCDAV85TRPOnwQQnSfswGGUu72jjJlPHBJ2V109dHSi93ogYZM4xNM1V8FYOKntDfoHNRM7ui70z9KICgoZrgb907xNCKU1qhfcbc9W+VyBGst5y/oK8CUbJAm9m4/6RzGS62P9k5A/1v+C6x8IqKj/83K384/1L0/nPOFB/+KkCIT+SWHV6V866J/P638FFX8UeLYlCjrIAVIc3+ltSVII4fpPTLHekEwdqjnn96n4M4EN4AKn20L/A49vANd/K1C4fFtc/6Ae9vqfHfQ/M471P3og/cf31//63+m/6H+cHlfsgt+fvyFMRbf5+Xt9/zPRu/7H4v2PcdT/WN5G9D/62f4nry37gfsfaeTfXVL/IxmCH/fPw9D/9Q3hcf8nHfd/1v/d/10af9f/Gkg6w28YDxX/pfS/fwIifhBw"),
    "watermelon": ("Арбузик", "🍉", "cozy", 120, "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"),
    "rose": ("Роза", "🌹", "nature", 120, "eNrFls2us0QYxx/Kx8DMAAWmUCgDtLSFUnxfXXsBboxb916CiVdi4nW49hLcuTRu3bh1aUzqMwOccnzzGqOJkpyTDENhfs///3zwDz3wzkC/APY1RN+D/xX4nwKj4DHwPgb2PcCPYD3g8oCPHtA9oORAf4X4Fwh/g+gBRwb0Z/B/Av6A7AHnB9QcvAeED2gfkDxg94BrBN7vUf2dei359Ev+2bfJJ9/kuy4MGa0+zyjQH4B/cmMMiAcU8DI2G9OyHQcILlzwKOO+H4Tchq1ab2jkxywRgeXu8BFDMJpm+7yIEhsO4G7jHG+kLC0jgxB83pB8z2hZ1Wobf3AoeCPTpKoc4qr1UXDJ87SsN2ofCIm4zJt9VHv4Y8Bvbpo8b8IyO6jzAOzAPkl5ag2Y1me4XLvueoX5Iruuv3Z9d1tu3PpbN0Dfz88rqNWuZsTN+/Lzg2fbluVsjJnfponv+1IIQ593a1IpxzSUgYoHni6kWZYVIowTPDAhBg/pGGcsLq2jS/ABOxAJpWVdGorHJU6eBwUrq+ioPoDx5blsClaV+oMqoBx5o7LS+/gCMxB5U5WmDgfikfYkT6m5dReeDq9rh4GYrgPyD313WPD6iX9FfBjezw+GY4/mxtS0qIZNa61+DFP8zNQPaVzw0FbyghMhfiyKiJVaX6+paJamNK1b151OXyRoiLrSchKCcjcyZij/xLMtUP4givemshf+tY3IuWCTXTBeXs4xIGWsP6cO65xkvpKf9NcL8i8EZxguw3UYLu6y7nuMx4ofLTgMZMV/f83vma1tabPjdbRp4/uFCCY3gsNCP2VhE1JbH8CmWcxCgfiTPimqn8Yjq6OtltPjIkkprepxVtNuGh6yuJ7kdokhUG1l/ykeZFs06IcwfbG/HXCMR9lO38f/5imXp8th5r+TYeY/z/uXy+XaX9b8Q9dD/+IH9+x2gwvra81/NGzLzKyjDjc5OO3e90UYzAExqNI/QYSJ12vHCPWPKPKrL1gFxYiMbOYhDs/reKTVrDfaPW8agfrX0wsPEDeL/ur3W2Ki/rlk9eQH1F82GIBX+ueo/wdzPIDcrlgAUOH7rG6v9O+7OT3IO/oDvHnt/9f6g+PYsWlZhqo3mM+mSoB8H+jzYLlqmV/QWIpR169j22L5S4s9TRQApn+RjVma0UgbWPEGos5oUk+GRj153vBoCQBxVf3Lg/iZAJZKgILN9VAngDJAdFwCsNH1z1sMAMoA1+tttjRxsfihARZDYP2DS/d2Xf/e9GiINf9tePuyIlvHtttx43hLA2AsUCVAOmSnEtik+yBlezEXQJtTjEAow5R5OmBCYvqnlCUoma7fgWoASbWfGgjyyEaySDWAg36/zCUm/OwQ3RDwCSyAxlIAuZBN8ioDZBG3czzQ4LMBdhONexnQAJcLmQ1yUPz9bXgpkODuumElON4fnn5Ago1pWqZhLHdazHlVA0zXnRpCFtRjFAZiOo2o2ixLclHEmzlhI+THIogVceIJQsVfWxOfge1NYgOoNuQwr2Uj0hV/MzWAhd8OcP3kJ+/jvy9+eM0PPUH+4/DUHxQ/rPjvT34UGPW3WseZPk/AZhXiC6H7OR63HZtijEPeqAqF6uwRH/MhjOhR9XtHdYAYb5Xm1AHaoIhpWtWRLlkqwWWQ4LqdC1wbCLwR1S1xX/odL9LanOcBQwScy6SaKzAa5oQNcHRWBbDT/l/y4dJ3nXL4rPdZ8d9vK//Da/+f0f/356aaf0Z7s3nOP7myfzDPPzbOP9GI80/2Zqe2hbL/XoaRaoCYzpGef8Z5/lH9vNH2nxsagajBeh9VtZYf31hgAeQv84+rCiLOP/HcENT8I/X8s/178w+4/2D+WSXHxL/ZLPOfQ1mj+JsVfzxWOP/9mR8B0D2FnOe/eJ7/RFM/5z+80Dn5NP9p+x+Ld+a//N/Mf3r+6Vbzz7v8h7+Y/947/zb/6fxb/z/z7x895sJK"),
    "tulip": ("Тюльпан", "🌷", "nature", 120, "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"),
}

def _v15_pack_fn(_k: str, _b: str, _d: int):
    return lambda: _decode_pack(_k, _b, _d)

for _tid_v15, (_t_v15, _e_v15, _c_v15, _d_v15, _b_v15) in _EXTRA_V15_PACKS.items():
    EXTRA_THEMES[_tid_v15] = (_t_v15, _e_v15, _c_v15, _v15_pack_fn(_tid_v15, _b_v15, _d_v15))
