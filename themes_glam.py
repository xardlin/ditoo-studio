"""Glam Y2K Bratz & Sailor Moon 16x16 animated LED themes."""
from __future__ import annotations

import math
from typing import Callable

SIZE = 16
Rgb = tuple[int, int, int]


def _lerp(a: Rgb, b: Rgb, t: float) -> Rgb:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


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

    def to_bytes(self) -> bytes:
        out = bytearray(SIZE * SIZE * 3)
        for i, (r, g, b) in enumerate(self.px):
            j = i * 3
            out[j], out[j + 1], out[j + 2] = r, g, b
        return bytes(out)


def _sparkle(cv: Canvas, x: int, y: int, c: Rgb, phase: int) -> None:
    if phase % 2 == 0:
        cv.set(x, y, c)
    else:
        cv.set(x, y, (255, 255, 255))
        cv.set(x - 1, y, c)
        cv.set(x + 1, y, c)
        cv.set(x, y - 1, c)
        cv.set(x, y + 1, c)


def _bg_twinkle(f: int, top: Rgb, bot: Rgb, stars: list[tuple[int, int]], sc: Rgb) -> Canvas:
    cv = Canvas()
    for y in range(SIZE):
        cv.rect(0, y, 16, 1, _lerp(top, bot, y / 15))
    for i, (sx, sy) in enumerate(stars):
        tw = 0.35 + 0.65 * abs(math.sin(f * 0.75 + i * 1.3))
        cv.blend(sx, sy, sc, tw)
    return cv


def render_sailor_usagi() -> list[tuple[bytes, int]]:
    stars = [(1, 1), (14, 2), (2, 12), (13, 11), (1, 7), (14, 7)]
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (26, 14, 58), (82, 24, 92), stars, (255, 242, 160))
        bob = 1 if f in (2, 3, 4, 5) else 0
        # Twin odango buns & blonde hair
        for bx in (4, 11):
            cv.rect(bx, 1 + bob, 2, 2, (255, 214, 70))
            cv.set(bx, 1 + bob, (255, 242, 140))
        cv.rect(5, 2 + bob, 6, 3, (255, 214, 70))
        cv.set(4, 4 + bob, (255, 200, 56))
        cv.set(11, 4 + bob, (255, 200, 56))
        # Flowing twintails
        sway = 1 if f % 4 in (1, 2) else 0
        for y in range(5, 13):
            cv.set(3 - (1 if y > 9 and sway else 0), y + bob, (255, 205, 62))
            cv.set(12 + (1 if y > 9 and sway else 0), y + bob, (255, 205, 62))
        # Gold tiara + crescent/gem
        cv.rect(6, 3 + bob, 4, 1, (255, 224, 80))
        cv.set(7, 3 + bob, (255, 70, 120))
        # Face & big anime eyes
        cv.rect(5, 4 + bob, 6, 5, (255, 222, 198))
        blink = f == 6
        if blink:
            cv.set(6, 6 + bob, (60, 35, 55))
            cv.set(9, 6 + bob, (60, 35, 55))
        else:
            cv.rect(6, 5 + bob, 1, 2, (56, 126, 255))
            cv.rect(9, 5 + bob, 1, 2, (56, 126, 255))
            cv.set(6, 5 + bob, (255, 255, 255))
            cv.set(9, 5 + bob, (255, 255, 255))
        cv.set(5, 7 + bob, (255, 145, 175))
        cv.set(10, 7 + bob, (255, 145, 175))
        cv.set(7, 8 + bob, (240, 110, 140))
        # Sailor collar & red bow
        cv.rect(4, 9 + bob, 8, 2, (245, 245, 255))
        cv.rect(4, 11 + bob, 8, 3, (36, 86, 214))
        cv.rect(6, 10 + bob, 4, 2, (255, 52, 92))
        cv.set(7, 10 + bob, (255, 218, 80))
        cv.set(8, 10 + bob, (255, 218, 80))
        if f in (0, 4):
            _sparkle(cv, 13, 4, (255, 170, 220), f)
        frames.append((cv.to_bytes(), 190))
    return frames


def render_sailor_luna() -> list[tuple[bytes, int]]:
    stars = [(2, 1), (13, 2), (1, 10), (14, 12), (4, 14), (12, 14)]
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (20, 12, 46), (72, 28, 86), stars, (255, 232, 150))
        # Pointy cat ears
        for ex in (4, 10):
            cv.rect(ex, 2, 2, 3, (46, 30, 74))
            cv.set(ex + (0 if ex == 4 else 1), 1, (46, 30, 74))
        cv.set(5, 3, (235, 130, 195))
        cv.set(10, 3, (235, 130, 195))
        # Head silhouette
        cv.rect(4, 4, 8, 7, (46, 30, 74))
        cv.rect(3, 5, 10, 5, (46, 30, 74))
        cv.rect(5, 11, 6, 3, (36, 22, 60))
        # Glowing crescent moon on forehead
        cv.set(7, 5, (255, 226, 86))
        cv.set(8, 5, (255, 226, 86))
        cv.set(7, 6, (255, 226, 86))
        cv.set(8, 6, (255, 248, 165) if f % 2 == 0 else (255, 200, 50))
        # Eyes (blink on f==5)
        if f == 5:
            cv.rect(5, 8, 2, 1, (255, 210, 90))
            cv.rect(9, 8, 2, 1, (255, 210, 90))
        else:
            cv.rect(5, 7, 2, 2, (168, 80, 190))
            cv.rect(9, 7, 2, 2, (168, 80, 190))
            cv.set(5, 7, (255, 255, 255))
            cv.set(9, 7, (255, 255, 255))
        cv.set(7, 9, (255, 150, 195))
        cv.set(8, 9, (255, 150, 195))
        # Tail wag
        tx = 12 + (1 if f % 4 in (1, 2) else 0)
        cv.set(tx, 12, (46, 30, 74))
        cv.set(min(15, tx + 1), 11, (46, 30, 74))
        if f % 3 == 0:
            _sparkle(cv, 2, 5, (255, 225, 120), f)
        frames.append((cv.to_bytes(), 210))
    return frames


def render_sailor_brooch() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        pulse = 0.5 + 0.5 * math.sin(f * math.pi / 4)
        cv = _bg_twinkle(f, (56, 12, 66), (132, 34, 96), [(1, 2), (14, 1), (2, 13), (13, 14)], (255, 240, 175))
        # Gold scalloped rim
        for y in range(3, 13):
            for x in range(3, 13):
                d = math.hypot(x - 7.5, y - 7.5)
                if 4.2 <= d <= 5.4:
                    cv.set(x, y, _lerp((235, 170, 42), (255, 242, 135), pulse))
                elif d < 4.2:
                    cv.set(x, y, (255, 92, 168))
        # Heart crystal center
        heart = [
            "0110110",
            "1111111",
            "1111111",
            "0111110",
            "0011100",
            "0001000",
        ]
        hc = _lerp((255, 36, 108), (255, 195, 230), pulse)
        for hy, row in enumerate(heart):
            for hx, ch in enumerate(row):
                if ch == "1":
                    cv.set(4 + hx, 5 + hy, hc)
        cv.set(5, 6, (255, 255, 255))
        # Side mini gems
        for gx, gy, col in [(7, 2, (255, 65, 105)), (13, 7, (70, 170, 255)), (2, 7, (255, 195, 65)), (7, 13, (90, 235, 145))]:
            cv.set(gx, gy, col)
        _sparkle(cv, 3 + (f % 2) * 10, 3, (255, 255, 210), f)
        frames.append((cv.to_bytes(), 170))
    return frames


def render_sailor_wand() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (24, 16, 62), (96, 26, 98), [(1, 2), (14, 3), (2, 13), (13, 12)], (255, 240, 170))
        bob = -1 if f in (2, 3, 4) else 0
        # Golden wand shaft
        for y in range(8, 15):
            cv.rect(7, y + bob, 2, 1, (242, 188, 58))
        cv.rect(6, 8 + bob, 4, 1, (255, 224, 96))
        cv.set(7, 9 + bob, (255, 62, 118))
        cv.set(8, 9 + bob, (255, 62, 118))
        # Crescent moon top
        crescent = [(5, 2), (6, 2), (4, 3), (4, 4), (4, 5), (5, 6), (6, 7), (7, 7), (8, 7), (9, 7), (10, 6), (11, 5), (11, 4), (11, 3), (10, 2), (9, 2)]
        for cx, cy in crescent:
            cv.set(cx, cy + bob, (255, 222, 74))
        cv.set(5, 3 + bob, (255, 250, 185))
        cv.set(10, 3 + bob, (255, 250, 185))
        # Floating silver crystal orb inside crescent
        orb = _lerp((255, 110, 195), (255, 255, 255), 0.5 + 0.5 * math.sin(f * math.pi / 4))
        cv.rect(7, 3 + bob, 2, 2, orb)
        # Orbiting sparkle
        ox = 7 + int(round(math.cos(f * math.pi / 4) * 5))
        oy = 4 + bob + int(round(math.sin(f * math.pi / 4) * 3))
        _sparkle(cv, ox, oy, (255, 200, 235), f)
        frames.append((cv.to_bytes(), 175))
    return frames


def render_bratz_lips() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (70, 10, 48), (156, 26, 94), [(1, 1), (14, 2), (1, 14), (14, 13)], (255, 210, 240))
        pulse = f in (2, 3)
        # Iconic Y2K glossy Bratz lips
        top_lip = [
            (4, 6), (5, 5), (6, 5), (7, 6), (8, 6), (9, 5), (10, 5), (11, 6),
            (3, 7), (4, 7), (5, 7), (6, 7), (7, 7), (8, 7), (9, 7), (10, 7), (11, 7), (12, 7),
        ]
        bot_lip = [
            (3, 8), (4, 8), (5, 8), (6, 8), (7, 8), (8, 8), (9, 8), (10, 8), (11, 8), (12, 8),
            (4, 9), (5, 9), (6, 9), (7, 9), (8, 9), (9, 9), (10, 9), (11, 9),
            (5, 10), (6, 10), (7, 10), (8, 10), (9, 10), (10, 10),
        ]
        dy = -1 if pulse else 0
        for x, y in top_lip:
            cv.set(x, y + dy, (255, 42, 128))
        for x, y in bot_lip:
            cv.set(x, y, (255, 68, 148))
        # Dark lip liner + teeth peek
        cv.rect(5, 8, 6, 1, (140, 12, 62))
        cv.rect(6, 8, 4, 1, (255, 248, 250))
        # Sliding glossy shine
        sx = 4 + (f % 7)
        cv.set(sx, 9, (255, 232, 248))
        cv.set(min(11, sx + 1), 9, (255, 255, 255))
        if f in (1, 5):
            _sparkle(cv, 12, 4, (255, 255, 255), f)
        else:
            _sparkle(cv, 3, 12, (255, 215, 110), f)
        frames.append((cv.to_bytes(), 180))
    return frames


def render_bratz_doll() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (88, 18, 66), (38, 12, 54), [(1, 2), (14, 1), (1, 12), (14, 13)], (255, 224, 130))
        # Voluminous dark glam hair
        cv.rect(2, 2, 12, 11, (72, 34, 24))
        cv.rect(3, 1, 10, 2, (92, 44, 28))
        # Hair sheen wave
        cv.set(4 + (f % 6), 2, (168, 92, 56))
        # Heart-shaped tan face
        cv.rect(4, 4, 8, 6, (226, 162, 120))
        cv.rect(5, 10, 6, 1, (226, 162, 120))
        # Signature oversized almond eyes + purple eyeshadow + lashes
        cv.rect(4, 5, 3, 1, (198, 92, 235))
        cv.rect(9, 5, 3, 1, (198, 92, 235))
        if f == 6:
            cv.rect(4, 6, 3, 1, (40, 20, 28))
            cv.rect(9, 6, 3, 1, (40, 20, 28))
        else:
            cv.rect(4, 6, 3, 2, (255, 255, 255))
            cv.rect(9, 6, 3, 2, (255, 255, 255))
            cv.rect(5, 6, 2, 2, (92, 52, 34))
            cv.rect(9, 6, 2, 2, (92, 52, 34))
            cv.set(5, 6, (255, 255, 255))
            cv.set(10, 6, (255, 255, 255))
        # Plump glossy Bratz lips
        cv.rect(6, 9, 4, 1, (255, 58, 138))
        cv.rect(7, 10, 2, 1, (255, 118, 178))
        # Hot pink crop top + hoop earrings
        cv.rect(4, 12, 8, 3, (255, 52, 152))
        cv.rect(5, 11, 6, 1, (226, 162, 120))
        cv.set(3, 8, (255, 224, 92))
        cv.set(12, 8, (255, 224, 92))
        if f % 2 == 0:
            _sparkle(cv, 13, 3, (255, 255, 255), f)
        frames.append((cv.to_bytes(), 200))
    return frames


def render_bratz_crown() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (46, 12, 72), (168, 34, 124), [(2, 2), (13, 1), (1, 13), (14, 12)], (255, 240, 255))
        bob = 1 if f in (3, 4, 5) else 0
        # Y2K tiara silhouette
        cv.rect(2, 9 + bob, 12, 3, (255, 206, 62))
        cv.rect(2, 6 + bob, 2, 3, (255, 218, 86))
        cv.rect(12, 6 + bob, 2, 3, (255, 218, 86))
        cv.rect(6, 4 + bob, 4, 5, (255, 218, 86))
        cv.rect(7, 3 + bob, 2, 1, (255, 242, 145))
        cv.set(3, 5 + bob, (255, 242, 145))
        cv.set(12, 5 + bob, (255, 242, 145))
        # Shimmering gems
        gem_cols = [(255, 58, 152), (110, 232, 255), (255, 118, 224), (255, 255, 255)]
        cv.rect(7, 6 + bob, 2, 2, gem_cols[f % len(gem_cols)])
        cv.set(4, 10 + bob, gem_cols[(f + 1) % len(gem_cols)])
        cv.set(7, 10 + bob, gem_cols[(f + 2) % len(gem_cols)])
        cv.set(11, 10 + bob, gem_cols[(f + 3) % len(gem_cols)])
        _sparkle(cv, 2 + (f * 2) % 12, 2, (255, 255, 255), f)
        frames.append((cv.to_bytes(), 175))
    return frames


def render_bratz_bag() -> list[tuple[bytes, int]]:
    frames = []
    for f in range(8):
        cv = _bg_twinkle(f, (66, 16, 62), (26, 16, 52), [(1, 1), (14, 2), (2, 14), (13, 13)], (255, 198, 238))
        sway = 1 if f in (1, 2) else (-1 if f in (5, 6) else 0)
        x0 = 3 + (1 if sway > 0 else 0)
        # Gold chain handle
        for hx, hy in [(x0 + 2, 3), (x0 + 3, 2), (x0 + 4, 2), (x0 + 5, 2), (x0 + 6, 2), (x0 + 7, 3), (x0 + 2, 4), (x0 + 7, 4)]:
            cv.set(hx, hy, (255, 220, 92))
        # Hot pink quilted Y2K bag
        cv.rect(x0, 5, 10, 8, (255, 58, 150))
        cv.rect(x0, 5, 10, 3, (255, 92, 174))
        # Flap diamond quilting
        for qx in range(x0 + 1, x0 + 9, 2):
            cv.set(qx, 6, (218, 32, 118))
            cv.set(qx, 10, (218, 32, 118))
        # Sparkling heart clasp
        cv.rect(x0 + 4, 7, 2, 2, (255, 232, 106))
        cv.set(x0 + 4, 7, (255, 255, 255) if f % 2 == 0 else (255, 220, 80))
        _sparkle(cv, 13 if sway >= 0 else 2, 6, (255, 255, 255), f)
        frames.append((cv.to_bytes(), 195))
    return frames


GLAM_THEMES: dict[str, tuple[str, str, str, Callable[[], list[tuple[bytes, int]]]]] = {
    "sailor_usagi": ("Сейлор Мун", "🌙", "glam", render_sailor_usagi),
    "sailor_luna": ("Кошка Луна", "🐈‍⬛", "glam", render_sailor_luna),
    "sailor_brooch": ("Кристальная брошь", "💖", "glam", render_sailor_brooch),
    "sailor_wand": ("Лунный жезл", "🪄", "glam", render_sailor_wand),
    "bratz_lips": ("Bratz Губки", "💋", "glam", render_bratz_lips),
    "bratz_doll": ("Bratz Гламур", "👑", "glam", render_bratz_doll),
    "bratz_crown": ("Корона Y2K", "💎", "glam", render_bratz_crown),
    "bratz_bag": ("Сумочка Bratz", "👜", "glam", render_bratz_bag),
}
