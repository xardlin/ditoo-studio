"""Day/night auto-scenes, special dates calendar, and daily warm theme picker."""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime
from pathlib import Path

TIME_SLOTS = ("morning", "day", "evening", "night")
SCENE_MODES = ("clock", "weather", "theme", "favorites_mix", "theme_mix", "off")

_SLOT_DEFAULTS = {
    "morning": 7,
    "day": 10,
    "evening": 19,
    "night": 23,
}

_MMDD_RE = re.compile(r"^\d{2}-\d{2}$")

BUILTIN_DATES: list[dict] = [
    {
        "id": "builtin_01_01",
        "mmdd": "01-01",
        "title": "Новый год",
        "theme_id": "garland",
        "greeting": "С Новым годом!",
        "builtin": True,
    },
    {
        "id": "builtin_02_14",
        "mmdd": "02-14",
        "title": "День святого Валентина",
        "theme_id": "hearts",
        "greeting": "С Днём любви!",
        "builtin": True,
    },
    {
        "id": "builtin_03_08",
        "mmdd": "03-08",
        "title": "8 Марта",
        "theme_id": "tulip",
        "greeting": "С 8 Марта!",
        "builtin": True,
    },
    {
        "id": "builtin_05_01",
        "mmdd": "05-01",
        "title": "Праздник весны",
        "theme_id": "sakura",
        "greeting": "Тёплой весны!",
        "builtin": True,
    },
    {
        "id": "builtin_06_01",
        "mmdd": "06-01",
        "title": "Первый день лета",
        "theme_id": "butterfly",
        "greeting": "С первым днём лета!",
        "builtin": True,
    },
    {
        "id": "builtin_12_31",
        "mmdd": "12-31",
        "title": "Новогоднее чудо",
        "theme_id": "snow",
        "greeting": "С наступающим!",
        "builtin": True,
    },
]

_WARM_THEME_ORDER = (
    "sakura",
    "cat",
    "fireplace",
    "hearts",
    "coffee",
    "sunset",
    "fox",
    "bunny",
    "corgi",
    "butterfly",
    "candle",
    "boba",
    "garland",
    "lava",
    "starry",
    "tulip",
    "rose",
    "love_letter",
    "gift_box",
    "owl",
    "penguin",
    "pet_happy",
    "pet_sleep",
    "hd_raspberry",
    "cherry",
    "donut",
    "cookie",
    "ice_cream",
    "sparkles",
    "rainbow",
)


def _clamp_hour(val: object, fallback: int) -> int:
    try:
        return max(0, min(23, int(val)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback


def resolve_time_slot(settings, hour: int | None = None) -> str:
    """Resolve current time slot using wrap-safe modulo-24 circular intervals."""
    h = (datetime.now().hour if hour is None else int(hour)) % 24
    best_slot = "day"
    best_key: tuple[int, int] | None = None
    for idx, slot in enumerate(TIME_SLOTS):
        start = _clamp_hour(getattr(settings, f"{slot}_start", _SLOT_DEFAULTS[slot]), _SLOT_DEFAULTS[slot])
        dist = (h - start) % 24
        key = (dist, idx)
        if best_key is None or key < best_key:
            best_key = key
            best_slot = slot
    return best_slot


def _validate_mmdd(mmdd: str) -> str:
    s = (mmdd or "").strip()
    if not _MMDD_RE.match(s):
        raise ValueError("Дата должна быть в формате MM-DD")
    month = int(s[:2])
    day = int(s[3:])
    # Validate against a leap year so 02-29 is accepted while 02-30/02-31/13-01 fail
    try:
        date(2024, month, day)
    except ValueError as exc:
        raise ValueError(f"Некорректная дата: {s}") from exc
    return f"{month:02d}-{day:02d}"


def pick_warm_theme_of_day(theme_ids: list[str], today: date | None = None) -> str:
    """Deterministically pick a cozy/cute/warm theme for the given date."""
    if not theme_ids:
        return ""
    available = set(theme_ids)
    curated = [tid for tid in _WARM_THEME_ORDER if tid in available]
    pool = curated if curated else list(theme_ids)
    d = today or date.today()
    return pool[d.toordinal() % len(pool)]


class SpecialDatesStore:
    """Stores custom special dates in special_dates.json alongside built-in holidays."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "special_dates.json"
        self._items: list[dict] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._items = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                self._items = []
                return
            out: list[dict] = []
            for entry in raw:
                if not isinstance(entry, dict):
                    continue
                try:
                    mmdd = _validate_mmdd(str(entry.get("mmdd", "")))
                except ValueError:
                    continue
                title = str(entry.get("title", "")).strip()[:48]
                eid = str(entry.get("id", "")).strip()
                if not eid or not title:
                    continue
                out.append({
                    "id": eid,
                    "mmdd": mmdd,
                    "title": title,
                    "theme_id": str(entry.get("theme_id", "")).strip()[:64],
                    "greeting": str(entry.get("greeting", "")).strip()[:48],
                    "builtin": False,
                })
            self._items = out
        except Exception:
            self._items = []

    def _save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def list_all(self) -> list[dict]:
        combined = [dict(x) for x in BUILTIN_DATES] + [dict(x) for x in self._items]
        combined.sort(key=lambda item: (item["mmdd"], item["builtin"], item["title"]))
        return combined

    def add(self, mmdd: str, title: str, theme_id: str = "", greeting: str = "") -> dict:
        valid_mmdd = _validate_mmdd(mmdd)
        clean_title = (title or "").strip()[:48]
        if not clean_title:
            raise ValueError("Название даты не может быть пустым")
        entry = {
            "id": uuid.uuid4().hex[:10],
            "mmdd": valid_mmdd,
            "title": clean_title,
            "theme_id": (theme_id or "").strip()[:64],
            "greeting": (greeting or "").strip()[:48],
            "builtin": False,
        }
        self._items.append(entry)
        self._save()
        return dict(entry)

    def delete(self, date_id: str) -> bool:
        target = (date_id or "").strip()
        if not target or any(b["id"] == target for b in BUILTIN_DATES):
            return False
        before = len(self._items)
        self._items = [item for item in self._items if item["id"] != target]
        if len(self._items) == before:
            return False
        self._save()
        return True

    def get_for_today(self, today: date | None = None) -> dict | None:
        d = today or date.today()
        mmdd = f"{d.month:02d}-{d.day:02d}"
        for item in self._items:
            if item["mmdd"] == mmdd:
                return dict(item)
        for item in BUILTIN_DATES:
            if item["mmdd"] == mmdd:
                return dict(item)
        return None
