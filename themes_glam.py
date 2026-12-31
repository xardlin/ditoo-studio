"""Glam Y2K Bratz & Sailor Moon 16x16 animated LED themes (real GIF assets).

Sources:
- sailor_usagi / sailor_luna: animated pixel transformations from
  vams-skn/moon-prism-pixels (moon.gif, venus.gif).
- sailor_brooch, sailor_wand, bratz_lips, bratz_doll, bratz_crown, bratz_bag:
  Google Noto Animated Emoji (CC BY 4.0), tightly cropped, LED-contrast tuned,
  quantized to a shared <=48-color palette.
"""
from __future__ import annotations

import base64
import threading
import zlib
from pathlib import Path
from typing import Callable

from PIL import Image

SIZE = 16
GIFS_DIR = Path(__file__).resolve().parent / "assets" / "gifs"
_CACHE_LOCK = threading.Lock()
_GIF_CACHE: dict[str, list[tuple[bytes, int]]] = {}
_PACK_CACHE: dict[str, list[tuple[bytes, int]]] = {}


def decode_pack(key: str, b64: str, delay_ms: int = 120) -> list[tuple[bytes, int]]:
    """Decode compact zlib-compressed indexed 16x16 animation pack."""
    with _CACHE_LOCK:
        cached = _PACK_CACHE.get(key)
        if cached is not None:
            return cached
    raw = zlib.decompress(base64.b64decode(b64))
    n_frames = raw[0]
    n_colors = raw[1]
    pal_end = 2 + n_colors * 3
    pal = [raw[2 + i * 3 : 5 + i * 3] for i in range(n_colors)]
    px_data = raw[pal_end:]
    frames: list[tuple[bytes, int]] = []
    for fi in range(n_frames):
        off = fi * 256
        out = bytearray(768)
        for p in range(256):
            c = pal[px_data[off + p]]
            j = p * 3
            out[j], out[j + 1], out[j + 2] = c[0], c[1], c[2]
        frames.append((bytes(out), delay_ms))
    with _CACHE_LOCK:
        _PACK_CACHE[key] = frames
    return frames


def load_glam_gif(name: str, fallback_delay: int = 120) -> list[tuple[bytes, int]]:
    """Load animated 16x16 GIF from assets/gifs/ with full RGBA compositing."""
    with _CACHE_LOCK:
        cached = _GIF_CACHE.get(name)
        if cached is not None:
            return cached
    path = GIFS_DIR / f"{name}.gif"
    if not path.exists():
        # Graceful fallback only if GIF asset is missing on disk
        return [(bytes([28, 8, 36]) * 256, 200)] * 4
    frames: list[tuple[bytes, int]] = []
    with Image.open(path) as im:
        w, h = im.size
        n = getattr(im, "n_frames", 1)
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        prev_canvas: Image.Image | None = None
        for i in range(n):
            im.seek(i)
            dur = int(im.info.get("duration", fallback_delay) or fallback_delay)
            dur = max(40, min(500, dur))
            disp = int(getattr(im, "disposal_method", im.info.get("disposal", 2)) or 0)
            if disp == 3:
                prev_canvas = canvas.copy()
            comp = Image.alpha_composite(canvas, im.convert("RGBA"))
            rgb_img = comp if comp.size == (SIZE, SIZE) else comp.resize((SIZE, SIZE), Image.Resampling.NEAREST)
            bg = Image.new("RGBA", (SIZE, SIZE), (10, 4, 18, 255))
            rgb_bytes = Image.alpha_composite(bg, rgb_img).convert("RGB").tobytes()
            frames.append((rgb_bytes, dur))
            ext = getattr(im, "dispose_extent", None) or (0, 0, w, h)
            if disp == 2:
                canvas = comp.copy()
                canvas.paste((0, 0, 0, 0), ext)
            elif disp == 3 and prev_canvas is not None:
                canvas = prev_canvas.copy()
            else:
                canvas = comp
    with _CACHE_LOCK:
        _GIF_CACHE[name] = frames
    return frames


def _loader(name: str, delay_ms: int) -> Callable[[], list[tuple[bytes, int]]]:
    return lambda: load_glam_gif(name, delay_ms)


GLAM_THEMES: dict[str, tuple[str, str, str, Callable[[], list[tuple[bytes, int]]]]] = {
    "sailor_usagi": ("Сейлор Мун", "🌙", "glam", _loader("sailor_usagi", 140)),
    "sailor_luna": ("Сейлор Венера", "⭐", "glam", _loader("sailor_luna", 130)),
    "sailor_brooch": ("Магия сердец", "💖", "glam", _loader("sailor_brooch", 110)),
    "sailor_wand": ("Звезда магии", "🌟", "glam", _loader("sailor_wand", 115)),
    "bratz_lips": ("Bratz Губки", "💋", "glam", _loader("bratz_lips", 120)),
    "bratz_doll": ("Диско Y2K", "🪩", "glam", _loader("bratz_doll", 110)),
    "bratz_crown": ("Корона Y2K", "👑", "glam", _loader("bratz_crown", 115)),
    "bratz_bag": ("Бриллиант Y2K", "💍", "glam", _loader("bratz_bag", 115)),
}
