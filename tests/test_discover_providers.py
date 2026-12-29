"""Offline mocked unit & route tests for discover_providers.py and multi-catalog API."""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image
from starlette.testclient import TestClient

STUDIO_DIR = Path(__file__).resolve().parent.parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import discover  # noqa: E402
import discover_providers as dp  # noqa: E402
import server  # noqa: E402


def _clear_provider_caches() -> None:
    with dp._divoom_list_lock:
        dp._divoom_list_cache.clear()
    with dp._divoom_neg_lock:
        dp._divoom_neg_cache.clear()
    with dp._divoom_inflight_lock:
        dp._divoom_inflight.clear()
    with dp._lametric_cache_lock:
        dp._lametric_cache.clear()
    with server._discover_raw_cache_lock:
        server._discover_raw_cache.clear()
        server._discover_raw_cache_bytes = 0


@pytest.fixture(autouse=True)
def _reset_caches():
    _clear_provider_caches()
    yield
    _clear_provider_caches()


def _solid_frame_data(pic_count: int, color: tuple[int, int, int] = (255, 100, 180)) -> list[int]:
    return list(color) * (256 * pic_count)


# ---------------------------------------------------------------------------
# Divoom Cloud tests
# ---------------------------------------------------------------------------


def test_divoom_search_category_keyword_cache_and_hideflag(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, str, dict | None]] = []

    def _fake_http(url: str, *, method: str = "GET", payload: dict | None = None, **_kw):
        calls.append((method, url, payload))
        return {
            "ReturnCode": 0,
            "FileListNum": 1200,
            "FileList": [
                {
                    "GalleryId": 12345,
                    "FileName": "Cute Cat",
                    "FileSize": 1,
                    "HideFlag": 0,
                    "LikeCnt": 42,
                    "UserName": "alice",
                    "FileTagArray": ["cat", "cute"],
                },
                {
                    "GalleryId": 99999,
                    "FileName": "Hidden",
                    "FileSize": 1,
                    "HideFlag": 1,
                    "LikeCnt": 10,
                },
                {
                    "GalleryId": 77777,
                    "FileName": "WrongSize",
                    "FileSize": 2,
                    "HideFlag": 0,
                },
            ],
        }

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    # Category request (empty q_en) -> GetCategoryFileListV2
    res_cat = dp.search_divoom(q_en="", cat="animal", sort="latest", offset=24, limit=12)
    assert res_cat["offline"] is False
    assert res_cat["total"] == 1200
    assert len(res_cat["items"]) == 1
    it = res_cat["items"][0]
    assert it["id"] == "divoom:12345"
    assert it["divoom_id"] == "12345"
    assert it["url"] == "/api/discover/divoom_gif/12345"
    assert it["likes"] == 42
    assert it["author"] == "alice"
    assert it["animated"] is True
    assert "cat" in it["tags"]

    method, url, payload = calls[0]
    assert method == "POST"
    assert url.endswith("/GetCategoryFileListV2")
    assert payload is not None
    assert payload["Classify"] == dp.DIVOOM_CLASSIFY_MAP["animal"]
    assert payload["FileSort"] == 0
    assert payload["StartNum"] == 25
    assert payload["EndNum"] == 36
    assert payload["FileSize"] == 1

    # Cache hit on identical args does NOT hit upstream again
    res_cached = dp.search_divoom(q_en="", cat="animal", sort="latest", offset=24, limit=12)
    assert res_cached == res_cat
    assert len(calls) == 1

    # Keyword request -> SearchGalleryV3
    res_kw = dp.search_divoom(q_en="cat", cat="all", sort="popular", offset=0, limit=8)
    assert res_kw["offline"] is False
    assert len(calls) == 2
    _, kw_url, kw_payload = calls[1]
    assert kw_url.endswith("/SearchGalleryV3")
    assert kw_payload is not None
    assert kw_payload["Keywords"] == "cat"
    assert kw_payload["KeywordsEn"] == "cat"
    assert kw_payload["Classify"] == 0
    assert kw_payload["FileSort"] == 1


def test_divoom_fetch_gif_render_speed_clamp_and_disk_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls = 0

    def _fake_http(url: str, *, payload: dict | None = None, **_kw):
        nonlocal calls
        calls += 1
        assert url.endswith("/Cloud/GetFileData")
        assert payload == {"GalleryId": 4242}
        return {
            "ReturnCode": 0,
            "PicCount": 2,
            "Speed": 0,  # must be clamped to default 120ms
            "FileData": _solid_frame_data(1, (10, 200, 255)) + _solid_frame_data(1, (255, 80, 160)),
        }

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    raw1 = dp.fetch_divoom_gif_bytes(tmp_path, "4242")
    assert raw1.startswith(b"GIF89a")
    with Image.open(io.BytesIO(raw1)) as im:
        assert im.size == (16, 16)
        assert im.info.get("duration") == 120

    cache_file = tmp_path / "cache" / "divoom" / "4242.gif"
    assert cache_file.is_file()

    # Second call reads directly from disk cache without hitting upstream
    raw2 = dp.fetch_divoom_gif_bytes(tmp_path, "4242")
    assert raw2 == raw1
    assert calls == 1


@pytest.mark.parametrize("bad_id", ["../123", "abc", "", "12345678901", "12a"])
def test_divoom_fetch_rejects_invalid_ids(tmp_path: Path, bad_id: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(dp, "_http_request_json", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("no net")))
    with pytest.raises(ValueError):
        dp.fetch_divoom_gif_bytes(tmp_path, bad_id)


@pytest.mark.parametrize(
    "payload",
    [
        {"ReturnCode": 0, "PicCount": 0, "Speed": 100, "FileData": []},
        {"ReturnCode": 0, "PicCount": 129, "Speed": 100, "FileData": [0] * (129 * 768)},
        {"ReturnCode": 0, "PicCount": 2, "Speed": 100, "FileData": [0] * 768},
    ],
)
def test_divoom_fetch_rejects_bad_payload_and_neg_caches(
    tmp_path: Path, payload: dict, monkeypatch: pytest.MonkeyPatch
):
    calls = 0

    def _fake_http(*_a, **_kw):
        nonlocal calls
        calls += 1
        return payload

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    with pytest.raises(RuntimeError):
        dp.fetch_divoom_gif_bytes(tmp_path, "5555")
    assert calls == 1

    # Immediate retry hits negative cache instead of hammering upstream
    with pytest.raises(RuntimeError):
        dp.fetch_divoom_gif_bytes(tmp_path, "5555")
    assert calls == 1


def test_divoom_single_flight_deduplication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls = 0
    calls_lock = threading.Lock()
    entered = threading.Event()
    release = threading.Event()

    def _fake_http(*_a, **_kw):
        nonlocal calls
        with calls_lock:
            calls += 1
        entered.set()
        release.wait(timeout=5.0)
        return {
            "ReturnCode": 0,
            "PicCount": 1,
            "Speed": 150,
            "FileData": _solid_frame_data(1, (255, 0, 128)),
        }

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    results: list[bytes] = []
    errors: list[Exception] = []
    res_lock = threading.Lock()

    def _worker():
        try:
            data = dp.fetch_divoom_gif_bytes(tmp_path, "8888")
            with res_lock:
                results.append(data)
        except Exception as exc:
            with res_lock:
                errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(5)]
    for t in threads:
        t.start()
    assert entered.wait(timeout=2.0)
    time.sleep(0.05)
    release.set()
    for t in threads:
        t.join(timeout=5.0)

    assert not errors
    assert len(results) == 5
    assert calls == 1
    assert all(r.startswith(b"GIF89a") and r == results[0] for r in results)


def test_divoom_safe_cache_pruning_respects_max_and_grace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cache_dir = tmp_path / "cache" / "divoom"
    cache_dir.mkdir(parents=True)
    monkeypatch.setattr(dp, "DIVOOM_MAX_CACHE_FILES", 3)
    monkeypatch.setattr(dp, "DIVOOM_PRUNE_MIN_AGE_SEC", 60)

    now = time.time()
    old_files = []
    for idx in range(3):
        p = cache_dir / f"old{idx}.gif"
        p.write_bytes(b"GIF89a")
        os.utime(p, (now - 120 - (3 - idx) * 10, now - 120 - (3 - idx) * 10))
        old_files.append(p)

    fresh_files = []
    for idx in range(2):
        p = cache_dir / f"fresh{idx}.gif"
        p.write_bytes(b"GIF89a")
        os.utime(p, (now - 5, now - 5))
        fresh_files.append(p)

    dp._prune_divoom_disk_cache(cache_dir)
    # 5 total, max=3 -> remove 2 oldest files that are older than 60s grace
    remaining = {p.name for p in cache_dir.iterdir()}
    assert remaining == {"old2.gif", "fresh0.gif", "fresh1.gif"}


# ---------------------------------------------------------------------------
# Pixel Frames tests
# ---------------------------------------------------------------------------


def test_pixel_frames_merges_dedupes_caches_and_soft_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def _fake_http(url: str, **_kw):
        calls.append(url)
        if url.endswith("/generated.json"):
            return [
                {"id": "jellyfish", "title": "Jellyfish", "file": "jellyfish.gif", "tags": ["neon", "ocean"]},
                {"id": "dup", "title": "First", "file": "dup.gif", "tags": ["space"]},
            ]
        if url.endswith("/images.json"):
            return [
                {"id": "dup", "title": "Duplicate", "file": "dup2.png", "tags": ["cat"]},
                {"id": "cozy_cup", "title": "Tea Cup", "file": "tea.png", "tags": ["tea", "cozy"]},
            ]
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    items, offline = dp.load_pixel_frames(tmp_path)
    assert offline is False
    assert len(items) == 3
    assert len(calls) == 2
    by_id = {it["id"]: it for it in items}
    assert by_id["pf:dup"]["title"] == "First"
    assert by_id["pf:jellyfish"]["animated"] is True
    assert by_id["pf:cozy_cup"]["animated"] is False
    assert (tmp_path / "pixel_frames_catalog.json").is_file()

    # Fresh cache hit does not hit network
    monkeypatch.setattr(dp, "_http_request_json", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("no net")))
    cached_items, cached_offline = dp.load_pixel_frames(tmp_path)
    assert cached_offline is False
    assert len(cached_items) == 3

    # Soft-fail on refresh returns cached items + offline=True
    def _boom(*_a, **_kw):
        raise RuntimeError("network down")

    monkeypatch.setattr(dp, "_http_request_json", _boom)
    fallback_items, fallback_offline = dp.load_pixel_frames(tmp_path, refresh=True)
    assert fallback_offline is True
    assert len(fallback_items) == 3


# ---------------------------------------------------------------------------
# LaMetric tests
# ---------------------------------------------------------------------------


def test_lametric_search_clears_category_filters_animated_and_maps_urls(monkeypatch: pytest.MonkeyPatch):
    seen_urls: list[str] = []

    def _fake_http(url: str, **_kw):
        seen_urls.append(url)
        return {
            "count_all": 250,
            "icons": [
                {"id": 101, "name": "Beating Heart", "type": 1, "category": "emoji"},
                {"id": 202, "name": "Static Heart", "type": 0, "category": "emoji"},
            ],
        }

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    # Search with q_en must send category="" and filter type==1 when animated_only=True
    res_anim = dp.search_lametric(q_en="heart", cat="Popular", offset=0, limit=12, animated_only=True)
    assert res_anim["offline"] is False
    assert "category=&" in seen_urls[0]
    assert "search=heart" in seen_urls[0]
    assert len(res_anim["items"]) == 1
    assert res_anim["items"][0]["id"] == "lametric:101"
    assert res_anim["items"][0]["url"].endswith("/101.gif")
    assert res_anim["items"][0]["thumb_url"].endswith("/101_icon_thumb.gif")
    assert res_anim["items"][0]["animated"] is True

    # animated_only=False keeps both and maps GIF vs PNG URLs correctly
    res_all = dp.search_lametric(q_en="heart", cat="Popular", offset=0, limit=12, animated_only=False)
    assert res_all["offline"] is False
    assert len(res_all["items"]) == 2
    assert res_all["items"][0]["url"].endswith("/101.gif")
    assert res_all["items"][0]["thumb_url"].endswith("/101_icon_thumb.gif")
    assert res_all["items"][1]["url"].endswith("/202_icon_thumb.png")
    assert res_all["items"][1]["thumb_url"].endswith("/202_icon_thumb.png")
    assert res_all["items"][1]["animated"] is False


# ---------------------------------------------------------------------------
# Server routes (TestClient) tests
# ---------------------------------------------------------------------------


def _make_client(tmp_path: Path):
    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=False)
    app = server.create_app(ctrl)
    return ctrl, app


def _csrf_headers(client: TestClient) -> dict[str, str]:
    html = client.get("/").text
    tok = html.split('name="ditoo-csrf" content="')[1].split('"')[0]
    return {"X-Ditoo-Token": tok}


def _tiny_gif_bytes() -> bytes:
    buf = io.BytesIO()
    im1 = Image.new("RGB", (16, 16), (255, 80, 160))
    im2 = Image.new("RGB", (16, 16), (80, 200, 255))
    im1.save(buf, format="GIF", save_all=True, append_images=[im2], loop=0, duration=120, disposal=2)
    return buf.getvalue()


def test_allowed_discover_hosts_includes_lametric():
    assert "developer.lametric.com" in server.ALLOWED_DISCOVER_HOSTS
    assert "raw.githubusercontent.com" in server.ALLOWED_DISCOVER_HOSTS
    assert "fonts.gstatic.com" in server.ALLOWED_DISCOVER_HOSTS
    assert "app.divoom-gz.com" not in server.ALLOWED_DISCOVER_HOSTS


def test_server_discover_sources_and_divoom_gif_proxy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "noto_catalog.json").write_text(
        json.dumps({"icons": [{"codepoint": "1f431", "tags": ["cat"], "categories": ["Animals and Nature"]}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        dp,
        "search_divoom",
        lambda **_kw: {
            "items": [{"id": "divoom:1001", "divoom_id": "1001", "title": "Cat", "url": "/api/discover/divoom_gif/1001", "category": "all", "source": "divoom", "tags": ["cat"], "animated": True, "likes": 7, "author": "a"}],
            "total": 1,
            "offset": 0,
            "limit": 12,
            "offline": False,
        },
    )
    monkeypatch.setattr(
        dp,
        "load_pixel_frames",
        lambda _d, refresh=False: (
            [{"id": "pf:live-1", "title": "Live 1", "url": "https://raw.githubusercontent.com/keschyfoo/pixel-frames/main/images/live1.gif", "category": "neon", "source": "pixel-frames", "tags": ["neon"], "animated": True}],
            False,
        ),
    )
    monkeypatch.setattr(
        dp,
        "search_lametric",
        lambda **_kw: {
            "items": [{"id": "lametric:55", "title": "Heart", "url": "https://developer.lametric.com/content/apps/icon_thumbs/55.gif", "category": "Popular", "source": "lametric", "tags": ["popular"], "animated": True}],
            "total": 1,
            "offset": 0,
            "limit": 12,
            "offline": False,
        },
    )

    gif_bytes = _tiny_gif_bytes()

    def _fake_gif(_d: Path, gid: str) -> bytes:
        if gid == "9999":
            raise RuntimeError("upstream boom")
        return gif_bytes

    monkeypatch.setattr(dp, "fetch_divoom_gif_bytes", _fake_gif)

    _ctrl, app = _make_client(tmp_path)
    with TestClient(app) as client:
        for src in ("all", "divoom", "pixel-frames", "lametric", "noto"):
            r = client.get(f"/api/discover?source={src}&limit=12")
            assert r.status_code == 200
            data = r.json()
            assert data["source"] == src
            assert data["offline"] is False
            assert len(data["items"]) >= 1

        # Divoom GIF proxy: valid 200 image/gif, invalid id 400, upstream error 502
        ok_resp = client.get("/api/discover/divoom_gif/1001")
        assert ok_resp.status_code == 200
        assert ok_resp.headers["content-type"].startswith("image/gif")
        assert ok_resp.content.startswith(b"GIF89a")

        bad_resp = client.get("/api/discover/divoom_gif/abc")
        assert bad_resp.status_code == 400

        err_resp = client.get("/api/discover/divoom_gif/9999")
        assert err_resp.status_code == 502


def test_server_discover_install_with_divoom_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    gif_bytes = _tiny_gif_bytes()
    monkeypatch.setattr(dp, "fetch_divoom_gif_bytes", lambda _d, _gid: gif_bytes)

    _ctrl, app = _make_client(tmp_path)
    with TestClient(app) as client:
        # Missing CSRF -> 403
        assert client.post("/api/discover/install", json={"divoom_id": "1001", "play": False}).status_code == 403

        hdr = _csrf_headers(client)
        # Invalid divoom_id -> 400
        bad = client.post("/api/discover/install", headers=hdr, json={"divoom_id": "../123", "play": False})
        assert bad.status_code == 400

        # Valid 200 + idempotent save by source_key
        r1 = client.post(
            "/api/discover/install",
            headers=hdr,
            json={"divoom_id": "1001", "title": "Divoom Cat", "play": False},
        )
        assert r1.status_code == 200
        j1 = r1.json()
        assert j1["ok"] is True
        assert j1["item"]["source_key"] == "divoom:1001"

        r2 = client.post(
            "/api/discover/install",
            headers=hdr,
            json={"divoom_id": "1001", "title": "Divoom Cat", "play": False},
        )
        assert r2.status_code == 200
        j2 = r2.json()
        assert j2["ok"] is True
        assert j2["item"]["id"] == j1["item"]["id"]


def test_server_discover_preview_guards_cache_and_zero_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    gif_bytes = _tiny_gif_bytes()
    url_calls = 0
    divoom_calls = 0

    def _fake_fetch_url(url: str, _max_bytes: int, allowed_hosts: set[str] | None):
        nonlocal url_calls
        url_calls += 1
        assert "raw.githubusercontent.com" in (allowed_hosts or set())
        assert url.startswith("https://raw.githubusercontent.com/")
        return gif_bytes, "sample.gif"

    def _fake_fetch_divoom(_d: Path, gid: str) -> bytes:
        nonlocal divoom_calls
        divoom_calls += 1
        assert gid == "4568437"
        return gif_bytes

    monkeypatch.setattr(server, "_fetch_public_media", _fake_fetch_url)
    monkeypatch.setattr(dp, "fetch_divoom_gif_bytes", _fake_fetch_divoom)

    ctrl, app = _make_client(tmp_path)
    before_ids = [it["id"] for it in ctrl.library.list()]
    before_files = set(ctrl.library.items_dir.iterdir())
    with TestClient(app) as client:
        # CSRF 403 without token
        assert client.post("/api/discover/preview", json={"divoom_id": "4568437"}).status_code == 403
        hdr = _csrf_headers(client)

        # Invalid divoom_id -> 400
        assert client.post("/api/discover/preview", headers=hdr, json={"divoom_id": "../bad"}).status_code == 400

        # Valid mocked URL -> 16x16 preview with opts, zero library write, cached on 2nd call
        good_url = "https://raw.githubusercontent.com/keschyfoo/pixel-frames/main/images/test.gif"
        r1 = client.post(
            "/api/discover/preview",
            headers=hdr,
            json={"url": good_url, "speed": 1.5, "bg": "white", "fit": "cover", "dither": True},
        )
        r2 = client.post(
            "/api/discover/preview",
            headers=hdr,
            json={"url": good_url, "speed": 2.0, "bg": "black", "fit": "contain", "dither": False},
        )
        assert r1.status_code == 200 and r2.status_code == 200
        p1, p2 = r1.json(), r2.json()
        assert p1["ok"] is True and p1["speed"] == 1.5 and p1["bg"] == "white" and p1["fit"] == "cover" and p1["dither"] is True
        assert p2["ok"] is True and p2["speed"] == 2.0 and p2["bg"] == "black" and p2["fit"] == "contain" and p2["dither"] is False
        assert len(p1["frames"]) >= 1 and all(len(fr) == 256 for fr in p1["frames"])
        assert url_calls == 1

        # Valid mocked divoom_id -> 16x16 preview, zero library write, cached on 2nd call
        d1 = client.post("/api/discover/preview", headers=hdr, json={"divoom_id": "4568437", "speed": 1.5, "bg": "black", "fit": "contain"})
        d2 = client.post("/api/discover/preview", headers=hdr, json={"divoom_id": "4568437", "speed": 2.0, "bg": "white", "fit": "cover"})
        assert d1.status_code == 200 and d2.status_code == 200
        assert len(d1.json()["frames"]) >= 1 and all(len(fr) == 256 for fr in d1.json()["frames"])
        assert divoom_calls == 1
        assert [it["id"] for it in ctrl.library.list()] == before_ids
        assert set(ctrl.library.items_dir.iterdir()) == before_files


def test_server_discover_preview_ssrf_rejects_non_allowlisted_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(server.socket, "getaddrinfo", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("no dns")))
    _ctrl, app = _make_client(tmp_path)
    with TestClient(app) as client:
        hdr = _csrf_headers(client)
        bad = client.post("/api/discover/preview", headers=hdr, json={"url": "https://evil.example.com/a.gif"})
        assert bad.status_code == 400


def test_server_discover_install_forwards_opts_replace_and_preserves_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    gif_bytes = _tiny_gif_bytes()
    monkeypatch.setattr(dp, "fetch_divoom_gif_bytes", lambda _d, _gid: gif_bytes)

    ctrl, app = _make_client(tmp_path)
    orig_add = ctrl.library.add
    seen_calls: list[dict] = []

    def _spy_add(raw, fname, source_key="", **kwargs):
        seen_calls.append({"source_key": source_key, **kwargs})
        return orig_add(raw, fname, source_key, **kwargs)

    monkeypatch.setattr(ctrl.library, "add", _spy_add)
    with TestClient(app) as client:
        hdr = _csrf_headers(client)
        r1 = client.post("/api/discover/install", headers=hdr, json={"divoom_id": "2020", "title": "Tune", "play": False})
        assert r1.status_code == 200
        item_id = r1.json()["item"]["id"]
        ctrl.library.set_playlist(item_id, False)

        r2 = client.post(
            "/api/discover/install",
            headers=hdr,
            json={"divoom_id": "2020", "title": "Tune", "play": False, "speed": 2.0, "bg": "white", "fit": "cover", "dither": True},
        )
        assert r2.status_code == 200
        j2 = r2.json()["item"]
        assert j2["id"] == item_id
        assert j2["in_playlist"] is False
        assert seen_calls[-1] == {
            "source_key": "divoom:2020",
            "replace": True,
            "speed": 2.0,
            "bg": "white",
            "fit": "cover",
            "dither": True,
        }


def test_server_discover_surprise_and_exclude_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    seen: list[list[str]] = []

    def _fake_pick(exclude_ids=None):
        exc = list(exclude_ids or [])
        seen.append(exc)
        return {"id": "pf:jellyfish", "title": "Jellyfish", "url": "https://example.com/j.gif"}

    monkeypatch.setattr(discover, "pick_random_featured", _fake_pick)
    _ctrl, app = _make_client(tmp_path)
    with TestClient(app) as client:
        r = client.get("/api/discover/surprise")
        assert r.status_code == 200
        assert r.json() == {"item": {"id": "pf:jellyfish", "title": "Jellyfish", "url": "https://example.com/j.gif"}}
        assert seen[-1] == []

        ids_25 = [f"id{i}" for i in range(25)]
        r_exc = client.get("/api/discover/surprise", params={"exclude": " , ".join(ids_25)})
        assert r_exc.status_code == 200
        assert seen[-1] == ids_25[:20]


def test_lametric_animated_pagination_sparse_and_snapshot(monkeypatch: pytest.MonkeyPatch):
    calls: list[int] = []

    def _make_page(page: int) -> dict:
        calls.append(page)
        icons = []
        base = page * 48
        # Mix animated (even) and static (odd) icons across 2 full pages + 1 short final page
        count = 48 if page < 2 else 10
        for i in range(count):
            idx = base + i
            icons.append({"id": 1000 + idx, "name": f"Icon {idx}", "type": 1 if i % 2 == 0 else 0, "category": "games"})
        return {"count_all": 500, "icons": icons}

    def _fake_http(url: str, **_kw):
        from urllib.parse import parse_qs, urlparse
        page = int(parse_qs(urlparse(url).query)["page"][0])
        return _make_page(page)

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)

    p1 = dp.search_lametric(cat="games", offset=0, limit=18, animated_only=True)
    p2 = dp.search_lametric(cat="games", offset=18, limit=18, animated_only=True)
    p3 = dp.search_lametric(cat="games", offset=36, limit=18, animated_only=True)
    ids1 = [it["id"] for it in p1["items"]]
    ids2 = [it["id"] for it in p2["items"]]
    ids3 = [it["id"] for it in p3["items"]]
    assert len(ids1) == 18 and len(ids2) == 18
    assert not (set(ids1) & set(ids2))
    assert not (set(ids2) & set(ids3))
    assert calls == [0, 1, 2]
    assert p3["total"] == len(ids1) + len(ids2) + len(ids3)

    # Snapshot isolation: mutating returned dict must not mutate cached entry
    p1["items"][0]["title"] = "MUTATED"
    p1_again = dp.search_lametric(cat="games", offset=0, limit=18, animated_only=True)
    assert p1_again["items"][0]["title"] != "MUTATED"


    # Changing limit on the same cached stream must keep constant upstream page size (48)
    dp._lametric_cache.clear()
    seen_counts: list[int] = []

    def _spy_count(url: str, **_kw):
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(url).query)
        seen_counts.append(int(qs["count"][0]))
        page = int(qs["page"][0])
        return _make_page(page)

    monkeypatch.setattr(dp, "_http_request_json", _spy_count)
    dp.search_lametric(cat="games", offset=0, limit=18, animated_only=True)
    dp.search_lametric(cat="games", offset=18, limit=60, animated_only=True)
    assert seen_counts and all(c == 48 for c in seen_counts)


def test_lametric_sparse_all_static_terminates_without_infinite_loop(monkeypatch: pytest.MonkeyPatch):
    calls: list[int] = []

    def _fake_http(url: str, **_kw):
        from urllib.parse import parse_qs, urlparse
        calls.append(int(parse_qs(urlparse(url).query)["page"][0]))
        return {"count_all": 999, "icons": [{"id": 5000 + i, "name": f"Static {i}", "type": 0} for i in range(48)]}

    monkeypatch.setattr(dp, "_http_request_json", _fake_http)
    res = dp.search_lametric(cat="Popular", offset=0, limit=18, animated_only=True)
    assert res["offline"] is False
    assert res["items"] == []
    assert res["total"] == 0
    assert len(calls) == dp.LAMETRIC_MAX_FETCHES_PER_CALL
