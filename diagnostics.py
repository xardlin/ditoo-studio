"""Allowlisted ring-buffer diagnostics & update-check metadata for Ditoo Studio."""
from __future__ import annotations

import collections
import hashlib
import importlib.metadata
import json
import logging
import os
import platform
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

RING_MAX_LINES = 200
RING_MAX_CHARS = 24_000
UPDATE_CACHE_SEC = 6 * 3600
GITHUB_REPO = "xardlin/ditoo-studio"
ALLOWED_UPDATE_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}

_REDACT_PATTERNS = [
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+", re.IGNORECASE), lambda _m: r"C:\Users\<USER>"),
    (re.compile(r"/bot\d+:[A-Za-z0-9_-]+/"), "/bot<REDACTED>/"),
    (re.compile(r"(?i)(token|password|secret|key)=([^\s&]+)"), r"\1=<REDACTED>"),
    (re.compile(r"\b([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b"), "<BT-MAC>"),
]


def sanitize_text(s: str) -> str:
    out = s
    for pat, repl in _REDACT_PATTERNS:
        out = pat.sub(repl, out)
    return out


class RingLogHandler(logging.Handler):
    """Stores the last N sanitized log lines in memory."""

    def __init__(self, maxlen: int = RING_MAX_LINES) -> None:
        super().__init__(level=logging.INFO)
        self.lines: collections.deque[str] = collections.deque(maxlen=maxlen)
        self.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = sanitize_text(self.format(record))[:300]
            self.lines.append(msg)
        except Exception:
            pass

    def dump(self) -> list[str]:
        out: list[str] = []
        used = 0
        for line in reversed(self.lines):
            if used + len(line) > RING_MAX_CHARS:
                break
            out.append(line)
            used += len(line)
        return list(reversed(out))


_RING_HANDLER: RingLogHandler | None = None


def install_ring_logger() -> RingLogHandler:
    global _RING_HANDLER
    if _RING_HANDLER is None:
        _RING_HANDLER = RingLogHandler()
        logging.getLogger().addHandler(_RING_HANDLER)
    return _RING_HANDLER


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return "n/a"


def build_diagnostics_report(ctrl: Any, app_version: str, started_at: float) -> str:
    """Build a privacy-safe allowlisted text report for sharing in Telegram."""
    ble = ctrl.ble.status
    w = ctrl.weather
    s = ctrl.settings
    items = ctrl.library.list()
    media_total_frames = sum(int(it.get("frame_count", 0)) for it in items)
    logs = (_RING_HANDLER.dump() if _RING_HANDLER else [])[-200:]

    payload = {
        "app": "Ditoo Studio",
        "version": app_version,
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "arch": platform.machine(),
        "python": platform.python_version(),
        "packages": {
            "bleak": _pkg_version("bleak"),
            "pillow": _pkg_version("pillow"),
            "starlette": _pkg_version("starlette"),
            "uvicorn": _pkg_version("uvicorn"),
            "pynacl": _pkg_version("pynacl"),
        },
        "uptime_sec": int(max(0, time.time() - started_at)),
        "ble": {
            "state": ble.state,
            "firmware": ble.firmware,
            "mtu_size": ble.mtu_size,
            "chunk_size": ble.chunk_size,
            "reconnect_attempts": ble.reconnect_attempts,
            "last_error": sanitize_text(ble.last_error or ""),
            "last_seen": ble.last_seen,
        },
        "mode": {
            "active_mode": s.active_mode,
            "active_id": s.active_id if s.active_mode == "theme" else "<media>",
            "clock_style": s.clock_style,
            "auto_brightness": s.auto_brightness,
            "brightness": s.brightness,
            "playlist_interval_sec": s.playlist_interval_sec,
        },
        "media_count": len(items),
        "media_total_frames": media_total_frames,
        "weather_ok": w.ok,
        "weather_desc": w.description,
    }
    header = f"=== Ditoo Studio Diagnostics v{app_version} ==="
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    log_block = "\n".join(logs) if logs else "(пусто)"
    return f"{header}\n{body}\n--- Последние логи ({len(logs)}) ---\n{log_block}\n"


def _parse_ver_tuple(ver: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", ver or "")
    return tuple(int(x) for x in nums[:4]) or (0,)


class _AllowedUpdateRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urllib.parse.urlparse(newurl)
        if p.scheme != "https" or (p.hostname or "").lower() not in ALLOWED_UPDATE_HOSTS:
            raise urllib.error.URLError(f"Disallowed redirect host: {p.hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_UPDATE_OPENER = urllib.request.build_opener(_AllowedUpdateRedirect())


def check_latest_release(
    current_version: str,
    cache_path: Path,
    repo: str = GITHUB_REPO,
    force: bool = False,
) -> dict[str, Any]:
    """Check GitHub Releases API (never raw.githubusercontent.com) with 6h ETag cache."""
    now = time.time()
    cache: dict[str, Any] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    if not force and cache.get("checked_at") and now - float(cache["checked_at"]) < UPDATE_CACHE_SEC:
        latest = str(cache.get("latest_version") or current_version)
        return {
            **cache,
            "current_version": current_version,
            "update_available": _parse_ver_tuple(latest) > _parse_ver_tuple(current_version),
            "cached": True,
        }

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {"User-Agent": f"ditoo-studio/{current_version}", "Accept": "application/vnd.github+json"}
    if cache.get("etag") and not force:
        headers["If-None-Match"] = str(cache["etag"])

    req = urllib.request.Request(url, headers=headers)
    try:
        with _UPDATE_OPENER.open(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            etag = resp.headers.get("ETag", "")
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and cache:
            cache["checked_at"] = now
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            latest = str(cache.get("latest_version") or current_version)
            return {
                **cache,
                "current_version": current_version,
                "update_available": _parse_ver_tuple(latest) > _parse_ver_tuple(current_version),
                "cached": True,
            }
        return {
            "ok": False,
            "current_version": current_version,
            "latest_version": cache.get("latest_version", current_version),
            "update_available": False,
            "error": f"GitHub HTTP {exc.code}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "current_version": current_version,
            "latest_version": cache.get("latest_version", current_version),
            "update_available": False,
            "error": f"Сеть недоступна ({type(exc).__name__})",
        }

    tag = str(data.get("tag_name") or "").lstrip("vV")
    assets = {a.get("name", ""): a.get("browser_download_url", "") for a in (data.get("assets") or [])}
    result = {
        "ok": True,
        "etag": etag,
        "checked_at": now,
        "latest_version": tag,
        "notes": str(data.get("body") or "").strip()[:1200],
        "release_url": str(data.get("html_url") or ""),
        "assets": assets,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(cache_path)
    return {
        **result,
        "current_version": current_version,
        "update_available": _parse_ver_tuple(tag) > _parse_ver_tuple(current_version),
        "cached": False,
    }


def requirements_hash(path: Path) -> str:
    if not path.exists():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()
