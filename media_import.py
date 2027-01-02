"""Safe image/GIF importer converting uploads into 16x16 Divoom animations."""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps, ImageSequence

import net_guard
import protocol

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_FRAMES = 20
MAX_SOURCE_FRAMES = 600
MAX_BLE_ANIM_BYTES = 14_000
MAX_TOTAL_PIXELS = 4096 * 4096
ALLOWED_EXTS = {".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}
ALLOWED_FORMATS = ("GIF", "PNG", "JPEG", "WEBP", "BMP")
MAX_SAMPLE_DIM = 128
Image.MAX_IMAGE_PIXELS = MAX_TOTAL_PIXELS


def _safe_name(name: str) -> str:
    clean = Path(name or "art").stem
    clean = re.sub(r"[^\w\s\-а-яА-ЯёЁ]", "", clean).strip()
    return (clean or "art")[:40]


def rgb_to_hex_list(rgb_bytes: bytes) -> list[str]:
    return [f"#{rgb_bytes[i]:02x}{rgb_bytes[i+1]:02x}{rgb_bytes[i+2]:02x}" for i in range(0, len(rgb_bytes), 3)]


def _even_sample_indices(total: int, target: int) -> list[int]:
    """Return evenly spaced unique indices across [0, total-1] preserving order."""
    if total <= 0 or target <= 0:
        return []
    if total <= target:
        return list(range(total))
    if target == 1:
        return [0]
    raw = [round(i * (total - 1) / (target - 1)) for i in range(target)]
    out: list[int] = []
    seen: set[int] = set()
    for idx in raw:
        idx = max(0, min(total - 1, idx))
        if idx not in seen:
            seen.add(idx)
            out.append(idx)
    return out


def parse_bg_color(bg: str | tuple[int, int, int] = "black") -> tuple[int, int, int]:
    """Parse background color ('black', 'white', '#RRGGBB', or 3-int tuple) clamped to 0..255."""
    if isinstance(bg, str):
        s = bg.strip().lower()
        if s == "black":
            return (0, 0, 0)
        if s == "white":
            return (255, 255, 255)
        if re.fullmatch(r"#[0-9a-f]{6}", s):
            return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
        return (0, 0, 0)
    if isinstance(bg, tuple) and len(bg) == 3:
        if all(isinstance(c, int) and not isinstance(c, bool) for c in bg):
            return (max(0, min(255, bg[0])), max(0, min(255, bg[1])), max(0, min(255, bg[2])))
    return (0, 0, 0)


def _bg_label(rgb: tuple[int, int, int]) -> str:
    if rgb == (0, 0, 0):
        return "black"
    if rgb == (255, 255, 255):
        return "white"
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _parse_speed(speed: float) -> float:
    try:
        val = float(speed)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(val):
        return 1.0
    return max(0.5, min(2.0, val))


def _parse_fit(fit: str) -> str:
    if isinstance(fit, str) and fit.strip().lower() == "cover":
        return "cover"
    return "contain"


def _scale_duration_ms(dur: int, speed: float) -> int:
    return max(40, min(5000, round(dur / speed)))


def _crop_bbox_to_16x16_rgb(
    rgba: Image.Image,
    bbox: tuple[int, int, int, int] | None,
    bg: str | tuple[int, int, int] = (0, 0, 0),
    fit: str = "contain",
    dither: bool = False,
) -> bytes:
    """Crop RGBA frame to bbox, fit ('contain' or 'cover') to square, resize to 16x16 RGB onto bg."""
    bg_rgb = parse_bg_color(bg)
    eff_fit = _parse_fit(fit)
    w, h = rgba.size
    if bbox is None:
        x0, y0, x1, y1 = 0, 0, w, h
    else:
        x0 = max(0, min(w, bbox[0]))
        y0 = max(0, min(h, bbox[1]))
        x1 = max(x0, min(w, bbox[2]))
        y1 = max(y0, min(h, bbox[3]))
        if x1 <= x0 or y1 <= y0:
            x0, y0, x1, y1 = 0, 0, w, h
    bw, bh = x1 - x0, y1 - y0
    if eff_fit == "cover":
        side = min(bw, bh)
        sx0 = x0 + (bw - side) // 2
        sy0 = y0 + (bh - side) // 2
        sq = rgba.crop((sx0, sy0, sx0 + side, sy0 + side))
    else:
        side = max(bw, bh)
        cropped = rgba.crop((x0, y0, x1, y1))
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        sq.paste(cropped, ((side - bw) // 2, (side - bh) // 2))
    # Preserve crisp 1:1/near-native pixel art, area-average 21..128px (e.g. 64->16) so thin details survive, LANCZOS for hi-res
    if side <= 20:
        resample = Image.Resampling.NEAREST
    elif side <= 128:
        resample = Image.Resampling.BOX
    else:
        resample = Image.Resampling.LANCZOS
    resized = sq.resize((16, 16), resample)
    base = Image.new("RGBA", (16, 16), (*bg_rgb, 255))
    composited = Image.alpha_composite(base, resized).convert("RGB")
    if dither:
        composited = ImageEnhance.Contrast(composited).enhance(1.15)
        composited = ImageEnhance.Color(composited).enhance(1.2)
        composited = composited.convert(
            "P",
            palette=Image.Palette.ADAPTIVE,
            colors=32,
            dither=Image.Dither.FLOYDSTEINBERG,
        ).convert("RGB")
    return composited.tobytes()


def image_to_16x16_rgb(
    img: Image.Image,
    bg: str | tuple[int, int, int] = "black",
    fit: str = "contain",
    dither: bool = False,
) -> bytes:
    """Fit ('contain' or 'cover') image to square, composite alpha onto bg, resize to 16x16 RGB."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    return _crop_bbox_to_16x16_rgb(rgba, (0, 0, w, h), bg=bg, fit=fit, dither=dither)


def _union_alpha_bbox(images: list[Image.Image]) -> tuple[int, int, int, int] | None:
    """Compute union non-transparent bounding box across RGBA images, ignoring fully empty frames."""
    ux0 = uy0 = ux1 = uy1 = None
    for rgba in images:
        alpha = rgba.getchannel("A")
        bbox = alpha.getbbox()
        if bbox is None:
            continue
        if ux0 is None:
            ux0, uy0, ux1, uy1 = bbox
        else:
            ux0 = min(ux0, bbox[0])
            uy0 = min(uy0, bbox[1])
            ux1 = max(ux1, bbox[2])
            uy1 = max(uy1, bbox[3])
    if ux0 is None:
        return None
    return (ux0, uy0, ux1, uy1)


def _shrink_for_sampling(rgba: Image.Image, max_dim: int = MAX_SAMPLE_DIM) -> Image.Image:
    if rgba.width > max_dim or rgba.height > max_dim:
        rgba.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    return rgba


def _accumulate_sampled_frames(items: list[tuple], target_n: int) -> list[tuple]:
    """Evenly sample items to target_n while summing skipped frame durations into kept frames."""
    total = len(items)
    if total == 0 or target_n <= 0:
        return []
    if total <= target_n:
        return [(payload, max(40, min(5000, int(dur)))) for payload, dur in items]
    idxs = _even_sample_indices(total, target_n)
    out: list[tuple] = []
    for pos, start in enumerate(idxs):
        end = idxs[pos + 1] if pos + 1 < len(idxs) else total
        accum = sum(int(items[j][1]) for j in range(start, end))
        out.append((items[start][0], max(40, min(5000, accum))))
    return out


def convert_upload_to_frames(
    raw: bytes,
    filename: str = "upload.gif",
    speed: float = 1.0,
    bg: str | tuple[int, int, int] = "black",
    fit: str = "contain",
    dither: bool = False,
) -> list[tuple[bytes, int]]:
    if not raw:
        raise ValueError("Пустой файл")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Файл слишком большой (макс. {MAX_UPLOAD_BYTES // (1024 * 1024)} МБ)")
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_EXTS:
        raise ValueError(f"Неподдерживаемый формат: {ext}")

    eff_speed = _parse_speed(speed)
    bg_rgb = parse_bg_color(bg)
    eff_fit = _parse_fit(fit)
    use_dither = bool(dither)

    try:
        with Image.open(BytesIO(raw), formats=ALLOWED_FORMATS) as probe:
            if probe.width * probe.height > MAX_TOTAL_PIXELS:
                raise ValueError("Изображение слишком большого разрешения")
            probe.verify()
        with Image.open(BytesIO(raw), formats=ALLOWED_FORMATS) as img:
            if img.width * img.height > MAX_TOTAL_PIXELS:
                raise ValueError("Изображение слишком большого разрешения")
            frames: list[tuple[bytes, int]] = []
            if getattr(img, "is_animated", False):
                n_total = int(getattr(img, "n_frames", 0) or 0)
                if n_total > MAX_SOURCE_FRAMES:
                    raise ValueError(f"Слишком много кадров в анимации (макс. {MAX_SOURCE_FRAMES})")
                if n_total > 0:
                    target_set = set(_even_sample_indices(n_total, MAX_FRAMES))
                    sampled: list[tuple[Image.Image, int]] = []
                    # Convert every frame sequentially so Pillow applies GIF disposal/compositing in order.
                    # Accumulate durations of skipped frames into the preceding kept frame to preserve timing.
                    for idx, fr in enumerate(ImageSequence.Iterator(img)):
                        if idx >= MAX_SOURCE_FRAMES:
                            break
                        rgba = fr.convert("RGBA")
                        raw_dur = max(10, min(5000, int(fr.info.get("duration", 120) or 120)))
                        if idx in target_set:
                            sampled.append((_shrink_for_sampling(rgba), raw_dur))
                        elif sampled:
                            prev_rgba, prev_dur = sampled[-1]
                            sampled[-1] = (prev_rgba, prev_dur + raw_dur)
                    sampled = [
                        (rgba, _scale_duration_ms(max(40, min(5000, dur)), eff_speed))
                        for rgba, dur in sampled
                    ]
                else:
                    all_rgba: list[tuple[Image.Image, int]] = []
                    for idx, fr in enumerate(ImageSequence.Iterator(img)):
                        if idx >= MAX_SOURCE_FRAMES:
                            break
                        rgba = fr.convert("RGBA")
                        raw_dur = max(10, min(5000, int(fr.info.get("duration", 120) or 120)))
                        all_rgba.append((_shrink_for_sampling(rgba), raw_dur))
                    sampled = [
                        (rgba, _scale_duration_ms(dur, eff_speed))
                        for rgba, dur in _accumulate_sampled_frames(all_rgba, MAX_FRAMES)
                    ]
                union_box = _union_alpha_bbox([rgba for rgba, _ in sampled])
                for rgba, dur in sampled:
                    frames.append((_crop_bbox_to_16x16_rgb(rgba, union_box, bg=bg_rgb, fit=eff_fit, dither=use_dither), dur))
            else:
                img_t = ImageOps.exif_transpose(img)
                rgba = img_t.convert("RGBA")
                union_box = _union_alpha_bbox([rgba])
                frames.append((_crop_bbox_to_16x16_rgb(rgba, union_box, bg=bg_rgb, fit=eff_fit, dither=use_dither), 1000))
    except Image.DecompressionBombError as exc:
        raise ValueError("Изображение слишком большого разрешения") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Не удалось прочитать изображение") from exc
    return frames


def _encode_within_ble_budget(frames: list[tuple[bytes, int]]) -> tuple[bytes, list[tuple[bytes, int]]]:
    """Encode frames fitting within MAX_BLE_ANIM_BYTES via progressive palette/frame reduction."""
    attempts: list[tuple[int, int]] = [
        (len(frames), 48),
        (len(frames), 32),
        (len(frames), 24),
        (12, 32),
        (10, 24),
    ]
    seen_attempts: set[tuple[int, int]] = set()
    for target_n, max_colors in attempts:
        eff_n = min(len(frames), target_n)
        key = (eff_n, max_colors)
        if key in seen_attempts:
            continue
        seen_attempts.add(key)
        if eff_n < len(frames):
            cand_frames = _accumulate_sampled_frames(frames, eff_n)
        else:
            cand_frames = frames
        anim_bytes = protocol.encode_animation_frames(cand_frames, max_colors=max_colors)
        if len(anim_bytes) <= MAX_BLE_ANIM_BYTES:
            return anim_bytes, cand_frames
    raise ValueError("Слишком большая анимация для экрана колонки")


def preview_upload_to_16x16(
    raw: bytes,
    filename: str = "upload.gif",
    speed: float = 1.0,
    bg: str | tuple[int, int, int] = "black",
    fit: str = "contain",
    dither: bool = False,
) -> dict:
    """Convert and budget-encode an upload into a 16x16 preview payload without writing to disk."""
    eff_speed = _parse_speed(speed)
    bg_rgb = parse_bg_color(bg)
    eff_bg_label = _bg_label(bg_rgb)
    eff_fit = _parse_fit(fit)
    use_dither = bool(dither)
    frames = convert_upload_to_frames(
        raw,
        filename,
        speed=eff_speed,
        bg=bg_rgb,
        fit=eff_fit,
        dither=use_dither,
    )
    anim_bytes, used_frames = _encode_within_ble_budget(frames)
    delays = [d for _, d in used_frames]
    return {
        "ok": True,
        "name": _safe_name(filename),
        "frames": [rgb_to_hex_list(rgb) for rgb, _ in used_frames],
        "delays_ms": delays,
        "frame_count": len(used_frames),
        "original_frame_count": len(frames),
        "byte_size": len(anim_bytes),
        "max_bytes": MAX_BLE_ANIM_BYTES,
        "avg_ms": int(sum(delays) / len(delays)),
        "speed": eff_speed,
        "bg": eff_bg_label,
        "fit": eff_fit,
        "dither": use_dither,
    }


class MediaLibrary:
    """Persists imported 16x16 animations and playlist flags in data_dir."""

    def __init__(self, data_dir: Path, seed_dir: Path | None = None) -> None:
        self.data_dir = data_dir
        self.items_dir = data_dir / "media"
        self.index_path = data_dir / "library.json"
        self.seed_state_path = data_dir / ".seeded_gifs.json"
        self.items_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._items: dict[str, dict] = {}
        self._load()
        if seed_dir is not None and seed_dir.exists():
            self._seed_from_dir(seed_dir)

    def _tmp_path(self, path: Path) -> Path:
        return path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")

    def _seed_from_dir(self, seed_dir: Path) -> None:
        with self._lock:
            seeded: list[str] = []
            if self.seed_state_path.exists():
                try:
                    raw = json.loads(self.seed_state_path.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        seeded = [str(x) for x in raw]
                except Exception:
                    seeded = []
            seeded_set = set(seeded)
            changed = False
            for path in sorted(seed_dir.glob("*.gif")):
                if path.name in seeded_set:
                    continue
                try:
                    self.add(path.read_bytes(), path.name)
                    seeded.append(path.name)
                    seeded_set.add(path.name)
                    changed = True
                except Exception:
                    continue
            if changed:
                tmp = self._tmp_path(self.seed_state_path)
                tmp.write_text(json.dumps(seeded, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, self.seed_state_path)

    def _load(self) -> None:
        with self._lock:
            if not self.index_path.exists():
                return
            try:
                raw = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._items = raw
            except Exception:
                self._items = {}

    def _save(self) -> None:
        with self._lock:
            tmp = self._tmp_path(self.index_path)
            tmp.write_text(json.dumps(self._items, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.index_path)

    def add(
        self,
        raw: bytes,
        filename: str,
        source_key: str = "",
        speed: float = 1.0,
        bg: str | tuple[int, int, int] = "black",
        fit: str = "contain",
        dither: bool = False,
        replace: bool = False,
    ) -> dict:
        key = (source_key or "").strip()
        with self._lock:
            if key and not replace:
                for item in self._items.values():
                    if item.get("source_key") == key and (self.items_dir / f"{item['id']}.d16").exists():
                        return dict(item)
        frames = convert_upload_to_frames(
            raw,
            filename,
            speed=speed,
            bg=bg,
            fit=fit,
            dither=dither,
        )
        anim_bytes, used_frames = _encode_within_ble_budget(frames)
        delays = [d for _, d in used_frames]
        preview = [rgb_to_hex_list(rgb) for rgb, _ in used_frames]
        preview_json = json.dumps(preview, separators=(",", ":"))
        with self._lock:
            existing: dict | None = None
            if key:
                if replace:
                    existing = next((it for it in self._items.values() if it.get("source_key") == key), None)
                else:
                    for it in self._items.values():
                        if it.get("source_key") == key and (self.items_dir / f"{it['id']}.d16").exists():
                            return dict(it)
            if replace and existing is not None:
                eid = str(existing["id"])
                anim_path = self.items_dir / f"{eid}.d16"
                preview_path = self.items_dir / f"{eid}.preview.json"
                anim_tmp = self._tmp_path(anim_path)
                preview_tmp = self._tmp_path(preview_path)
                old_meta = dict(existing)
                old_anim = anim_path.read_bytes() if anim_path.exists() else None
                old_preview = preview_path.read_bytes() if preview_path.exists() else None
                replaced_preview = False
                replaced_anim = False
                try:
                    anim_tmp.write_bytes(anim_bytes)
                    preview_tmp.write_text(preview_json, encoding="utf-8")
                    os.replace(preview_tmp, preview_path)
                    replaced_preview = True
                    os.replace(anim_tmp, anim_path)
                    replaced_anim = True
                    if (filename or "").strip():
                        existing["name"] = _safe_name(filename)
                    existing["frame_count"] = len(used_frames)
                    existing["avg_ms"] = int(sum(delays) / len(delays))
                    existing["delays_ms"] = delays
                    existing["thumb"] = preview[0]
                    existing["created_at"] = time.time()
                    self._save()
                    return dict(existing)
                except Exception:
                    existing.clear()
                    existing.update(old_meta)
                    if replaced_preview:
                        try:
                            if old_preview is not None:
                                preview_tmp.write_bytes(old_preview)
                                os.replace(preview_tmp, preview_path)
                            else:
                                preview_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    if replaced_anim:
                        try:
                            if old_anim is not None:
                                anim_tmp.write_bytes(old_anim)
                                os.replace(anim_tmp, anim_path)
                            else:
                                anim_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    raise
                finally:
                    for tmp in (anim_tmp, preview_tmp):
                        try:
                            tmp.unlink(missing_ok=True)
                        except OSError:
                            pass
            item_id = uuid.uuid4().hex[:10]
            anim_path = self.items_dir / f"{item_id}.d16"
            preview_path = self.items_dir / f"{item_id}.preview.json"
            entry = {
                "id": item_id,
                "name": _safe_name(filename),
                "frame_count": len(used_frames),
                "avg_ms": int(sum(delays) / len(delays)),
                "in_playlist": True,
                "created_at": time.time(),
                "delays_ms": delays,
                "thumb": preview[0],
                "source_key": key,
            }
            try:
                net_guard.atomic_write_bytes(anim_path, anim_bytes)
                net_guard.atomic_write_text(preview_path, preview_json)
                self._items[item_id] = entry
                self._save()
            except Exception:
                self._items.pop(item_id, None)
                anim_path.unlink(missing_ok=True)
                preview_path.unlink(missing_ok=True)
                raise
            return dict(entry)

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(x) for x in sorted(self._items.values(), key=lambda x: x.get("created_at", 0), reverse=True)]

    def get_item_meta(self, item_id: str) -> dict | None:
        with self._lock:
            item = self._items.get(item_id)
            return dict(item) if item is not None else None

    def get_anim_bytes(self, item_id: str) -> bytes | None:
        with self._lock:
            if item_id not in self._items:
                return None
            path = self.items_dir / f"{item_id}.d16"
            return path.read_bytes() if path.exists() else None

    def get_preview(self, item_id: str) -> list[list[str]] | None:
        with self._lock:
            if item_id not in self._items:
                return None
            path = self.items_dir / f"{item_id}.preview.json"
            if not path.exists():
                return []
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return []

    def set_playlist(self, item_id: str, enabled: bool) -> bool:
        with self._lock:
            if item_id not in self._items:
                return False
            self._items[item_id]["in_playlist"] = bool(enabled)
            self._save()
            return True

    def delete(self, item_id: str) -> bool:
        with self._lock:
            if item_id not in self._items:
                return False
            self._items.pop(item_id, None)
            for suffix in (".d16", ".preview.json"):
                p = self.items_dir / f"{item_id}{suffix}"
                if p.exists():
                    p.unlink(missing_ok=True)
            self._save()
            return True

    def playlist_ids(self) -> list[str]:
        with self._lock:
            return [it["id"] for it in sorted(self._items.values(), key=lambda x: x.get("created_at", 0), reverse=True) if it.get("in_playlist")]
