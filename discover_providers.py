"""Zero-auth live catalog providers: Divoom Cloud, Pixel Frames (GitHub), LaMetric."""
from __future__ import annotations

import http.client
import io
import ipaddress
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.parse
from pathlib import Path

from PIL import Image

MAX_JSON_BYTES = 2 * 1024 * 1024
CONNECT_TIMEOUT_SEC = 4.0
READ_TIMEOUT_SEC = 10.0

DIVOOM_TTL_SEC = 5 * 60
DIVOOM_NEG_TTL_SEC = 5 * 60
DIVOOM_MAX_CACHE_FILES = 400
DIVOOM_PRUNE_MIN_AGE_SEC = 60
DIVOOM_ID_RE = re.compile(r"^\d{1,10}$")

PF_CACHE_TTL_SEC = 24 * 3600
PF_IMAGE_BASE = "https://raw.githubusercontent.com/keschyfoo/pixel-frames/main/images"
PF_DATA_URLS = (
    "https://raw.githubusercontent.com/keschyfoo/pixel-frames/main/data/generated.json",
    "https://raw.githubusercontent.com/keschyfoo/pixel-frames/main/data/images.json",
)
PF_FILE_RE = re.compile(r"^[A-Za-z0-9._-]+\.(?:gif|png)$", re.IGNORECASE)
PF_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")

LAMETRIC_TTL_SEC = 10 * 60
LAMETRIC_ID_RE = re.compile(r"^\d{1,10}$")
LAMETRIC_THUMB_BASE = "https://developer.lametric.com/content/apps/icon_thumbs"

ALLOWED_PROVIDER_HOSTS = frozenset({
    "app.divoom-gz.com",
    "raw.githubusercontent.com",
    "developer.lametric.com",
})

DIVOOM_CATEGORIES: list[dict[str, str]] = [
    {"id": "all", "label": "🔥 Популярное"},
    {"id": "new", "label": "🆕 Новые"},
    {"id": "creative", "label": "🎨 Креатив"},
    {"id": "character", "label": "👾 Персонажи"},
    {"id": "animal", "label": "🐱 Животные"},
    {"id": "nature", "label": "🌸 Природа"},
    {"id": "pattern", "label": "🌀 Узоры"},
    {"id": "season", "label": "❄️ Сезоны"},
    {"id": "food", "label": "🍓 Еда"},
]

DIVOOM_CLASSIFY_MAP: dict[str, int] = {
    "all": 18,
    "recommend": 18,
    "new": 0,
    "creative": 9,
    "character": 3,
    "animal": 32,
    "nature": 6,
    "pattern": 8,
    "season": 17,
    "food": 35,
}

PIXEL_FRAMES_CATEGORIES: list[dict[str, str]] = [
    {"id": "all", "label": "Все"},
    {"id": "neon", "label": "🌀 Неон"},
    {"id": "space", "label": "🌌 Космос"},
    {"id": "cozy", "label": "🕯️ Уют"},
    {"id": "retro", "label": "👾 Игры"},
    {"id": "animals", "label": "🐱 Животные"},
    {"id": "nature", "label": "🌸 Природа"},
    {"id": "food", "label": "🍓 Еда"},
    {"id": "magic", "label": "✨ Магия"},
    {"id": "love", "label": "💖 Любовь"},
]

LAMETRIC_CATEGORIES: list[dict[str, str]] = [
    {"id": "Popular", "label": "🔥 Популярное"},
    {"id": "games", "label": "👾 Игры"},
    {"id": "animals", "label": "🐱 Животные"},
    {"id": "holidays", "label": "🎄 Праздники"},
    {"id": "cartoons_movies", "label": "🎬 Кино"},
    {"id": "food", "label": "🍓 Еда"},
    {"id": "environment", "label": "🌸 Природа"},
    {"id": "emoji", "label": "😊 Эмодзи"},
    {"id": "sport", "label": "⚽ Спорт"},
]

_SSL_CTX = ssl.create_default_context()
_USER_AGENT = "ditoo-studio/1.2"


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _resolve_public_ip(url: str, allowed_hosts: frozenset[str] = ALLOWED_PROVIDER_HOSTS) -> tuple[str, str, int, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Only https:// URLs are allowed")
    host = parsed.hostname.lower()
    if host not in allowed_hosts:
        raise ValueError(f"Host not allowed: {host}")
    port = parsed.port or 443
    if port != 443:
        raise ValueError("Only port 443 is allowed")
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError(f"DNS resolution failed for {host}")
    pinned_ip = ""
    for info in infos:
        ip_str = info[4][0]
        ip = ipaddress.ip_address(ip_str)
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ValueError(f"Disallowed non-global IP resolved for {host}")
        if not pinned_ip:
            pinned_ip = ip_str
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return host, pinned_ip, port, path


def _http_request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    allowed_hosts: frozenset[str] = ALLOWED_PROVIDER_HOSTS,
    max_bytes: int = MAX_JSON_BYTES,
    connect_timeout: float = CONNECT_TIMEOUT_SEC,
    read_timeout: float = READ_TIMEOUT_SEC,
) -> object:
    cur_url = url
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
    max_redirects = 3 if method == "GET" else 0
    for _ in range(max_redirects + 1):
        host, pinned_ip, port, path = _resolve_public_ip(cur_url, allowed_hosts=allowed_hosts)
        conn = http.client.HTTPSConnection(host, port, timeout=read_timeout, context=_SSL_CTX)
        raw_sock = None
        try:
            raw_sock = socket.create_connection((pinned_ip, port), timeout=connect_timeout)
            raw_sock.settimeout(read_timeout)
            try:
                tls_sock = _SSL_CTX.wrap_socket(raw_sock, server_hostname=host)
            except Exception:
                raw_sock.close()
                raise
            tls_sock.settimeout(read_timeout)
            conn.sock = tls_sock
            headers = {
                "Host": host,
                "User-Agent": _USER_AGENT,
                "Accept": "application/json",
            }
            if body is not None:
                headers["Content-Type"] = "application/json"
                headers["Content-Length"] = str(len(body))
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                if method != "GET":
                    raise RuntimeError(f"Unexpected redirect HTTP {resp.status} on {method}")
                loc = resp.getheader("Location")
                if not loc:
                    raise RuntimeError("Empty redirect location")
                next_url = urllib.parse.urljoin(cur_url, loc)
                # Validate redirect host/port/IP before following
                _resolve_public_ip(next_url, allowed_hosts=allowed_hosts)
                cur_url = next_url
                continue
            if resp.status != 200:
                raise RuntimeError(f"Upstream HTTP {resp.status}")
            buf = bytearray()
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    raise RuntimeError("Upstream JSON response exceeds size cap")
            return json.loads(buf.decode("utf-8"))
        finally:
            conn.close()
    raise RuntimeError("Too many redirects")


# ---------------------------------------------------------------------------
# Divoom Cloud anonymous provider (app.divoom-gz.com)
# ---------------------------------------------------------------------------
_DIVOOM_HOSTS = frozenset({"app.divoom-gz.com"})
_divoom_list_lock = threading.Lock()
_divoom_list_cache: dict[tuple[str, str, str, int, int], tuple[float, dict]] = {}
_divoom_neg_lock = threading.Lock()
_divoom_neg_cache: dict[str, float] = {}
_divoom_inflight_lock = threading.Lock()
_divoom_inflight: dict[str, tuple[threading.Event, dict]] = {}
_divoom_sem = threading.Semaphore(6)


def _prune_mem_cache(cache: dict, max_entries: int = 256) -> None:
    if len(cache) <= max_entries:
        return
    now = time.monotonic()
    expired = [k for k, v in cache.items() if (v if isinstance(v, float) else v[0]) <= now]
    for k in expired:
        cache.pop(k, None)
    if len(cache) > max_entries:
        overflow = len(cache) - max_entries
        for k in list(cache.keys())[:overflow]:
            cache.pop(k, None)


def _divoom_tags(raw_item: dict, cat: str) -> list[str]:
    tags: list[str] = []
    if cat and cat not in ("all", "new"):
        tags.append(cat)
    for key in ("FileTagArray", "FileTag", "FileLabel", "Keywords", "FileName"):
        val = raw_item.get(key)
        if not val:
            continue
        if isinstance(val, list):
            for entry in val:
                s = str(entry).strip().lower()
                if s and s not in tags:
                    tags.append(s)
        elif isinstance(val, str):
            for part in re.split(r"[,;/\s]+", val):
                s = part.strip().lower()
                if len(s) >= 2 and s not in tags:
                    tags.append(s)
    return tags[:12]


def search_divoom(
    q_en: str = "",
    cat: str = "all",
    sort: str = "popular",
    offset: int = 0,
    limit: int = 24,
) -> dict:
    eff_q = str(q_en or "").strip()
    eff_cat = cat if cat in DIVOOM_CLASSIFY_MAP else "all"
    eff_sort = "latest" if sort == "latest" else "popular"
    eff_offset = max(0, int(offset))
    eff_limit = max(1, min(60, int(limit)))
    cache_key = (eff_q.lower(), eff_cat, eff_sort, eff_offset, eff_limit)

    now = time.monotonic()
    with _divoom_list_lock:
        hit = _divoom_list_cache.get(cache_key)
        if hit and hit[0] > now:
            return dict(hit[1])

    classify_id = DIVOOM_CLASSIFY_MAP[eff_cat]
    if eff_q:
        url = "https://app.divoom-gz.com/SearchGalleryV3"
        payload = {
            "StartNum": eff_offset + 1,
            "EndNum": eff_offset + eff_limit,
            "Keywords": eff_q,
            "KeywordsEn": eff_q,
            "Classify": classify_id if eff_cat not in ("all", "new") else 0,
            "FileSize": 1,
            "FileType": 1,
            "FileSort": 0 if eff_sort == "latest" else 1,
            "Version": 19,
            "RefreshIndex": 0,
        }
    else:
        url = "https://app.divoom-gz.com/GetCategoryFileListV2"
        payload = {
            "StartNum": eff_offset + 1,
            "EndNum": eff_offset + eff_limit,
            "Classify": classify_id,
            "FileSize": 1,
            "FileType": 1,
            "FileSort": 0 if eff_sort == "latest" else 1,
            "Version": 19,
            "RefreshIndex": 0,
        }

    try:
        resp = _http_request_json(url, method="POST", payload=payload, allowed_hosts=_DIVOOM_HOSTS)
        if not isinstance(resp, dict) or resp.get("ReturnCode") != 0:
            raise RuntimeError("Divoom returned error")
        raw_list = resp.get("FileList")
        if not isinstance(raw_list, list):
            raw_list = []
        items: list[dict] = []
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            if entry.get("HideFlag"):
                continue
            if entry.get("FileSize") != 1:
                continue
            gid = str(entry.get("GalleryId", "")).strip()
            if not DIVOOM_ID_RE.match(gid):
                continue
            raw_name = str(entry.get("FileName") or "").strip()
            clean_name = re.sub(r"\s+", " ", raw_name)[:80]
            try:
                likes = int(entry.get("LikeCnt") or 0)
            except (TypeError, ValueError):
                likes = 0
            items.append({
                "id": f"divoom:{gid}",
                "divoom_id": gid,
                "title": clean_name or f"Divoom #{gid}",
                "url": f"/api/discover/divoom_gif/{gid}",
                "category": eff_cat,
                "source": "divoom",
                "tags": _divoom_tags(entry, eff_cat),
                "animated": True,
                "likes": max(0, likes),
                "author": str(entry.get("UserName") or "").strip()[:60],
            })
        try:
            total = min(max(int(resp.get("FileListNum") or len(items)), len(items)), 10000)
        except (TypeError, ValueError):
            total = len(items)
        result = {
            "items": items,
            "total": total,
            "offset": eff_offset,
            "limit": eff_limit,
            "offline": False,
        }
    except Exception:
        return {
            "items": [],
            "total": 0,
            "offset": eff_offset,
            "limit": eff_limit,
            "offline": True,
        }

    with _divoom_list_lock:
        _prune_mem_cache(_divoom_list_cache, 256)
        _divoom_list_cache[cache_key] = (time.monotonic() + DIVOOM_TTL_SEC, result)
    return dict(result)


def _render_divoom_gif(pic_count: int, file_data: list, speed_raw: object) -> bytes:
    if not (1 <= pic_count <= 128):
        raise RuntimeError("Invalid Divoom frame count")
    if not isinstance(file_data, list) or len(file_data) != pic_count * 768:
        raise RuntimeError("Invalid Divoom frame payload length")
    try:
        speed = int(speed_raw or 0)
    except (TypeError, ValueError):
        speed = 0
    if speed <= 0:
        speed = 120
    dur_ms = max(40, min(2000, speed))

    frames: list[Image.Image] = []
    for idx in range(pic_count):
        base = idx * 768
        raw_rgb = bytearray(768)
        for j in range(768):
            v = file_data[base + j]
            if not isinstance(v, int) or isinstance(v, bool):
                raise RuntimeError("Invalid Divoom pixel value")
            raw_rgb[j] = 0 if v < 0 else (255 if v > 255 else v)
        frames.append(Image.frombytes("RGB", (16, 16), bytes(raw_rgb)))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        loop=0,
        duration=dur_ms,
        disposal=2,
    )
    out = buf.getvalue()
    if not out or not out.startswith(b"GIF89a"):
        raise RuntimeError("Failed to encode GIF89a")
    return out


def _prune_divoom_disk_cache(cache_dir: Path) -> None:
    try:
        now = time.time()
        entries: list[tuple[float, Path]] = []
        for p in cache_dir.iterdir():
            if not p.name.endswith(".gif") or not p.is_file():
                continue
            try:
                st = p.stat()
                entries.append((st.st_mtime, p))
            except OSError:
                continue
        if len(entries) <= DIVOOM_MAX_CACHE_FILES:
            return
        entries.sort(key=lambda pair: pair[0])
        to_remove = len(entries) - DIVOOM_MAX_CACHE_FILES
        for mtime, p in entries:
            if to_remove <= 0:
                break
            if mtime >= now - DIVOOM_PRUNE_MIN_AGE_SEC:
                continue
            try:
                p.unlink(missing_ok=True)
                to_remove -= 1
            except OSError:
                continue
    except OSError:
        return


def fetch_divoom_gif_bytes(data_dir: Path, gallery_id: str) -> bytes:
    gid = str(gallery_id).strip()
    if not DIVOOM_ID_RE.match(gid):
        raise ValueError("Invalid Divoom gallery ID")

    cache_dir = Path(data_dir) / "cache" / "divoom"
    cache_path = cache_dir / f"{gid}.gif"
    try:
        if cache_path.is_file():
            cached = cache_path.read_bytes()
            if cached.startswith(b"GIF8"):
                return cached
    except OSError:
        pass

    now = time.monotonic()
    with _divoom_neg_lock:
        exp = _divoom_neg_cache.get(gid)
        if exp and exp > now:
            raise RuntimeError("Unavailable")
        if exp:
            _divoom_neg_cache.pop(gid, None)

    is_leader = False
    with _divoom_inflight_lock:
        existing = _divoom_inflight.get(gid)
        if existing is None:
            event = threading.Event()
            holder: dict = {"data": None, "error": None}
            _divoom_inflight[gid] = (event, holder)
            is_leader = True
        else:
            event, holder = existing

    if not is_leader:
        if not event.wait(timeout=30.0):
            raise RuntimeError("Timed out waiting for Divoom fetch")
        if holder["error"] is not None:
            raise RuntimeError(str(holder["error"]))
        if holder["data"] is None:
            raise RuntimeError("Unavailable")
        return holder["data"]

    try:
        with _divoom_sem:
            resp = _http_request_json(
                "https://app.divoom-gz.com/Cloud/GetFileData",
                method="POST",
                payload={"GalleryId": int(gid)},
                allowed_hosts=_DIVOOM_HOSTS,
                max_bytes=MAX_JSON_BYTES,
            )
        if not isinstance(resp, dict) or resp.get("ReturnCode") != 0:
            raise RuntimeError("Divoom asset unavailable")
        pic_count = resp.get("PicCount")
        file_data = resp.get("FileData")
        if not isinstance(pic_count, int) or isinstance(pic_count, bool):
            raise RuntimeError("Invalid Divoom PicCount")
        gif_bytes = _render_divoom_gif(pic_count, file_data, resp.get("Speed"))
        try:
            _atomic_write_bytes(cache_path, gif_bytes)
            _prune_divoom_disk_cache(cache_dir)
        except OSError:
            pass
        holder["data"] = gif_bytes
        return gif_bytes
    except Exception as exc:
        with _divoom_neg_lock:
            _prune_mem_cache(_divoom_neg_cache, 512)
            _divoom_neg_cache[gid] = time.monotonic() + DIVOOM_NEG_TTL_SEC
        holder["error"] = exc
        raise RuntimeError(f"Divoom fetch failed: {exc}") from exc
    finally:
        with _divoom_inflight_lock:
            _divoom_inflight.pop(gid, None)
        event.set()


# ---------------------------------------------------------------------------
# Pixel Frames live GitHub provider (raw.githubusercontent.com)
# ---------------------------------------------------------------------------
_PF_HOSTS = frozenset({"raw.githubusercontent.com"})
_pf_cache_lock = threading.Lock()

_PF_TAG_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("space", ("space", "galaxy", "planet", "rocket", "ufo", "alien", "moon", "mars", "earth", "comet", "nebula", "starfield", "orbit", "astronaut")),
    ("animals", ("cat", "dog", "fish", "aquarium", "frog", "bunny", "rabbit", "owl", "fox", "bear", "bird", "bee", "penguin", "duck", "crab", "octopus", "jellyfish", "whale", "turtle", "pet", "animal")),
    ("food", ("food", "pizza", "cake", "coffee", "tea", "boba", "donut", "ramen", "sushi", "burger", "berry", "strawberry", "cherry", "peach", "fruit", "cookie", "ice cream", "drink", "cup")),
    ("love", ("heart", "love", "kiss", "valentine", "cupid", "romance", "rose")),
    ("magic", ("magic", "potion", "wizard", "witch", "ghost", "bat", "spell", "crystal", "gem", "dragon", "cauldron", "halloween", "mystic", "fairy", "flame", "fire")),
    ("cozy", ("cozy", "lofi", "fireplace", "lamp", "lava", "cabin", "lantern", "window", "rainy", "rain", "candle", "snow globe", "winter", "desk", "sleep", "warm", "home", "tea")),
    ("neon", ("neon", "cyber", "synthwave", "retrowave", "plasma", "matrix", "laser", "glow", "vortex", "tunnel", "glitch", "grid", "vaporwave", "disco", "equalizer")),
    ("retro", ("retro", "arcade", "game", "rpg", "pixel", "cassette", "vinyl", "boombox", "snake", "brick", "racer", "shooter", "chest", "slime", "boss", "8bit", "sword", "coin")),
    ("nature", ("nature", "aurora", "forest", "flower", "tree", "leaf", "butterfly", "mushroom", "rainbow", "sky", "cloud", "sun", "sunset", "ocean", "sea", "wave", "snow", "snowflake", "spring", "plant")),
)


def _infer_pf_category(title: str, tags: list[str], raw_cat: str = "") -> str:
    hay = " ".join([raw_cat, title, *tags]).lower()
    for cat_id, keywords in _PF_TAG_CATEGORY_RULES:
        for kw in keywords:
            if kw in hay:
                return cat_id
    return "neon"


def _validate_pf_item(raw: object) -> dict | None:
    if not isinstance(raw, dict):
        return None
    entry_id = str(raw.get("id") or "").strip()
    raw_id = entry_id[3:] if entry_id.startswith("pf:") else entry_id
    if not raw_id or not PF_ID_RE.match(raw_id):
        return None
    fname = str(raw.get("file") or "").strip()
    if fname:
        if not PF_FILE_RE.match(fname):
            return None
        url = f"{PF_IMAGE_BASE}/{urllib.parse.quote(fname)}"
        animated = fname.lower().endswith(".gif")
    else:
        url = str(raw.get("url") or "").strip()
        if not url.startswith(f"{PF_IMAGE_BASE}/") or ".." in url:
            return None
        animated = bool(raw.get("animated", url.lower().endswith(".gif")))
    item_id = f"pf:{raw_id}"
    title = str(raw.get("title") or raw.get("name") or raw_id).strip()[:100]
    raw_tags = raw.get("tags")
    tags = [str(t).strip().lower() for t in raw_tags if str(t).strip()][:16] if isinstance(raw_tags, list) else []
    raw_cat = str(raw.get("category") or "").strip().lower()
    valid_cats = {c["id"] for c in PIXEL_FRAMES_CATEGORIES if c["id"] != "all"}
    category = raw_cat if raw_cat in valid_cats else _infer_pf_category(title, tags, raw_cat)
    return {
        "id": item_id,
        "title": title,
        "url": url,
        "category": category,
        "source": "pixel-frames",
        "tags": tags,
        "animated": animated,
    }


def _read_pf_cache(cache_path: Path) -> tuple[list[dict], bool]:
    try:
        if not cache_path.is_file():
            return [], False
        age = time.time() - cache_path.stat().st_mtime
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            return [], False
        items: list[dict] = []
        seen: set[str] = set()
        for entry in payload:
            norm = _validate_pf_item(entry)
            if norm and norm["id"] not in seen:
                seen.add(norm["id"])
                items.append(norm)
        if not items:
            return [], False
        return items, age < PF_CACHE_TTL_SEC
    except (OSError, ValueError):
        return [], False


def load_pixel_frames(data_dir: Path, refresh: bool = False) -> tuple[list[dict], bool]:
    cache_path = Path(data_dir) / "pixel_frames_catalog.json"
    with _pf_cache_lock:
        cached, is_fresh = _read_pf_cache(cache_path)
        if cached and is_fresh and not refresh:
            return cached, False

    try:
        merged: list[dict] = []
        seen: set[str] = set()
        for data_url in PF_DATA_URLS:
            raw_list = _http_request_json(data_url, method="GET", allowed_hosts=_PF_HOSTS)
            if not isinstance(raw_list, list):
                raise RuntimeError(f"Unexpected JSON shape from {data_url}")
            for entry in raw_list:
                norm = _validate_pf_item(entry)
                if norm and norm["id"] not in seen:
                    seen.add(norm["id"])
                    merged.append(norm)
        if not merged:
            raise RuntimeError("Empty Pixel Frames catalog")
        encoded = json.dumps(merged, ensure_ascii=False).encode("utf-8")
        with _pf_cache_lock:
            _atomic_write_bytes(cache_path, encoded)
        return merged, False
    except Exception:
        return cached, True


# ---------------------------------------------------------------------------
# LaMetric live provider (developer.lametric.com)
# ---------------------------------------------------------------------------
LAMETRIC_MAX_STREAM_ITEMS = 400
LAMETRIC_MAX_FETCHES_PER_CALL = 3
_LAMETRIC_HOSTS = frozenset({"developer.lametric.com"})
_LAMETRIC_VALID_CATS = frozenset(c["id"] for c in LAMETRIC_CATEGORIES)
_lametric_cache_lock = threading.Lock()
_lametric_cache: dict[tuple[str, str, bool], dict] = {}
_lametric_stream_locks: dict[tuple[str, str, bool], threading.Lock] = {}


def _parse_lametric_page(raw_icons: list, eff_cat: str, eff_anim: bool) -> list[dict]:
    out: list[dict] = []
    for entry in raw_icons:
        if not isinstance(entry, dict):
            continue
        iid = str(entry.get("id", "")).strip()
        if not LAMETRIC_ID_RE.match(iid):
            continue
        animated = entry.get("type") == 1
        if eff_anim and not animated:
            continue
        clean_url = f"{LAMETRIC_THUMB_BASE}/{iid}.gif" if animated else f"{LAMETRIC_THUMB_BASE}/{iid}_icon_thumb.png"
        thumb_url = f"{LAMETRIC_THUMB_BASE}/{iid}_icon_thumb.gif" if animated else clean_url
        cat_str = str(entry.get("category") or eff_cat).strip()
        out.append({
            "id": f"lametric:{iid}",
            "title": str(entry.get("name") or f"LaMetric #{iid}").strip()[:80],
            "url": clean_url,
            "thumb_url": thumb_url,
            "category": cat_str,
            "source": "lametric",
            "tags": [cat_str.lower()] if cat_str else [],
            "animated": animated,
        })
    return out


def _prune_lametric_streams(now: float) -> None:
    if len(_lametric_cache) <= 128:
        return
    for key in list(_lametric_cache.keys()):
        st = _lametric_cache.get(key)
        if st is None or st.get("inflight", 0) > 0:
            continue
        if st.get("exp", 0.0) <= now:
            _lametric_cache.pop(key, None)
            _lametric_stream_locks.pop(key, None)
    if len(_lametric_cache) > 128:
        for key in list(_lametric_cache.keys()):
            if len(_lametric_cache) <= 128:
                break
            st = _lametric_cache.get(key)
            if st is None or st.get("inflight", 0) > 0:
                continue
            _lametric_cache.pop(key, None)
            _lametric_stream_locks.pop(key, None)


def search_lametric(
    q_en: str = "",
    cat: str = "Popular",
    offset: int = 0,
    limit: int = 24,
    animated_only: bool = True,
) -> dict:
    eff_q = str(q_en or "").strip()
    eff_cat = cat if cat in _LAMETRIC_VALID_CATS else "Popular"
    api_cat = "" if eff_q else eff_cat
    eff_offset = max(0, int(offset))
    eff_limit = max(1, min(60, int(limit)))
    eff_anim = bool(animated_only)
    stream_key = (eff_q.lower(), eff_cat, eff_anim)
    fetch_count = 48

    with _lametric_cache_lock:
        now = time.monotonic()
        _prune_lametric_streams(now)
        stream = _lametric_cache.get(stream_key)
        stream_lock = _lametric_stream_locks.get(stream_key)
        if stream is None or stream_lock is None:
            stream = {"exp": 0.0, "items": [], "seen": set(), "next_page": 0, "exhausted": False, "count_all": 0, "inflight": 0}
            stream_lock = threading.Lock()
            _lametric_cache[stream_key] = stream
            _lametric_stream_locks[stream_key] = stream_lock
        stream["inflight"] = int(stream.get("inflight", 0)) + 1

    try:
        with stream_lock:
            now = time.monotonic()
            if stream["exp"] <= now:
                stream.update({"exp": now + LAMETRIC_TTL_SEC, "items": [], "seen": set(), "next_page": 0, "exhausted": False, "count_all": 0})
            items: list[dict] = stream["items"]
            seen: set[str] = stream["seen"]
            fetches = 0
            offline = False
            while len(items) < eff_offset + eff_limit and not stream["exhausted"] and fetches < LAMETRIC_MAX_FETCHES_PER_CALL:
                query = urllib.parse.urlencode({"page": stream["next_page"], "category": api_cat, "search": eff_q, "count": fetch_count, "guest_icons": ""})
                url = f"https://developer.lametric.com/api/v1/dev/preloadicons?{query}"
                try:
                    resp = _http_request_json(url, method="GET", allowed_hosts=_LAMETRIC_HOSTS)
                    if not isinstance(resp, dict):
                        raise RuntimeError("Unexpected LaMetric payload")
                except Exception:
                    if not items:
                        stream["exp"] = 0.0
                        offline = True
                    break
                fetches += 1
                raw_icons = resp.get("icons") if isinstance(resp.get("icons"), list) else []
                for parsed in _parse_lametric_page(raw_icons, eff_cat, eff_anim):
                    if parsed["id"] not in seen:
                        seen.add(parsed["id"])
                        items.append(parsed)
                stream["next_page"] += 1
                try:
                    ca = int(resp.get("count_all") or 0)
                    if ca > stream["count_all"]:
                        stream["count_all"] = ca
                except (TypeError, ValueError):
                    pass
                if len(items) >= LAMETRIC_MAX_STREAM_ITEMS:
                    del items[LAMETRIC_MAX_STREAM_ITEMS:]
                    stream["exhausted"] = True
                elif len(raw_icons) < fetch_count:
                    stream["exhausted"] = True
            if offline:
                return {"items": [], "total": 0, "offset": eff_offset, "limit": eff_limit, "offline": True}
            page_items = [dict(it) for it in items[eff_offset : eff_offset + eff_limit]]
            if stream["exhausted"]:
                total = len(items)
            elif not page_items and fetches >= LAMETRIC_MAX_FETCHES_PER_CALL:
                total = len(items)
            else:
                total = max(len(items) + 1, stream["count_all"]) if page_items else len(items)
            return {"items": page_items, "total": total, "offset": eff_offset, "limit": eff_limit, "offline": False}
    finally:
        with _lametric_cache_lock:
            stream["inflight"] = max(0, int(stream.get("inflight", 1)) - 1)
