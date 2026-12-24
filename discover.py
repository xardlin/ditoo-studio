"""Online animated GIF catalog (Google Noto Emoji Animation + curated pixel art)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

NOTO_API_URL = "https://googlefonts.github.io/noto-emoji-animation/data/api.json"
NOTO_GIF_TMPL = "https://fonts.gstatic.com/s/e/notoemoji/latest/{codepoint}/512.gif"
GITHUB_GIF_BASE = "https://raw.githubusercontent.com/vams-skn/moon-prism-pixels/main/public/assets/gifs"
CACHE_TTL_SEC = 24 * 3600
CODEPOINT_RE = re.compile(r"^[0-9a-f_]+$")
_CACHE_LOCK = threading.Lock()

UI_CATEGORIES: list[dict[str, str]] = [
    {"id": "all", "label": "Все"},
    {"id": "glam", "label": "👑 Гламур"},
    {"id": "magic", "label": "✨ Магия"},
    {"id": "love", "label": "💖 Любовь"},
    {"id": "animals", "label": "🐱 Животные"},
    {"id": "food", "label": "🍓 Еда"},
    {"id": "nature", "label": "🌸 Природа"},
    {"id": "smileys", "label": "😊 Эмоции"},
    {"id": "symbols", "label": "🎵 Символы"},
]

CURATED_ITEMS: list[dict] = [
    {"id": "pixel:moon", "title": "Сейлор Мун", "url": f"{GITHUB_GIF_BASE}/moon.gif", "category": "glam", "source": "pixel", "tags": ["sailor", "moon", "usagi", "crescent", "сейлор", "луна", "glam"]},
    {"id": "pixel:venus", "title": "Сейлор Венера", "url": f"{GITHUB_GIF_BASE}/venus.gif", "category": "glam", "source": "pixel", "tags": ["sailor", "venus", "сейлор", "венера", "love", "glam"]},
    {"id": "pixel:mercury", "title": "Сейлор Меркурий", "url": f"{GITHUB_GIF_BASE}/mercury.gif", "category": "glam", "source": "pixel", "tags": ["sailor", "mercury", "сейлор", "меркурий", "water", "glam"]},
    {"id": "pixel:mars", "title": "Сейлор Марс", "url": f"{GITHUB_GIF_BASE}/mars.gif", "category": "glam", "source": "pixel", "tags": ["sailor", "mars", "сейлор", "марс", "fire", "glam"]},
    {"id": "pixel:jupiter", "title": "Сейлор Юпитер", "url": f"{GITHUB_GIF_BASE}/jupiter.gif", "category": "glam", "source": "pixel", "tags": ["sailor", "jupiter", "сейлор", "юпитер", "thunder", "glam"]},
    {"id": "pixel:guardiansailors", "title": "Сейлор Воины", "url": f"{GITHUB_GIF_BASE}/guardiansailors.gif", "category": "glam", "source": "pixel", "tags": ["sailor", "guardians", "moon", "сейлор", "воины", "team", "glam"]},
]

RU_STEMS: list[tuple[tuple[str, ...], str]] = [
    # Broad categories & themes
    (("еда", "еду", "еды", "еде", "едой", "вкус"), "coffee cake shortcake strawberry pizza donut doughnut ice cream boba peach cherry avocado tea teacup food"),
    (("животн", "звер"), "cat dog frog unicorn panda fox rabbit bunny penguin owl bee octopus dragon dinosaur butterfly bear"),
    (("эмоц",), "smile smiling laugh laughing cry crying ghost sunglasses cool"),
    (("братц", "гламур"), "crown gem diamond sparkle sparkles disco kiss lipstick ribbon bow"),
    (("сейлор",), "sailor moon"),
    (("лун",), "moon crescent"),
    (("серд", "люб"), "heart hearts love"),
    (("маг", "волш", "искр"), "magic wand crystal sparkle sparkles"),
    (("звезд",), "star stars"),
    (("корон",), "crown"),
    (("брил", "алмаз"), "gem diamond"),
    (("поцел", "губ"), "kiss lips"),
    # Style & missing RU queries
    (("помад",), "lipstick"),
    (("бант",), "ribbon bow"),
    (("кольц",), "ring"),
    (("аниме", "кавай", "мил"), "sparkle sparkles heart hearts cute blossom star stars cat"),
    (("хэллоу", "хеллоу", "китти"), "cat ribbon bow pink heart hearts"),
    (("ангел",), "angel halo"),
    (("черт", "демон"), "devil imp"),
    (("череп",), "skull"),
    (("подар",), "gift present"),
    (("праздн",), "party confetti"),
    (("игр", "гейм"), "game controller"),
    # Animals
    (("кот", "кош", "кис"), "cat"),
    (("соб", "щенок", "щенк", "пес"), "dog"),
    (("лягуш",), "frog"),
    (("единорог",), "unicorn"),
    (("панд",), "panda"),
    (("лис",), "fox"),
    (("зай", "крол"), "rabbit bunny"),
    (("пингв",), "penguin"),
    (("сов",), "owl"),
    (("пчел",), "bee"),
    (("осьм",), "octopus"),
    (("драк",), "dragon"),
    (("дино",), "dinosaur"),
    (("бабоч",), "butterfly"),
    (("миш", "медв"), "bear"),
    # Food & drink
    (("коф", "чашк"), "coffee cup"),
    (("торт",), "cake shortcake"),
    (("клубн",), "strawberry strawberries"),
    (("пицц",), "pizza"),
    (("понч",), "donut doughnut"),
    (("морож",), "ice cream"),
    (("боб",), "boba"),
    (("перс",), "peach"),
    (("вишн",), "cherry cherries"),
    (("авокад",), "avocado"),
    (("чай", "чая", "чаю", "чае"), "tea teacup"),
    # Nature & weather
    (("цвет", "сакур"), "flower flowers blossom"),
    (("роз",), "rose"),
    (("тюльп",), "tulip"),
    (("дожд",), "rain"),
    (("снег",), "snow snowflake snowman"),
    (("солнц",), "sun"),
    (("облак",), "cloud"),
    (("радуг",), "rainbow"),
    (("огон", "пожар"), "fire flame"),
    (("ноч", "сон"), "night sleep moon"),
    (("призрак",), "ghost"),
    # Smileys, objects & styles
    (("улыб", "смех", "смайл"), "smile smiling laugh laughing"),
    (("плач", "груст"), "cry crying sad"),
    (("крут", "очк"), "sunglasses cool"),
    (("музык", "нот"), "music note"),
    (("танц",), "dance dancing"),
    (("диск",), "disco"),
    (("науш",), "headphone headphones"),
    (("космос", "планет", "сатурн"), "space planet galaxy"),
    (("ракет",), "rocket"),
    (("нло",), "ufo"),
]

_GLAM_KW = ("crown", "gem", "diamond", "lipstick", "kiss", "ribbon", "bow", "purse", "disco", "ring", "tiara", "mirror", "nail", "heel")
_MAGIC_KW = ("magic", "wand", "crystal", "sparkle", "star", "comet", "crescent", "moon", "unicorn", "witch", "fairy", "rocket", "ufo", "planet", "galaxy")
_LOVE_KW = ("heart", "love", "cupid", "hug", "valentine", "romance", "affection")
_NATURE_KW = (
    "flower", "blossom", "rose", "tulip", "leaf", "leaves", "tree", "sun", "rain",
    "snow", "cloud", "rainbow", "mushroom", "cactus", "plant", "fire", "wave",
    "clover", "palm", "hibiscus", "sunflower", "maple", "seedling", "lotus",
    "hyacinth", "herb", "rock", "debris", "landslide", "volcano", "national park",
    "ocean", "wind", "cyclone", "tornado", "droplet", "globe", "milky way",
    "bubbles", "bouquet", "evergreen", "deciduous", "wheat", "grass", "bamboo",
    "coral", "moss", "mountain", "island", "lightning", "fog", "feather", "shell",
)


def _clean_tag(tag: str) -> str:
    return tag.strip().strip(":").replace("-", " ").replace("_", " ").strip().lower()


def _map_category(raw_cats: list[str], tags: list[str]) -> str:
    joined = " ".join(tags)
    if any(k in joined for k in _GLAM_KW):
        return "glam"
    if any(k in joined for k in _LOVE_KW):
        return "love"
    if any(k in joined for k in _MAGIC_KW):
        return "magic"
    cats_l = {c.lower() for c in raw_cats}
    if "food and drink" in cats_l:
        return "food"
    if "animals and nature" in cats_l:
        return "nature" if any(k in joined for k in _NATURE_KW) else "animals"
    if "smileys and emotions" in cats_l or "people" in cats_l:
        return "smileys"
    if "travel and places" in cats_l:
        return "nature"
    if "activities and events" in cats_l:
        return "glam" if any(k in joined for k in ("party", "confetti", "gift", "trophy")) else "symbols"
    return "symbols"


def _validate_noto_payload(data: object) -> list[dict] | None:
    if not isinstance(data, dict):
        return None
    icons = data.get("icons")
    if not isinstance(icons, list):
        return None
    out: list[dict] = []
    for raw in icons:
        if not isinstance(raw, dict):
            continue
        cp = raw.get("codepoint")
        tags = raw.get("tags")
        cats = raw.get("categories")
        if not isinstance(cp, str) or not isinstance(tags, list) or not isinstance(cats, list):
            continue
        cp_clean = cp.strip().lower()
        if not CODEPOINT_RE.match(cp_clean):
            continue
        clean_tags = [_clean_tag(t) for t in tags if isinstance(t, str) and _clean_tag(t)]
        clean_cats = [c for c in cats if isinstance(c, str)]
        title = (clean_tags[0] if clean_tags else cp_clean).title()
        out.append({
            "id": f"noto:{cp_clean}",
            "title": title,
            "url": NOTO_GIF_TMPL.format(codepoint=cp_clean),
            "category": _map_category(clean_cats, clean_tags),
            "source": "noto",
            "tags": clean_tags,
        })
    if icons and not out:
        return None
    return out

MAX_CATALOG_BYTES = 2 * 1024 * 1024


def _fetch_upstream_noto() -> dict:
    req = urllib.request.Request(NOTO_API_URL, headers={"User-Agent": "ditoo-studio/1.5"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read(MAX_CATALOG_BYTES + 1)
    if len(raw) > MAX_CATALOG_BYTES:
        raise ValueError("Catalog response exceeds size limit")
    return json.loads(raw.decode("utf-8"))


def _read_cache(cache_path: Path) -> tuple[list[dict] | None, float]:
    if not cache_path.exists():
        return None, 0.0
    try:
        mtime = cache_path.stat().st_mtime
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        validated = _validate_noto_payload(payload)
        return validated, mtime
    except Exception:
        return None, 0.0


def _write_cache(cache_path: Path, payload: dict) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cache_path)


def _load_noto_items(data_dir: Path, refresh: bool = False) -> tuple[list[dict], bool]:
    cache_path = data_dir / "noto_catalog.json"
    with _CACHE_LOCK:
        cached, mtime = _read_cache(cache_path)
        now = time.time()
        if not refresh and cached is not None and (now - mtime) < CACHE_TTL_SEC:
            return cached, False
        try:
            payload = _fetch_upstream_noto()
            validated = _validate_noto_payload(payload)
            if validated is not None:
                _write_cache(cache_path, payload)
                return validated, False
        except Exception:
            pass
        if cached is not None:
            return cached, True
        return [], True


def _expand_query_groups(q: str) -> list[list[str]]:
    norm = (q or "").lower().replace("ё", "е").strip()
    if not norm:
        return []
    tokens = [t for t in re.split(r"[\s,;]+", norm) if t]
    groups: list[list[str]] = []
    for tok in tokens:
        expanded: list[str] = [tok]
        for stems, en_words in RU_STEMS:
            if any(tok.startswith(s) for s in stems):
                expanded.extend(en_words.split())
        groups.append(expanded)
    return groups


def search_catalog(
    data_dir: Path,
    q: str = "",
    cat: str = "all",
    offset: int = 0,
    limit: int = 24,
    refresh: bool = False,
) -> dict:
    eff_limit = max(1, min(48, int(limit)))
    eff_offset = max(0, int(offset))
    cat_clean = (cat or "all").strip().lower()
    noto_items, offline = _load_noto_items(data_dir, refresh=refresh)
    all_items = CURATED_ITEMS + noto_items
    groups = _expand_query_groups(q)

    matched: list[dict] = []
    for item in all_items:
        if cat_clean and cat_clean != "all" and item["category"] != cat_clean:
            continue
        if groups:
            haystack = " ".join([
                item["id"],
                item["title"],
                item["category"],
                " ".join(item["tags"]),
            ]).lower().replace("ё", "е")
            words = set(re.findall(r"[a-zа-я0-9]+", haystack))
            # Raw query token (index 0) allows substring/prefix match; expanded EN keywords match whole words.
            if not all(
                any((kw in words) if i > 0 else (kw in haystack) for i, kw in enumerate(grp))
                for grp in groups
            ):
                continue
        matched.append(item)

    page = matched[eff_offset : eff_offset + eff_limit]
    return {
        "items": page,
        "total": len(matched),
        "offset": eff_offset,
        "limit": eff_limit,
        "offline": offline,
        "categories": UI_CATEGORIES,
    }
