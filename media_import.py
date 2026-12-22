"""Safe image/GIF importer converting uploads into 16x16 Divoom animations."""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

import protocol

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_FRAMES = 60
MAX_TOTAL_PIXELS = 4096 * 4096
ALLOWED_EXTS = {".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}
Image.MAX_IMAGE_PIXELS = MAX_TOTAL_PIXELS


@dataclass
class MediaItem:
    id: str
    name: str
    frame_count: int
    avg_ms: int
    preview_frames: list[list[str]]  # list of 256 hex colors (#rrggbb)
    delays_ms: list[int]
    anim_path: Path
    in_playlist: bool = True
    created_at: float = 0.0

    def to_meta(self, include_frames: bool = False) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "frame_count": self.frame_count,
            "avg_ms": self.avg_ms,
            "in_playlist": self.in_playlist,
            "created_at": self.created_at,
            "thumb": self.preview_frames[0] if self.preview_frames else [],
        }
        if include_frames:
            data["preview_frames"] = self.preview_frames
            data["delays_ms"] = self.delays_ms
        return data


def _safe_name(name: str) -> str:
    clean = Path(name or "art").stem
    clean = re.sub(r"[^\w\s\-а-яА-ЯёЁ]", "", clean).strip()
    return (clean or "art")[:40]


def rgb_to_hex_list(rgb_bytes: bytes) -> list[str]:
    return [f"#{rgb_bytes[i]:02x}{rgb_bytes[i+1]:02x}{rgb_bytes[i+2]:02x}" for i in range(0, len(rgb_bytes), 3)]


def image_to_16x16_rgb(img: Image.Image, bg: tuple[int, int, int] = (0, 0, 0)) -> bytes:
    """Center-crop to square, composite alpha onto dark bg, resize to 16x16 RGB."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    sq = rgba.crop((left, top, left + side, top + side))
    # Use nearest-neighbor for small pixel art, LANCZOS for photos/hi-res
    resample = Image.Resampling.NEAREST if side <= 64 else Image.Resampling.LANCZOS
    resized = sq.resize((16, 16), resample)
    base = Image.new("RGBA", (16, 16), (*bg, 255))
    composited = Image.alpha_composite(base, resized).convert("RGB")
    return composited.tobytes()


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
        seq = list(ImageSequence.Iterator(img))
        if len(seq) > MAX_FRAMES:
            step = len(seq) / MAX_FRAMES
            picked = [seq[min(len(seq) - 1, int(i * step))] for i in range(MAX_FRAMES)]
        else:
            picked = seq
        for fr in picked:
            dur = int(fr.info.get("duration", 120) or 120)
            dur = max(40, min(5000, dur))
            frames.append((image_to_16x16_rgb(fr), dur))
    else:
        img = ImageOps.exif_transpose(img)
        frames.append((image_to_16x16_rgb(img), 1000))
    return frames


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

    def add(self, raw: bytes, filename: str) -> dict:
        frames = convert_upload_to_frames(raw, filename)
        anim_bytes = protocol.encode_animation_frames(frames)
        item_id = uuid.uuid4().hex[:10]
        anim_path = self.items_dir / f"{item_id}.d16"
        anim_path.write_bytes(anim_bytes)
        delays = [d for _, d in frames]
        preview = [rgb_to_hex_list(rgb) for rgb, _ in frames]
        entry = {
            "id": item_id,
            "name": _safe_name(filename),
            "frame_count": len(frames),
            "avg_ms": int(sum(delays) / len(delays)),
            "in_playlist": True,
            "created_at": time.time(),
            "delays_ms": delays,
            "thumb": preview[0],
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
