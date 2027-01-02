"""Offline mocked regression tests for media_import, themes_github, and discover_providers."""
from __future__ import annotations

import io
import json
import sys
import threading
from pathlib import Path

import pytest
from PIL import Image

STUDIO_DIR = Path(__file__).resolve().parent.parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import discover_providers as dp  # noqa: E402
import media_import  # noqa: E402
import themes_github  # noqa: E402


def _save_bytes(img: Image.Image, fmt: str, **kwargs) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


def test_mnt01_strict_pixel_cap_and_gif_downscale(monkeypatch: pytest.MonkeyPatch):
    big_png = _save_bytes(Image.new("1", (5000, 5000), 0), "PNG")
    with pytest.raises(ValueError, match="разрешения"):
        media_import.convert_upload_to_frames(big_png, "big.png")

    g = [Image.new("RGB", (512, 512), (i * 50, 20, 200)) for i in range(4)]
    gif = _save_bytes(g[0], "GIF", save_all=True, append_images=g[1:], duration=80, loop=0)
    seen_sizes: list[tuple[int, int]] = []
    orig_union = media_import._union_alpha_bbox

    def _spy_union(images: list[Image.Image]):
        seen_sizes.extend(im.size for im in images)
        return orig_union(images)

    monkeypatch.setattr(media_import, "_union_alpha_bbox", _spy_union)
    frames = media_import.convert_upload_to_frames(gif, "large.gif")
    assert len(frames) == 4 and all(len(rgb) == 768 for rgb, _ in frames)
    assert seen_sizes and all(max(sz) <= media_import.MAX_SAMPLE_DIM for sz in seen_sizes)


@pytest.mark.parametrize("filename", ["noext", "fake.gif"])
def test_mnt02_tiff_rejected_regardless_of_extension(filename: str):
    tiff = _save_bytes(Image.new("RGB", (16, 16), (10, 20, 30)), "TIFF")
    with pytest.raises(ValueError):
        media_import.convert_upload_to_frames(tiff, filename)


def test_mnt03_get_preview_blocks_traversal(tmp_path: Path):
    secret = tmp_path / "secret.preview.json"
    secret.write_text(json.dumps([["#ff0000"] * 256]), encoding="utf-8")
    lib = media_import.MediaLibrary(tmp_path / "data")
    assert lib.get_preview("../../secret") is None


def test_mnt04_concurrent_add_replace_false_dedupes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    png = _save_bytes(Image.new("RGB", (16, 16), (255, 100, 180)), "PNG")
    lib = media_import.MediaLibrary(tmp_path)
    barrier = threading.Barrier(2, timeout=5)
    orig_convert = media_import.convert_upload_to_frames

    def _sync_convert(*args, **kwargs):
        barrier.wait()
        return orig_convert(*args, **kwargs)

    monkeypatch.setattr(media_import, "convert_upload_to_frames", _sync_convert)
    results: list[dict] = []
    errors: list[Exception] = []

    def _worker(idx: int) -> None:
        try:
            results.append(lib.add(png, f"a{idx}.png", source_key="dup:key", replace=False))
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=_worker, args=(1,))
    t2 = threading.Thread(target=_worker, args=(2,))
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    assert not errors
    assert len(results) == 2 and results[0]["id"] == results[1]["id"]
    assert len(lib.list()) == 1


def test_mnt05_hd_sprite_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sprite = tmp_path / "rain.png"
    sprite.write_bytes(_save_bytes(Image.new("RGBA", (32, 16), (10, 80, 255, 255)), "PNG"))
    monkeypatch.setattr(themes_github, "ASSETS_DIR", tmp_path)
    with themes_github._HD_CACHE_LOCK:
        themes_github._HD_SPRITE_CACHE.clear()
    opens = 0
    orig_open = themes_github.Image.open

    def _spy_open(*args, **kwargs):
        nonlocal opens
        opens += 1
        return orig_open(*args, **kwargs)

    monkeypatch.setattr(themes_github.Image, "open", _spy_open)
    first = themes_github._load_hd_sprite("rain", 110)
    second = themes_github._load_hd_sprite("rain", 110)
    assert opens == 1 and first == second and len(first) == 2


@pytest.mark.parametrize("regex", [dp.DIVOOM_ID_RE, dp.LAMETRIC_ID_RE])
def test_mnt07_id_regex_ascii_and_fullmatch(regex):
    assert regex.fullmatch("123")
    assert not regex.fullmatch("１２３")
    assert not regex.fullmatch("123\n")
