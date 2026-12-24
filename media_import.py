"""Safe image/GIF importer converting uploads into 16x16 Divoom animations."""
from __future__ import annotations

import json
import re
import time
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

import protocol

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_FRAMES = 20
MAX_BLE_ANIM_BYTES = 14_000
MAX_TOTAL_PIXELS = 4096 * 4096
ALLOWED_EXTS = {".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}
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


def _crop_bbox_to_16x16_rgb(
    rgba: Image.Image,
    bbox: tuple[int, int, int, int] | None,
    bg: tuple[int, int, int] = (0, 0, 0),
) -> bytes:
    """Crop RGBA frame to bbox, pad symmetrically to square, resize to 16x16 RGB onto bg."""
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
    side = max(bw, bh)
    cropped = rgba.crop((x0, y0, x1, y1))
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(cropped, ((side - bw) // 2, (side - bh) // 2))
    # Use nearest-neighbor for small pixel art, LANCZOS for photos/hi-res
    resample = Image.Resampling.NEAREST if side <= 64 else Image.Resampling.LANCZOS
    resized = sq.resize((16, 16), resample)
    base = Image.new("RGBA", (16, 16), (*bg, 255))
    composited = Image.alpha_composite(base, resized).convert("RGB")
    return composited.tobytes()


def image_to_16x16_rgb(img: Image.Image, bg: tuple[int, int, int] = (0, 0, 0)) -> bytes:
    """Center-crop to square, composite alpha onto dark bg, resize to 16x16 RGB."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return _crop_bbox_to_16x16_rgb(rgba, (left, top, left + side, top + side), bg=bg)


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


def convert_upload_to_frames(raw: bytes, filename: str = "upload.gif") -> list[tuple[bytes, int]]:
    if not raw:
        raise ValueError("Пустой файл")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Файл слишком большой (макс. {MAX_UPLOAD_BYTES // (1024 * 1024)} МБ)")
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_EXTS:
        raise ValueError(f"Неподдерживаемый формат: {ext}")

    try:
        img = Image.open(BytesIO(raw))
        img.verify()
        img = Image.open(BytesIO(raw))
    except Image.DecompressionBombError as exc:
        raise ValueError("Изображение слишком большого разрешения") from exc
    except Exception as exc:
        raise ValueError("Не удалось прочитать изображение") from exc

    frames: list[tuple[bytes, int]] = []
    if getattr(img, "is_animated", False):
        n_total = int(getattr(img, "n_frames", 0) or 0)
        if n_total > 0:
            target_set = set(_even_sample_indices(n_total, MAX_FRAMES))
            sampled: list[tuple[Image.Image, int]] = []
            for idx, fr in enumerate(ImageSequence.Iterator(img)):
                rgba = fr.convert("RGBA")
                if idx in target_set:
                    dur = max(40, min(5000, int(fr.info.get("duration", 120) or 120)))
                    sampled.append((rgba, dur))
        else:
            all_rgba: list[tuple[Image.Image, int]] = []
            for fr in ImageSequence.Iterator(img):
                rgba = fr.convert("RGBA")
                dur = max(40, min(5000, int(fr.info.get("duration", 120) or 120)))
                all_rgba.append((rgba, dur))
            indices = _even_sample_indices(len(all_rgba), MAX_FRAMES)
            sampled = [all_rgba[i] for i in indices]
        union_box = _union_alpha_bbox([rgba for rgba, _ in sampled])
        for rgba, dur in sampled:
            frames.append((_crop_bbox_to_16x16_rgb(rgba, union_box), dur))
    else:
        img = ImageOps.exif_transpose(img)
        rgba = img.convert("RGBA")
        union_box = _union_alpha_bbox([rgba])
        frames.append((_crop_bbox_to_16x16_rgb(rgba, union_box), 1000))
    return frames


def _encode_within_ble_budget(frames: list[tuple[bytes, int]]) -> tuple[bytes, list[tuple[bytes, int]]]:
    """Encode frames fitting within MAX_BLE_ANIM_BYTES via progressive palette/frame reduction."""
    attempts: list[tuple[int, int]] = [
        (len(frames), 48),
        (len(frames), 32),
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
            idxs = _even_sample_indices(len(frames), eff_n)
            scale = len(frames) / max(1, len(idxs))
            cand_frames = [(frames[i][0], max(40, min(5000, round(frames[i][1] * scale)))) for i in idxs]
        else:
            cand_frames = frames
        anim_bytes = protocol.encode_animation_frames(cand_frames, max_colors=max_colors)
        if len(anim_bytes) <= MAX_BLE_ANIM_BYTES:
            return anim_bytes, cand_frames
    raise ValueError("Слишком большая анимация для экрана колонки")


class MediaLibrary:
    """Persists imported 16x16 animations and playlist flags in data_dir."""

    def __init__(self, data_dir: Path, seed_dir: Path | None = None) -> None:
        self.data_dir = data_dir
        self.items_dir = data_dir / "media"
        self.index_path = data_dir / "library.json"
        self.seed_state_path = data_dir / ".seeded_gifs.json"
        self.items_dir.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, dict] = {}
        self._load()
        if seed_dir is not None and seed_dir.exists():
            self._seed_from_dir(seed_dir)

    def _seed_from_dir(self, seed_dir: Path) -> None:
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
            tmp = self.seed_state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(seeded, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.seed_state_path)

    def _load(self) -> None:
        if not self.index_path.exists():
            return
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._items = raw
        except Exception:
            self._items = {}

    def _save(self) -> None:
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.index_path)

    def add(self, raw: bytes, filename: str, source_key: str = "") -> dict:
        key = (source_key or "").strip()
        if key:
            for existing in self._items.values():
                if existing.get("source_key") == key:
                    if (self.items_dir / f"{existing['id']}.d16").exists():
                        return existing
        frames = convert_upload_to_frames(raw, filename)
        anim_bytes, used_frames = _encode_within_ble_budget(frames)
        item_id = uuid.uuid4().hex[:10]
        anim_path = self.items_dir / f"{item_id}.d16"
        anim_path.write_bytes(anim_bytes)
        delays = [d for _, d in used_frames]
        preview = [rgb_to_hex_list(rgb) for rgb, _ in used_frames]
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
        (self.items_dir / f"{item_id}.preview.json").write_text(
            json.dumps(preview, separators=(",", ":")), encoding="utf-8"
        )
        self._items[item_id] = entry
        self._save()
        return entry

    def list(self) -> list[dict]:
        return sorted(self._items.values(), key=lambda x: x.get("created_at", 0), reverse=True)

    def get_anim_bytes(self, item_id: str) -> bytes | None:
        if item_id not in self._items:
            return None
        path = self.items_dir / f"{item_id}.d16"
        return path.read_bytes() if path.exists() else None

    def get_preview(self, item_id: str) -> list[list[str]]:
        path = self.items_dir / f"{item_id}.preview.json"
        if not path.exists():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def set_playlist(self, item_id: str, enabled: bool) -> bool:
        if item_id not in self._items:
            return False
        self._items[item_id]["in_playlist"] = bool(enabled)
        self._save()
        return True

    def delete(self, item_id: str) -> bool:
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
        return [it["id"] for it in self.list() if it.get("in_playlist")]
