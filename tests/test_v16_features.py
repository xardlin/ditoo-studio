"""Comprehensive deterministic tests for Ditoo Studio v1.6 features."""
from __future__ import annotations

import asyncio
import importlib.util
import re
import sys
import time
from datetime import date
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image
from starlette.testclient import TestClient

STUDIO_DIR = Path(__file__).resolve().parent.parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import ble_manager  # noqa: E402
import media_import  # noqa: E402
import now_playing  # noqa: E402
import protocol  # noqa: E402
import scenes  # noqa: E402
import server  # noqa: E402
import themes  # noqa: E402
from weather_text import StudioSettings  # noqa: E402


def _make_png_bytes(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_gif_bytes(colors: list[tuple[int, int, int]], size: tuple[int, int] = (24, 24), duration: int = 120) -> bytes:
    imgs = [Image.new("RGB", size, c) for c in colors]
    buf = BytesIO()
    imgs[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=imgs[1:],
        duration=duration,
        loop=0,
    )
    return buf.getvalue()


def _make_gradient_png_bytes(size: int = 128) -> bytes:
    img = Image.new("RGB", (size, size))
    px = img.load()
    assert px is not None
    for y in range(size):
        for x in range(size):
            px[x, y] = ((x * 2) % 256, (y * 2) % 256, ((x + y) * 2) % 256)
    return _make_png_bytes(img)


# ---------------------------------------------------------------------------
# 1. BLE wake-from-sleep (ble_manager.py)
# ---------------------------------------------------------------------------


def test_ble_trigger_reconnect_wakes_backoff_fast():
    async def _run() -> float:
        mgr = ble_manager.DitooBleManager()
        discover_calls = 0
        second_called = asyncio.Event()

        async def _fake_discover():
            nonlocal discover_calls
            discover_calls += 1
            if discover_calls >= 2:
                second_called.set()
            return None

        mgr._discover = _fake_discover  # type: ignore[method-assign]
        orig_wait_stop = mgr._wait_stop

        async def _forced_long_wait(_seconds: float) -> None:
            await orig_wait_stop(15.0)

        mgr._wait_stop = _forced_long_wait  # type: ignore[method-assign]
        mgr.start()
        try:
            await asyncio.sleep(0.05)
            assert discover_calls == 1
            t0 = time.monotonic()
            await mgr.trigger_reconnect()
            await asyncio.wait_for(second_called.wait(), timeout=1.0)
            elapsed = time.monotonic() - t0
            assert discover_calls >= 2
            assert mgr.status.reconnect_attempts == 0 or discover_calls >= 2
            return elapsed
        finally:
            await mgr.stop()

    elapsed = asyncio.run(_run())
    assert elapsed < 1.0, f"Expected wake in <1.0s, took {elapsed:.3f}s"


def test_ble_reconnect_during_discover_not_lost_on_disconnect_clear():
    async def _run() -> None:
        mgr = ble_manager.DitooBleManager()
        in_discover = asyncio.Event()
        release_discover = asyncio.Event()
        rediscovered = asyncio.Event()
        calls = 0

        class _FakeDev:
            name = "DitooPro-Light"
            address = "AA:BB:CC:DD:EE:01"

        class _FakeClient:
            def __init__(self, _dev, disconnected_callback=None, timeout=15.0):
                self.is_connected = False

            async def connect(self):
                self.is_connected = True

            async def start_notify(self, _uuid, _cb):
                pass

            async def stop_notify(self, _uuid):
                pass

            async def disconnect(self):
                self.is_connected = False

        async def _fake_discover():
            nonlocal calls
            calls += 1
            if calls == 1:
                in_discover.set()
                await release_discover.wait()
                return _FakeDev()
            rediscovered.set()
            await asyncio.sleep(0.5)
            return None

        async def _fake_prime(_client):
            return True

        async def _fake_fw():
            return "1234"

        async def _fake_send_locked(_op, _payload, timeout=4.0):
            return True

        mgr._discover = _fake_discover  # type: ignore[method-assign]
        mgr._prime = _fake_prime  # type: ignore[method-assign]
        mgr._query_firmware_locked = _fake_fw  # type: ignore[method-assign]
        mgr._send_locked = _fake_send_locked  # type: ignore[method-assign]

        with patch.object(ble_manager, "BleakClient", _FakeClient):
            mgr.start()
            try:
                await asyncio.wait_for(in_discover.wait(), timeout=1.0)
                # Request reconnect while first discovery is still in flight
                await mgr.trigger_reconnect()
                assert mgr._reconnect_gen == 1
                release_discover.set()
                # Because _reconnect_gen changed, _supervise must NOT block on _disconnect_event.wait()
                await asyncio.wait_for(rediscovered.wait(), timeout=1.0)
                assert calls >= 2
            finally:
                await mgr.stop()

    asyncio.run(_run())


def test_ble_stop_handles_supervisor_exception():
    async def _run() -> None:
        mgr = ble_manager.DitooBleManager()

        async def _boom():
            await asyncio.sleep(0.01)
            raise RuntimeError("unexpected supervisor boom")

        mgr._supervisor_task = asyncio.create_task(_boom())
        await asyncio.sleep(0.05)
        await mgr.stop()
        assert mgr.status.state == "disconnected"
        assert mgr.status.message == "Остановлено"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 2. Media preview & pixel-art dithering (media_import.py)
# ---------------------------------------------------------------------------


def test_parse_bg_color_cases():
    assert media_import.parse_bg_color("black") == (0, 0, 0)
    assert media_import.parse_bg_color("WHITE") == (255, 255, 255)
    assert media_import.parse_bg_color("#ff80bd") == (255, 128, 189)
    assert media_import.parse_bg_color("#0A1B2C") == (10, 27, 44)
    assert media_import.parse_bg_color((10, 20, 30)) == (10, 20, 30)
    assert media_import.parse_bg_color((-5, 128, 999)) == (0, 128, 255)
    # Invalid inputs fall back to black
    assert media_import.parse_bg_color("invalid") == (0, 0, 0)
    assert media_import.parse_bg_color("#12345") == (0, 0, 0)
    assert media_import.parse_bg_color((1, 2)) == (0, 0, 0)
    assert media_import.parse_bg_color("blue") == (0, 0, 0)
    # Booleans are rejected (bool is subclass of int in Python)
    assert media_import.parse_bg_color((True, False, True)) == (0, 0, 0)  # type: ignore[arg-type]
    assert media_import.parse_bg_color((True, 100, 100)) == (0, 0, 0)  # type: ignore[arg-type]


def test_convert_upload_speed_bg_fit_and_dither():
    # Speed scaling & clamping on animated GIF
    gif = _make_gif_bytes([(255, 0, 0), (0, 255, 0)], duration=200)
    f_normal = media_import.convert_upload_to_frames(gif, "t.gif", speed=1.0)
    f_fast = media_import.convert_upload_to_frames(gif, "t.gif", speed=2.0)
    f_slow = media_import.convert_upload_to_frames(gif, "t.gif", speed=0.5)
    f_clamp_hi = media_import.convert_upload_to_frames(gif, "t.gif", speed=5.0)
    f_clamp_lo = media_import.convert_upload_to_frames(gif, "t.gif", speed=0.1)
    assert f_normal[0][1] == 200
    assert f_fast[0][1] == 100
    assert f_slow[0][1] == 400
    assert f_clamp_hi[0][1] == 100
    assert f_clamp_lo[0][1] == 400

    # Background white vs black for transparent PNG with centered opaque red dot
    dot = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    dot.putpixel((8, 8), (255, 0, 0, 255))
    dot_bytes = _make_png_bytes(dot)
    # Make a wide transparent-padded image so contain shows bg bars
    wide = Image.new("RGBA", (32, 16), (0, 0, 0, 0))
    wide.paste(Image.new("RGBA", (8, 16), (255, 0, 0, 255)), (12, 0))
    _make_png_bytes(wide)
    # Put opaque corners so union bbox spans full 32x16
    wide2 = Image.new("RGBA", (32, 16), (0, 0, 0, 0))
    wide2.putpixel((0, 0), (0, 0, 255, 255))
    wide2.putpixel((31, 15), (0, 0, 255, 255))
    wide2.paste(Image.new("RGBA", (10, 16), (255, 0, 0, 255)), (11, 0))
    w2_bytes = _make_png_bytes(wide2)
    rgb_black = media_import.convert_upload_to_frames(w2_bytes, "w.png", bg="black", fit="contain")[0][0]
    rgb_white = media_import.convert_upload_to_frames(w2_bytes, "w.png", bg="white", fit="contain")[0][0]
    # Top row in contain-padded 32x16 -> 16x16 is background
    assert rgb_black[0:3] == b"\x00\x00\x00"
    assert rgb_white[0:3] == b"\xff\xff\xff"
    # Sanity check dot_bytes works with white bg
    dot_white = media_import.convert_upload_to_frames(dot_bytes, "d.png", bg="white")[0][0]
    assert len(dot_white) == 768

    # Fit contain vs cover pixel check on 40x16 green-bar-left/red-center/green-bar-right image
    banner = Image.new("RGB", (40, 16), (0, 255, 0))
    banner.paste(Image.new("RGB", (16, 16), (255, 0, 0)), (12, 0))
    banner_bytes = _make_png_bytes(banner)
    f_contain = media_import.convert_upload_to_frames(banner_bytes, "b.png", bg="white", fit="contain")[0][0]
    f_cover = media_import.convert_upload_to_frames(banner_bytes, "b.png", bg="white", fit="cover")[0][0]
    # Contain pads top/bottom with white bg
    assert f_contain[0:3] == b"\xff\xff\xff"
    # Cover center-crops the middle 16x16 red square edge-to-edge
    assert f_cover[0:3] == b"\xff\x00\x00"
    assert f_cover[-3:] == b"\xff\x00\x00"

    # Dither mode produces <= 32 unique colors on a smooth gradient photo
    grad_bytes = _make_gradient_png_bytes(128)
    f_dither = media_import.convert_upload_to_frames(grad_bytes, "g.png", dither=True)[0][0]
    uniq = {f_dither[i:i + 3] for i in range(0, len(f_dither), 3)}
    assert 1 < len(uniq) <= 32


def test_preview_upload_to_16x16_schema_and_no_disk_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    gif = _make_gif_bytes([(255, 100, 180), (120, 220, 255)], duration=160)
    res = media_import.preview_upload_to_16x16(
        gif,
        filename="my_cute.gif",
        speed=2.0,
        bg="#112233",
        fit="cover",
        dither=True,
    )
    expected_keys = {
        "ok", "name", "frames", "delays_ms", "frame_count",
        "original_frame_count", "byte_size", "max_bytes", "avg_ms",
        "speed", "bg", "fit", "dither",
    }
    assert set(res.keys()) == expected_keys
    assert res["ok"] is True
    assert res["name"] == "my_cute"
    assert res["frame_count"] == 2
    assert res["original_frame_count"] == 2
    assert len(res["frames"]) == 2
    assert all(len(fr) == 256 for fr in res["frames"])
    assert res["delays_ms"] == [80, 80]
    assert res["avg_ms"] == 80
    assert 0 < res["byte_size"] <= media_import.MAX_BLE_ANIM_BYTES
    assert res["max_bytes"] == media_import.MAX_BLE_ANIM_BYTES
    assert res["speed"] == 2.0
    assert res["bg"] == "#112233"
    assert res["fit"] == "cover"
    assert res["dither"] is True
    assert list(tmp_path.iterdir()) == []


def test_media_library_add_forwards_options_and_dedupes(tmp_path: Path):
    lib = media_import.MediaLibrary(tmp_path)
    gif = _make_gif_bytes([(255, 0, 0), (0, 0, 255)], duration=200)
    captured: list[dict] = []
    orig = media_import.convert_upload_to_frames

    def _spy(raw, filename="upload.gif", **kwargs):
        captured.append(kwargs)
        return orig(raw, filename, **kwargs)

    with patch.object(media_import, "convert_upload_to_frames", side_effect=_spy):
        e1 = lib.add(
            gif, "anim.gif", source_key="src:abc",
            speed=2.0, bg="white", fit="cover", dither=True,
        )
        e2 = lib.add(
            gif, "anim2.gif", source_key="src:abc",
            speed=0.5, bg="black", fit="contain", dither=False,
        )
    assert e1["id"] == e2["id"]
    assert e1["delays_ms"] == [100, 100]
    assert len(captured) == 1
    assert captured[0] == {"speed": 2.0, "bg": "white", "fit": "cover", "dither": True}


# ---------------------------------------------------------------------------
# 3. Scenes & Personal Dates (scenes.py)
# ---------------------------------------------------------------------------


def test_resolve_time_slot_wrap_around_and_custom_order():
    s = StudioSettings(morning_start=7, day_start=10, evening_start=19, night_start=23)
    for h in (23, 0, 1, 2, 3, 4, 5, 6):
        assert scenes.resolve_time_slot(s, hour=h) == "night", f"hour={h}"
    for h in (7, 8, 9):
        assert scenes.resolve_time_slot(s, hour=h) == "morning", f"hour={h}"
    for h in range(10, 19):
        assert scenes.resolve_time_slot(s, hour=h) == "day", f"hour={h}"
    for h in range(19, 23):
        assert scenes.resolve_time_slot(s, hour=h) == "evening", f"hour={h}"

    # Unusual custom wrap order: evening wraps past midnight, morning starts at 5
    custom = StudioSettings(morning_start=5, day_start=12, evening_start=22, night_start=2)
    assert scenes.resolve_time_slot(custom, hour=22) == "evening"
    assert scenes.resolve_time_slot(custom, hour=1) == "evening"
    assert scenes.resolve_time_slot(custom, hour=2) == "night"
    assert scenes.resolve_time_slot(custom, hour=4) == "night"
    assert scenes.resolve_time_slot(custom, hour=5) == "morning"
    assert scenes.resolve_time_slot(custom, hour=12) == "day"


def test_special_dates_store_builtins_validation_override_delete(tmp_path: Path):
    for b in scenes.BUILTIN_DATES:
        assert b["theme_id"] in themes.THEMES, f"Builtin {b['id']} invalid theme {b['theme_id']}"

    store = scenes.SpecialDatesStore(tmp_path)
    assert len(store.list_all()) == len(scenes.BUILTIN_DATES)

    # Strict MM-DD validation
    for bad in ("02-31", "02-30", "13-01", "00-10", "1-1", "2026-03-08", "ab-cd", ""):
        with pytest.raises(ValueError):
            store.add(bad, "Тест")

    # Leap-day 02-29 is accepted
    leap = store.add("02-29", "Високосный день", theme_id="hearts", greeting="Ура!")
    assert leap["mmdd"] == "02-29" and leap["builtin"] is False

    # Empty title rejected
    with pytest.raises(ValueError):
        store.add("04-12", "   ")

    # Builtin refuses delete
    assert store.delete("builtin_03_08") is False
    assert store.delete("nonexistent_id") is False

    # Custom date overrides builtin for get_for_today
    builtin_today = store.get_for_today(date(2026, 3, 8))
    assert builtin_today is not None and builtin_today["builtin"] is True
    custom = store.add("03-08", "Мой праздник", theme_id="sakura", greeting="С праздником!")
    override = store.get_for_today(date(2026, 3, 8))
    assert override is not None and override["id"] == custom["id"] and override["builtin"] is False

    # Delete removes custom and restores builtin
    assert store.delete(custom["id"]) is True
    restored = store.get_for_today(date(2026, 3, 8))
    assert restored is not None and restored["builtin"] is True

    # Persists across reload
    reloaded = scenes.SpecialDatesStore(tmp_path)
    ids = {d["id"] for d in reloaded.list_all()}
    assert leap["id"] in ids and custom["id"] not in ids


def test_pick_warm_theme_of_day_deterministic_and_valid():
    all_ids = list(themes.THEMES.keys())
    d1 = date(2026, 5, 10)
    d2 = date(2026, 5, 11)
    pick1a = scenes.pick_warm_theme_of_day(all_ids, today=d1)
    pick1b = scenes.pick_warm_theme_of_day(all_ids, today=d1)
    pick2 = scenes.pick_warm_theme_of_day(all_ids, today=d2)
    assert pick1a == pick1b
    assert pick1a in themes.THEMES
    assert pick2 in themes.THEMES
    assert scenes.pick_warm_theme_of_day([], today=d1) == ""
    assert scenes.pick_warm_theme_of_day(["custom_only"], today=d1) == "custom_only"


# ---------------------------------------------------------------------------
# 4. Now Playing (now_playing.py)
# ---------------------------------------------------------------------------


def test_render_now_playing_frames_variants_and_budget():
    cover = bytes([200, 100, 180]) * 256
    cases = [
        ("cover+text", now_playing.NowPlayingTrack("Song", "Artist", "app", True, cover, "k1"), True, True),
        ("cover-only", now_playing.NowPlayingTrack("Song", "Artist", "app", True, cover, "k2"), True, False),
        ("text-only", now_playing.NowPlayingTrack("Very Long Title Name Here", "Artist", "app", True, None, "k3"), False, True),
        ("empty-fallback", now_playing.NowPlayingTrack("", "", "app", True, None, "k4"), True, True),
    ]
    for label, track, show_cover, scroll_text in cases:
        frames = now_playing.render_now_playing_frames(track, show_cover=show_cover, scroll_text=scroll_text)
        assert len(frames) >= 1, label
        for rgb, ms in frames:
            assert len(rgb) == 768, label
            assert ms >= 40, label
        encoded = protocol.encode_animation_frames(frames)
        assert len(encoded) <= now_playing.MAX_BLE_ANIM_BYTES, f"{label}: {len(encoded)}"
        if label == "cover-only":
            assert len(frames) == 1 and frames[0][0] == cover
        if label == "empty-fallback":
            assert len(frames) == 1


def test_now_playing_monitor_status_dict_shape():
    mon = now_playing.NowPlayingMonitor()
    expected_keys = {
        "available", "enabled", "active", "status",
        "title", "artist", "source", "has_cover", "track_key",
    }
    cover = bytes([10, 20, 30]) * 256
    track = now_playing.NowPlayingTrack("Track", "Artist", "Spotify", True, cover, "Spotify|Artist|Track")
    with patch.object(now_playing, "WINRT_AVAILABLE", True):
        assert mon.status_dict(False, False, None)["status"] == "disabled"
        d_play = mon.status_dict(True, True, track)
        assert set(d_play.keys()) == expected_keys
        assert d_play["available"] is True
        assert d_play["status"] == "playing"
        assert d_play["title"] == "Track"
        assert d_play["artist"] == "Artist"
        assert d_play["source"] == "Spotify"
        assert d_play["has_cover"] is True
        assert d_play["track_key"] == "Spotify|Artist|Track"
        paused = now_playing.NowPlayingTrack("Track", "Artist", "Spotify", False, None, "k")
        d_pause = mon.status_dict(True, False, paused)
        assert d_pause["status"] == "paused" and d_pause["has_cover"] is False
        assert mon.status_dict(True, False, None)["status"] == "idle"
    with patch.object(now_playing, "WINRT_AVAILABLE", False):
        d_unavail = mon.status_dict(True, False, None)
        assert d_unavail["available"] is False and d_unavail["status"] == "unavailable"


# ---------------------------------------------------------------------------
# 5. Server v1.6 API, CSRF & Arbitration (server.py)
# ---------------------------------------------------------------------------


def _make_client(tmp_path: Path):
    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=False)
    app = server.create_app(ctrl)
    return ctrl, app


def _csrf_headers(client: TestClient) -> dict[str, str]:
    html = client.get("/").text
    tok = html.split('name="ditoo-csrf" content="')[1].split('"')[0]
    return {"X-Ditoo-Token": tok}


def test_server_status_and_csrf_enforcement(tmp_path: Path):
    ctrl, app = _make_client(tmp_path)
    with TestClient(app) as client:
        st = client.get("/api/status")
        assert st.status_code == 200
        data = st.json()
        assert data["time_slot"] in scenes.TIME_SLOTS
        assert "now_playing" in data and "status" in data["now_playing"]
        assert "special_today" in data
        settings = data["settings"]
        assert settings["onboarding_done"] is False
        assert settings["auto_scenes"] is False
        assert settings["now_playing_enabled"] is False
        assert settings["special_dates_enabled"] is True
        assert settings["morning_start"] == 7
        assert settings["night_start"] == 23

        gif = _make_gif_bytes([(255, 0, 128)], duration=120)
        # All new mutating endpoints must reject missing X-Ditoo-Token with 403
        assert client.post("/api/media/preview", files={"file": ("a.gif", gif, "image/gif")}).status_code == 403
        assert client.post("/api/themes/favorites_mix", json={}).status_code == 403
        assert client.post("/api/onboarding/complete", json={}).status_code == 403
        assert client.post("/api/dates", json={"mmdd": "04-01", "title": "День смеха"}).status_code == 403
        assert client.post("/api/dates/warm_today", json={}).status_code == 403
        assert client.delete("/api/dates/builtin_03_08").status_code == 403
        assert client.post("/api/now_playing/toggle", json={"enabled": True}).status_code == 403
        assert ctrl.settings.onboarding_done is False


def test_server_v16_endpoints_happy_and_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    autostart_state = {"val": False}
    monkeypatch.setattr(server, "_set_autostart", lambda en: autostart_state.__setitem__("val", bool(en)) or bool(en))
    monkeypatch.setattr(server, "_autostart_enabled", lambda: autostart_state["val"])

    ctrl, app = _make_client(tmp_path)
    with TestClient(app) as client:
        hdr = _csrf_headers(client)

        # Preview happy path + validation
        gif = _make_gif_bytes([(255, 80, 160), (80, 220, 255)], duration=200)
        rp = client.post(
            "/api/media/preview",
            headers=hdr,
            files={"file": ("cute.gif", gif, "image/gif")},
            data={"speed": "2.0", "bg": "white", "fit": "cover", "dither": "true"},
        )
        assert rp.status_code == 200
        pj = rp.json()
        assert pj["ok"] is True and pj["frame_count"] == 2 and pj["bg"] == "white" and pj["fit"] == "cover" and pj["dither"] is True
        assert pj["delays_ms"] == [100, 100]

        rp_bad_speed = client.post(
            "/api/media/preview",
            headers=hdr,
            files={"file": ("cute.gif", gif, "image/gif")},
            data={"speed": "not_a_number"},
        )
        assert rp_bad_speed.status_code == 400
        rp_bad_bg = client.post(
            "/api/media/preview",
            headers=hdr,
            files={"file": ("cute.gif", gif, "image/gif")},
            data={"bg": "purple"},
        )
        assert rp_bad_bg.status_code == 400
        rp_bad_fit = client.post(
            "/api/media/preview",
            headers=hdr,
            files={"file": ("cute.gif", gif, "image/gif")},
            data={"fit": "stretch"},
        )
        assert rp_bad_fit.status_code == 400
        rp_missing_file = client.post("/api/media/preview", headers=hdr)
        assert rp_missing_file.status_code == 400

        # Favorites mix: empty fallback vs explicit favorites
        rmix_empty = client.post("/api/themes/favorites_mix", headers=hdr, json={})
        assert rmix_empty.status_code == 200
        assert rmix_empty.json()["used_favorites"] is False
        assert rmix_empty.json()["active_id"] in themes.THEMES

        ctrl.settings.favorite_themes = ["sakura", "cat"]
        rmix_fav = client.post("/api/themes/favorites_mix", headers=hdr, json={})
        assert rmix_fav.status_code == 200
        assert rmix_fav.json()["used_favorites"] is True
        assert rmix_fav.json()["active_id"] in ("sakura", "cat")

        # Onboarding complete
        rob = client.post("/api/onboarding/complete", headers=hdr, json={"autostart": True})
        assert rob.status_code == 200
        assert rob.json() == {"ok": True, "onboarding_done": True, "autostart": True}
        assert ctrl.settings.onboarding_done is True

        # Dates CRUD + builtin delete 404 + invalid MM-DD 400 + warm_today
        rd_list = client.get("/api/dates")
        assert rd_list.status_code == 200
        assert rd_list.json()["warm_theme_id"] in themes.THEMES

        assert client.post("/api/dates", headers=hdr, json={"mmdd": "02-31", "title": "Bad"}).status_code == 400
        assert client.delete("/api/dates/builtin_03_08", headers=hdr).status_code == 404

        rd_add = client.post(
            "/api/dates",
            headers=hdr,
            json={"mmdd": "09-15", "title": "Годовщина", "theme_id": "hearts", "greeting": "С днём!"},
        )
        assert rd_add.status_code == 200
        new_id = rd_add.json()["date"]["id"]
        assert client.delete(f"/api/dates/{new_id}", headers=hdr).status_code == 200
        assert client.delete(f"/api/dates/{new_id}", headers=hdr).status_code == 404

        rwarm = client.post("/api/dates/warm_today", headers=hdr, json={})
        assert rwarm.status_code == 200
        assert rwarm.json()["theme_id"] in themes.THEMES

        # Settings clamping & validation
        rset = client.post(
            "/api/settings",
            headers=hdr,
            json={
                "auto_scenes": True,
                "morning_start": -5,
                "night_start": 99,
                "morning_mode": "clock",
                "evening_theme_id": "fireplace",
                "day_brightness": 200,
                "night_brightness": 0,
            },
        )
        assert rset.status_code == 200
        sj = rset.json()["settings"]
        assert sj["auto_scenes"] is True
        assert sj["morning_start"] == 0
        assert sj["night_start"] == 23
        assert sj["day_brightness"] == 100
        assert sj["night_brightness"] == 5

        assert client.post("/api/settings", headers=hdr, json={"morning_mode": "bogus"}).status_code == 400
        assert client.post("/api/settings", headers=hdr, json={"morning_theme_id": "no_such_theme"}).status_code == 400
        assert client.post("/api/settings", headers=hdr, json={"morning_start": "abc"}).status_code == 400

        # Now Playing GET + toggle
        rnp_get = client.get("/api/now_playing")
        assert rnp_get.status_code == 200
        rnp_on = client.post(
            "/api/now_playing/toggle",
            headers=hdr,
            json={"enabled": True, "show_cover": False, "scroll_text": True},
        )
        assert rnp_on.status_code == 200
        assert rnp_on.json()["settings"]["now_playing_enabled"] is True
        assert rnp_on.json()["settings"]["now_playing_show_cover"] is False
        assert rnp_on.json()["settings"]["now_playing_scroll_text"] is True


def test_now_playing_arbitration(tmp_path: Path):
    ctrl, app = _make_client(tmp_path)
    sent_anims = 0
    sent_stills = 0

    class _FakeBle:
        connected = True

        async def send_animation(self, _anim: bytes) -> bool:
            nonlocal sent_anims
            sent_anims += 1
            return True

        async def send_still(self, _rgb: bytes) -> bool:
            nonlocal sent_stills
            sent_stills += 1
            return True

        async def send_command(self, _op: int, _payload: bytes) -> bool:
            return True

    ctrl.ble = _FakeBle()  # type: ignore[assignment]
    ctrl.settings.now_playing_enabled = True

    track1 = now_playing.NowPlayingTrack("Song1", "Artist1", "app", True, None, "app|Artist1|Song1")
    track1_paused = now_playing.NowPlayingTrack("Song1", "Artist1", "app", False, None, "app|Artist1|Song1")
    track2 = now_playing.NowPlayingTrack("Song2", "Artist2", "app", True, None, "app|Artist2|Song2")
    polled: dict[str, object] = {"track": track1}

    async def _fake_poll():
        return polled["track"]

    ctrl.now_playing.poll = _fake_poll  # type: ignore[method-assign]

    async def _run() -> None:
        with patch.object(now_playing, "WINRT_AVAILABLE", True):
            # 1. Respects active_mode == "off"
            ctrl.settings.active_mode = "off"
            await ctrl._tick_now_playing()
            assert ctrl._np_active is False
            assert sent_anims == 0 and sent_stills == 0

            # 2. Activates over theme without overwriting active_mode
            ctrl.settings.active_mode = "theme"
            ctrl.settings.active_id = "cat"
            await ctrl._tick_now_playing()
            assert ctrl._np_active is True
            assert ctrl._np_saved_mode == "theme"
            assert ctrl._np_saved_id == "cat"
            assert ctrl.settings.active_mode == "theme"
            assert sent_anims + sent_stills == 1

            # 3. Manual switch suppresses current track
            await ctrl.apply_theme("sakura")
            assert ctrl._np_active is False
            assert ctrl._np_suppressed_key == track1.track_key
            count_after_manual = sent_anims + sent_stills
            await ctrl._tick_now_playing()
            assert ctrl._np_active is False
            assert sent_anims + sent_stills == count_after_manual

            # 4. New track takes over again
            polled["track"] = track2
            await ctrl._tick_now_playing()
            assert ctrl._np_active is True
            assert ctrl._np_last_key == track2.track_key
            assert ctrl._np_saved_id == "sakura"

            # 5. Restores saved mode after 20s pause
            polled["track"] = track1_paused
            t_pause = 1000.0
            with patch.object(server.time, "time", return_value=t_pause):
                await ctrl._tick_now_playing()
                assert ctrl._np_active is True
                assert ctrl._np_paused_at == t_pause
            with patch.object(server.time, "time", return_value=t_pause + 19.0):
                await ctrl._tick_now_playing()
                assert ctrl._np_active is True
            count_before_restore = sent_anims + sent_stills
            with patch.object(server.time, "time", return_value=t_pause + 20.5):
                await ctrl._tick_now_playing()
                assert ctrl._np_active is False
                assert ctrl.settings.active_mode == "theme"
                assert ctrl.settings.active_id == "sakura"
                assert sent_anims + sent_stills > count_before_restore

    asyncio.run(_run())

    # 6. Turning toggle off while active restores saved mode via API
    ctrl.settings.now_playing_enabled = True
    ctrl._np_active = True
    ctrl._np_saved_mode = "theme"
    ctrl._np_saved_id = "hearts"
    ctrl._np_last_key = track2.track_key
    ctrl._np_track = track2
    with TestClient(app) as client:
        hdr = _csrf_headers(client)
        with patch.object(now_playing, "WINRT_AVAILABLE", True):
            r = client.post("/api/now_playing/toggle", headers=hdr, json={"enabled": False})
    assert r.status_code == 200
    assert ctrl._np_active is False
    assert ctrl.settings.active_mode == "theme"
    assert ctrl.settings.active_id == "hearts"


# ---------------------------------------------------------------------------
# 6. Packaging, Desktop & Static sanity checks
# ---------------------------------------------------------------------------


def test_publish_release_update_files_and_requirements():
    pub_path = STUDIO_DIR / "tools" / "publish_ditoo_release.py"
    spec = importlib.util.spec_from_file_location("publish_ditoo_release", pub_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    update_files = mod.UPDATE_FILES
    assert "scenes.py" in update_files
    assert "now_playing.py" in update_files
    for rel in update_files:
        assert (STUDIO_DIR / rel).exists(), f"Missing UPDATE_FILES entry: {rel}"

    reqs = (STUDIO_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert "winrt-Windows.Media.Control" in reqs
    assert "winrt-Windows.Storage.Streams" in reqs
    assert "winrt-Windows.UI.Notifications" in reqs
    assert "winrt-Windows.UI.Notifications.Management" in reqs
    assert "winrt-Windows.ApplicationModel" in reqs
    build_src = (STUDIO_DIR / "tools" / "build_ditoo_desktop.py").read_text(encoding="utf-8")
    for mod in (
        "winrt.windows.ui.notifications",
        "winrt.windows.ui.notifications.management",
        "winrt.windows.applicationmodel",
    ):
        assert mod in build_src


def test_desktop_program_cs_static_sanity():
    cs = (STUDIO_DIR / "desktop" / "Program.cs").read_text(encoding="utf-8")
    assert "PowerModeChanged" in cs
    assert "tray_hint_shown" in cs
    assert "favorites_mix" in cs
    m = re.search(r"Substring\(\s*0\s*,\s*(\d+)\s*\)", cs)
    assert m is not None and int(m.group(1)) <= 63
    assert "Substring(0, 62)" in cs
    assert "Dispose(" in cs
    assert "PowerModeChanged -=" in cs


def test_static_css_and_html_sanity():
    css = (STUDIO_DIR / "static" / "style.css").read_text(encoding="utf-8")
    assert "color-scheme: dark" in css

    html = (STUDIO_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="mediaPreviewDialog"' in html
    assert 'id="onboardingDialog"' in html

    class _IdCollector(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.ids: list[str] = []

        def handle_starttag(self, _tag: str, attrs: list[tuple[str, str | None]]) -> None:
            for k, v in attrs:
                if k == "id" and v is not None:
                    self.ids.append(v)

    parser = _IdCollector()
    parser.feed(html)
    dups = sorted({i for i in parser.ids if parser.ids.count(i) > 1})
    assert dups == [], f"Duplicate HTML IDs: {dups}"


def test_gif_sampling_preserves_total_duration_and_no_double_scale():
    # 68 frames x 30 ms = 2040 ms (matches Google Noto "Grin" 512.gif)
    frames_in = [(i * 3 % 255, 200, 50) for i in range(68)]
    gif = _make_gif_bytes(frames_in, duration=30)
    sampled = media_import.convert_upload_to_frames(gif, "grin.gif", speed=1.0)
    assert len(sampled) == media_import.MAX_FRAMES
    total_ms = sum(d for _, d in sampled)
    assert 1950 <= total_ms <= 2150, f"Expected ~2040ms, got {total_ms}ms"
    assert all(d >= 40 for _, d in sampled)
    assert total_ms / len(sampled) >= 95

    # Budget reduction from 20 -> 10 frames must preserve total duration (no double scaling)
    reduced = media_import._accumulate_sampled_frames(sampled, 10)
    assert len(reduced) == 10
    assert abs(sum(d for _, d in reduced) - total_ms) <= 10


def test_ble_animation_retry_demotes_wwr_with_cooldown(monkeypatch: pytest.MonkeyPatch):
    import ble_manager

    class _FakeClient:
        is_connected = True

    async def _run():
        mgr = ble_manager.DitooBleManager()
        mgr._client = _FakeClient()
        mgr.status.state = "connected"
        mgr._use_wwr = True
        mgr._can_write_resp = True
        sleeps: list[float] = []
        wwr_modes: list[bool] = []

        async def _fake_sleep(dt: float):
            sleeps.append(dt)

        async def _fake_send(op: int, payload: bytes, timeout: float = 4.0) -> bool:
            wwr_modes.append(mgr._use_wwr)
            # Fail first attempt at packet 1 (sub=1), succeed on retry with response=True
            if op == protocol.OP_ANIMATION and payload[:1] == b"\x01" and len(wwr_modes) == 2:
                return False
            return True

        monkeypatch.setattr(ble_manager.asyncio, "sleep", _fake_sleep)
        monkeypatch.setattr(mgr, "_send_locked", _fake_send)
        anim = protocol.encode_frame_rgb(bytes([20, 40, 60]) * 256, 100)
        ok = await mgr.send_animation(anim, inter_packet_delay=0.05)
        assert ok is True
        assert mgr._use_wwr is False
        assert 0.2 in sleeps
        assert wwr_modes == [True, True, False]

    asyncio.run(_run())


def test_apply_media_rollback_on_connected_ble_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    class _FakeClient:
        is_connected = True

    ctrl, _ = _make_client(tmp_path)
    gif = _make_gif_bytes([(255, 80, 140), (80, 200, 255)], duration=120)
    entry = ctrl.library.add(gif, "test_anim.gif")
    ctrl.settings.active_mode = "theme"
    ctrl.settings.active_id = "sakura"
    ctrl.ble._client = _FakeClient()
    ctrl.ble.status.state = "connected"

    async def _fail_anim(_anim: bytes, inter_packet_delay: float = 0.05) -> bool:
        ctrl.ble._last_anim_ok = False
        ctrl.ble._last_anim_superseded = False
        return False

    monkeypatch.setattr(ctrl.ble, "send_animation", _fail_anim)
    sent = asyncio.run(ctrl.apply_media(entry["id"]))
    assert sent is False
    assert ctrl.settings.active_mode == "theme"
    assert ctrl.settings.active_id == "sakura"
    assert ctrl.current_delay_ms == max(40, int(entry["avg_ms"]))


def test_media_library_add_replace_preserves_id_and_playlist(tmp_path: Path):
    lib = media_import.MediaLibrary(tmp_path)
    gif = _make_gif_bytes([(255, 0, 0), (0, 255, 0)], duration=200)
    gif_new = _make_gif_bytes([(0, 0, 255), (255, 255, 0)], duration=200)
    e1 = lib.add(gif, "orig.gif", source_key="divoom:777", speed=1.0)
    eid = e1["id"]
    lib.set_playlist(eid, False)
    d16_path = lib.items_dir / f"{eid}.d16"
    prev_path = lib.items_dir / f"{eid}.preview.json"
    orig_d16 = d16_path.read_bytes()
    orig_prev = prev_path.read_text(encoding="utf-8")

    # replace=False returns cached entry unchanged
    e_cached = lib.add(gif_new, "ignored.gif", source_key="divoom:777", speed=2.0, replace=False)
    assert e_cached["id"] == eid
    assert e_cached["in_playlist"] is False
    assert e_cached["delays_ms"] == [200, 200]
    assert d16_path.read_bytes() == orig_d16
    assert prev_path.read_text(encoding="utf-8") == orig_prev

    # replace=True updates .d16 and .preview.json atomically preserving id & in_playlist
    e_rep = lib.add(gif_new, "updated.gif", source_key="divoom:777", speed=2.0, replace=True)
    assert e_rep["id"] == eid
    assert e_rep["in_playlist"] is False
    assert e_rep["name"] == "updated"
    assert e_rep["delays_ms"] == [100, 100]
    assert d16_path.read_bytes() != orig_d16
    assert prev_path.read_text(encoding="utf-8") != orig_prev
    assert not list(lib.items_dir.glob("*.tmp"))

    # Empty or unmatched source_key with replace=True creates a new item
    e_empty = lib.add(gif, "new_empty.gif", source_key="", replace=True)
    e_unmatched = lib.add(gif, "new_other.gif", source_key="divoom:888", replace=True)
    assert len({eid, e_empty["id"], e_unmatched["id"]}) == 3


def test_media_library_add_replace_rollback_on_save_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    lib = media_import.MediaLibrary(tmp_path)
    gif_orig = _make_gif_bytes([(255, 0, 0), (0, 255, 0)], duration=200)
    gif_new = _make_gif_bytes([(0, 0, 255), (255, 255, 0)], duration=120)
    entry = lib.add(gif_orig, "orig.gif", source_key="divoom:999", speed=1.0)
    eid = entry["id"]
    lib.set_playlist(eid, False)
    d16_path = lib.items_dir / f"{eid}.d16"
    prev_path = lib.items_dir / f"{eid}.preview.json"
    old_meta = dict(lib._items[eid])
    old_d16 = d16_path.read_bytes()
    old_prev = prev_path.read_bytes()

    def _fail_save():
        raise OSError("disk full")

    monkeypatch.setattr(lib, "_save", _fail_save)
    with pytest.raises(OSError, match="disk full"):
        lib.add(gif_new, "broken.gif", source_key="divoom:999", speed=2.0, replace=True)

    assert d16_path.read_bytes() == old_d16
    assert prev_path.read_bytes() == old_prev
    assert lib._items[eid] == old_meta
    assert not list(lib.items_dir.glob("*.tmp"))


def test_deploy_local_parse_tasklist_and_sync_requirements(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import hashlib
    import subprocess
    deploy_path = STUDIO_DIR / "tools" / "deploy_local.py"
    spec = importlib.util.spec_from_file_location("deploy_local", deploy_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # _parse_tasklist_pids CSV parsing (case-insensitive) and empty case
    csv_out = '"DitooStudio.exe","1234","Console","1","45,120 K"\n"ditoostudio.exe","5678","Console","1","12,000 K"\n"other.exe","9999","Console","1","1,000 K"\n'
    assert mod._parse_tasklist_pids(csv_out, "DitooStudio.exe") == ["1234", "5678"]
    assert mod._parse_tasklist_pids("INFO: No tasks are running.", "DitooStudio.exe") == []

    # sync_requirements skips when .req_sha256 matches, writes only after success
    rt_dir = tmp_path / "runtime"
    rt_dir.mkdir()
    rt_py = rt_dir / "python.exe"
    rt_py.write_bytes(b"")
    req_path = tmp_path / "requirements.txt"
    req_path.write_text("pytest==8.0.0\n", encoding="utf-8")
    expected_sha = hashlib.sha256(req_path.read_bytes()).hexdigest()
    stamp_path = rt_dir / ".req_sha256"

    monkeypatch.setattr(mod.shutil, "which", lambda _name: "uv")
    calls: list[list[str]] = []

    def _fail_run(cmd, **_kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")

    monkeypatch.setattr(mod.subprocess, "run", _fail_run)
    with pytest.raises(SystemExit):
        mod.sync_requirements(rt_py, req_path)
    assert len(calls) == 1
    assert not stamp_path.exists()

    def _ok_run(cmd, **_kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", _ok_run)
    mod.sync_requirements(rt_py, req_path)
    assert len(calls) == 2
    assert stamp_path.read_text(encoding="utf-8").strip() == expected_sha

    # Matching sha skips uv pip install entirely
    mod.sync_requirements(rt_py, req_path)
    assert len(calls) == 2


def test_screen_off_toggle_saves_and_restores_previous_mode(tmp_path: Path):
    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=False)
    sent_cmds: list[tuple[int, bytes]] = []
    sent_frames: list[tuple[str, int]] = []

    class _FakeBle:
        connected = True
        _last_anim_superseded = False

        async def send_command(self, op: int, payload: bytes) -> bool:
            sent_cmds.append((op, payload))
            return True

        async def send_animation(self, _anim: bytes) -> bool:
            sent_frames.append(("anim", len(_anim)))
            return True

        async def send_still(self, _rgb: bytes) -> bool:
            sent_frames.append(("still", len(_rgb)))
            return True

    ctrl.ble = _FakeBle()  # type: ignore[assignment]
    ctrl.settings.active_mode = "theme"
    ctrl.settings.active_id = "sakura"
    ctrl.settings.auto_brightness = False
    ctrl.settings.brightness = 65

    app = server.create_app(ctrl)
    with TestClient(app) as client:
        headers = _csrf_headers(client)

        # 1st click: sends all-black still + brightness 0 (NOT MODE_LIGHT white lamp!)
        r1 = client.post("/api/controls", json={"action": "screen_off"}, headers=headers)
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1 == {"ok": True, "sent": True, "screen_off": True}
        assert ctrl.settings.active_mode == "off"
        assert ctrl.settings.pre_off_mode == "theme"
        assert ctrl.settings.pre_off_id == "sakura"
        assert ctrl._last_brightness == 0
        assert ctrl.current_preview == [["#000000"] * 256]
        assert ("still", 768) in sent_frames
        assert sent_cmds[-1] == (protocol.OP_SET_BRIGHTNESS, b"\x00")
        assert all(op != protocol.OP_SET_BOX_MODE for op, _ in sent_cmds)

        # Auto-brightness settings update while screen is off must NOT wake brightness
        ctrl.settings.auto_brightness = True
        sent_cmds.clear()
        rs = client.post("/api/settings", json={"auto_brightness": True, "day_brightness": 80}, headers=headers)
        assert rs.status_code == 200
        assert sent_cmds == []
        assert ctrl._last_brightness == 0
        ctrl.settings.auto_brightness = False

        # 2nd click: turns screen back on, restores brightness > 0 + sakura theme
        sent_cmds.clear()
        sent_frames.clear()
        r2 = client.post("/api/controls", json={"action": "screen_off"}, headers=headers)
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2 == {"ok": True, "sent": True, "screen_off": False}
        assert ctrl.settings.active_mode == "theme"
        assert ctrl.settings.active_id == "sakura"
        assert any(op == protocol.OP_SET_BRIGHTNESS and payload != b"\x00" for op, payload in sent_cmds)
        assert sent_frames, "Expected theme frame to be pushed on screen_on"

        # Applying a theme directly while _last_brightness == 0 auto-wakes brightness
        ctrl._last_brightness = 0
        sent_cmds.clear()
        sent_frames.clear()
        rt = client.post("/api/theme", json={"id": "sakura"}, headers=headers)
        assert rt.status_code == 200
        assert any(op == protocol.OP_SET_BRIGHTNESS and payload != b"\x00" for op, payload in sent_cmds)
        assert ctrl._last_brightness == 65

        # Fallback to clock when pre_off_mode was empty/off/keep
        ctrl.settings.active_mode = "off"
        ctrl.settings.pre_off_mode = "keep"
        ctrl.settings.pre_off_id = ""
        sent_cmds.clear()
        sent_frames.clear()
        r3 = client.post("/api/controls", json={"action": "screen_off"}, headers=headers)
        assert r3.status_code == 200
        assert r3.json() == {"ok": True, "sent": True, "screen_off": False}
        assert ctrl.settings.active_mode == "clock"
        assert sent_frames, "Expected clock frame fallback on screen_on"


def test_app_js_default_scene_themes_exist_in_registry():
    import re
    import themes

    js = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text(encoding="utf-8")
    assert "moon_stars" not in js
    m = re.search(r"const defaults = \{[^}]+\};", js)
    assert m is not None
    for tid in re.findall(r'"([a-z0-9_]+)"', m.group(0)):
        if tid in ("clock", "favorites_mix", "theme", "off"):
            continue
        assert tid in themes.THEMES, f"Unknown default theme in app.js: {tid}"


def test_wave1_wake_gaps_playlist_delay_and_settings_validation(tmp_path: Path):
    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=False)
    sent_cmds: list[tuple[int, bytes]] = []
    sent_anims: list[bytes] = []

    class _FakeBle:
        connected = True
        status = server.DitooBleManager().status
        _last_anim_superseded = False

        async def send_command(self, op: int, payload: bytes) -> bool:
            sent_cmds.append((op, payload))
            return True

        async def send_still(self, _rgb: bytes) -> bool:
            return True

        async def send_animation(self, anim: bytes) -> bool:
            sent_anims.append(anim)
            return True

    ctrl.ble = _FakeBle()  # type: ignore[assignment]
    ctrl.settings.auto_brightness = False
    ctrl.settings.brightness = 70
    ctrl.settings.active_mode = "off"
    ctrl._last_brightness = 0
    import io

    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (255, 0, 128)).save(buf, format="PNG")
    entry = ctrl.library.add(buf.getvalue(), "wake.png")
    app = server.create_app(ctrl)
    with TestClient(app) as client:
        hdr = _csrf_headers(client)
        # F4: reject non-str city and non-bool auto_brightness without mutating
        orig_city = ctrl.settings.city
        assert client.post("/api/settings", json={"city": 123}, headers=hdr).status_code == 400
        assert client.post("/api/settings", json={"auto_brightness": "false"}, headers=hdr).status_code == 400
        assert ctrl.settings.city == orig_city
        assert ctrl.settings.auto_brightness is False

        # F3: countdown off does NOT wake screen
        sent_cmds.clear()
        assert client.post("/api/controls", json={"action": "countdown", "minutes": 0, "on": False}, headers=hdr).status_code == 200
        assert not any(op == protocol.OP_SET_BRIGHTNESS for op, _ in sent_cmds)
        assert ctrl.settings.active_mode == "off"

        # F3: hardware visualizer wakes screen and clears off mode
        sent_cmds.clear()
        assert client.post("/api/hardware", json={"kind": "visualizer", "index": 1}, headers=hdr).status_code == 200
        assert any(op == protocol.OP_SET_BRIGHTNESS and p != b"\x00" for op, p in sent_cmds)
        assert ctrl.settings.active_mode == "keep"

        # F3: game exit (id=0) does NOT wake screen
        ctrl.settings.active_mode = "off"
        ctrl._last_brightness = 0
        sent_cmds.clear()
        assert client.post("/api/hardware", json={"kind": "game", "id": 0}, headers=hdr).status_code == 200
        assert not any(op == protocol.OP_SET_BRIGHTNESS for op, _ in sent_cmds)
        assert ctrl.settings.active_mode == "off"

        # F3: _apply_scene_slot off saves pre_off_mode/pre_off_id
        ctrl.settings.active_mode = "theme"
        ctrl.settings.active_id = "sakura"
        ctrl.settings.night_mode = "off"
        asyncio.run(ctrl._apply_scene_slot("night"))
        assert ctrl.settings.active_mode == "off"
        assert ctrl.settings.pre_off_mode == "theme"
        assert ctrl.settings.pre_off_id == "sakura"

        # F3: playlist wakes screen and updates current_delay_ms
        ctrl._last_brightness = 0
        ctrl.current_delay_ms = 999
        sent_cmds.clear()
        assert asyncio.run(ctrl._advance_playlist(force=True)) is True
        assert any(op == protocol.OP_SET_BRIGHTNESS and p != b"\x00" for op, p in sent_cmds)
        assert sent_anims
        assert ctrl.current_delay_ms == max(40, int(entry["avg_ms"]))


def test_schedule_restore_cancels_prior_and_media_library_copies(tmp_path: Path):
    import threading
    from media_import import MediaLibrary

    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=False)
    started = 0
    cancelled = 0

    async def _slow_restore() -> None:
        nonlocal started, cancelled
        started += 1
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled += 1
            raise

    ctrl.restore_state = _slow_restore  # type: ignore[method-assign]

    async def _run() -> None:
        await ctrl.start()
        ctrl._schedule_restore()
        await asyncio.sleep(0.05)
        ctrl._schedule_restore()
        ctrl._schedule_restore()  # rapid 3rd restore must supersede 2nd
        await asyncio.sleep(0.05)
        await ctrl.stop()
        ctrl._schedule_restore()  # ignored after stop

    asyncio.run(_run())
    assert started == 2
    assert cancelled >= 1

    # F18: MediaLibrary concurrent adds + returned snapshot isolation
    lib = MediaLibrary(tmp_path / "lib")
    import io

    png_buf = io.BytesIO()
    Image.new("RGB", (16, 16), (10, 200, 120)).save(png_buf, format="PNG")
    raw = png_buf.getvalue()
    errors: list[Exception] = []

    def _worker(i: int) -> None:
        try:
            item = lib.add(raw, f"w{i}.png")
            item["name"] = "MUTATED"
            _ = lib.list()
            _ = lib.playlist_ids()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not errors
    listed = lib.list()
    assert len(listed) == 6
    assert all(it["name"] != "MUTATED" for it in listed)

