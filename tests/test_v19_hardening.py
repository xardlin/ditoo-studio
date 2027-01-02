"""Regression tests for Ditoo Studio v1.9.0 hardening & features."""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

from PIL import Image
from starlette.testclient import TestClient

import ble_manager
import media_import
import net_guard
import notifications
import now_playing
import protocol
import server
import themes
import weather_text
from bootstrap import updater

ROOT = Path(__file__).resolve().parent.parent


def _csrf_headers() -> dict[str, str]:
    return {"X-Ditoo-Token": server.CSRF_TOKEN}


def _make_client(tmp_path: Path, enable_ble: bool = False) -> tuple[TestClient, server.StudioController]:
    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=enable_ble)
    return TestClient(server.create_app(ctrl)), ctrl


def test_parse_response_stream_resyncs_on_noise_and_bad_checksum():
    valid_ack = b"\x01\x09\x00\x04\x33\x55\x01\x00\x00\x00"
    chk = protocol.checksum16(valid_ack[1:])
    valid_ack = valid_ack + chk.to_bytes(2, "little") + b"\x02"

    # Noise byte 0x01 followed by in-range bogus length 0x000A (size=14) that overlaps valid_ack.
    bogus = b"\x01\x0a\x00\xff\x00\x00" + valid_ack
    resps, _rem = protocol.parse_response_stream(bogus)
    assert len(resps) == 1
    assert resps[0].original_command == protocol.OP_TRANSPORT_ACK
    assert resps[0].ack is True

    # Bad checksum frame overlapping valid_ack.
    bad_chk = bytearray(valid_ack)
    bad_chk[-2] ^= 0xFF
    resps2, _rem2 = protocol.parse_response_stream(bytes(bad_chk[:-1]) + valid_ack)
    assert len(resps2) == 1
    assert resps2[0].ack is True


def test_ble_wwr_demotion_resets_chunk_size_to_20(monkeypatch):
    mgr = ble_manager.DitooBleManager()
    mgr._apply_write_mode(True, 480)
    assert mgr._chunk_size == 480
    mgr._can_write_resp = True

    class _FakeClient:
        is_connected = True

    mgr._client = _FakeClient()
    mgr.status.state = "connected"
    calls: list[tuple[bool, int]] = []

    async def _fake_send(opcode, payload, timeout=4.0):
        calls.append((mgr._use_wwr, mgr._chunk_size))
        return len(calls) != 2  # Fail first OP_ANIMATION data packet to trigger demotion

    async def _noop_sleep(_t):
        return None

    monkeypatch.setattr(mgr, "_send_locked", _fake_send)
    monkeypatch.setattr(asyncio, "sleep", _noop_sleep)
    anim = protocol.encode_frame_rgb(bytes(768), 120)
    ok = asyncio.run(mgr.send_animation(anim, inter_packet_delay=0))
    assert ok is True
    assert calls[1] == (True, 480)
    assert calls[2] == (False, 20)
    assert mgr.status.chunk_size == 20


def test_host_guard_middleware_blocks_dns_rebinding_on_get(tmp_path):
    client, _ctrl = _make_client(tmp_path)
    for path in ("/", "/api/status", "/api/diagnostics", "/api/discover/divoom_gif/12345"):
        resp = client.get(path, headers={"Host": "evil.example:18787"})
        assert resp.status_code == 403, f"expected 403 on {path}"
    assert client.get("/api/health", headers={"Host": "127.0.0.1:18787"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "localhost:18787"}).status_code == 200


def test_manual_hardware_modes_suppress_np_and_leave_scheduler_mode(tmp_path):
    client, ctrl = _make_client(tmp_path)
    ctrl.settings.active_mode = "theme_mix"
    ctrl._np_active = True
    ctrl._np_track = now_playing.NowPlayingTrack(
        title="Song", artist="Artist", source="app", is_playing=True, track_key="k1"
    )
    resp = client.post(
        "/api/controls",
        json={"action": "countdown", "minutes": 25, "on": True},
        headers=_csrf_headers(),
    )
    assert resp.status_code == 200
    assert ctrl.settings.active_mode == "keep"
    assert ctrl._np_active is False

    ctrl.settings.active_mode = "clock"
    resp2 = client.post(
        "/api/hardware",
        json={"kind": "game", "id": 1},
        headers=_csrf_headers(),
    )
    assert resp2.status_code == 200
    assert ctrl.settings.active_mode == "keep"


def test_brightness_nack_and_slider_while_screen_off(tmp_path):
    client, ctrl = _make_client(tmp_path)
    sent_cmds: list[tuple[int, bytes]] = []

    class _FakeBle:
        connected = True
        status = ble_manager.BleStatus(state="connected")
        _last_anim_superseded = False

        async def send_command(self, op, payload):
            sent_cmds.append((op, payload))
            return False if op == protocol.OP_SET_BRIGHTNESS else True

        async def send_still(self, _rgb):
            return True

        async def send_animation(self, _anim):
            return True

    ctrl.ble = _FakeBle()
    ctrl._last_brightness = 0
    ctrl.settings.active_mode = "theme"
    ctrl.settings.active_id = "sakura"
    asyncio.run(ctrl.restore_after_screen_off())
    # Brightness command returned False (NACK), so cache MUST stay 0.
    assert ctrl._last_brightness == 0

    ctrl.settings.active_mode = "off"
    ctrl.settings.pre_off_mode = "clock"
    resp = client.post(
        "/api/controls",
        json={"action": "brightness", "value": 60},
        headers=_csrf_headers(),
    )
    assert resp.status_code == 200
    assert resp.json()["screen_off"] is False
    assert ctrl.settings.active_mode == "clock"


def test_refresh_weather_skips_ble_push_when_screen_off(tmp_path, monkeypatch):
    _client, ctrl = _make_client(tmp_path)
    sent: list[tuple[int, bytes]] = []

    class _FakeBle:
        connected = True

        async def send_command(self, op, payload):
            sent.append((op, payload))
            return True

    ctrl.ble = _FakeBle()
    ctrl.settings.active_mode = "off"
    monkeypatch.setattr(
        server,
        "fetch_weather_sync",
        lambda _city: weather_text.WeatherData(city="X", temp_c=5.0, code=0, ok=True, updated_at=9999999999.0),
    )
    asyncio.run(ctrl.refresh_weather(force=True))
    assert not any(op == protocol.OP_SET_WEATHER for op, _ in sent)


def test_slot_save_rejects_stale_theme_when_not_in_theme_mode(tmp_path):
    client, ctrl = _make_client(tmp_path)
    ctrl.settings.active_mode = "clock"
    ctrl.settings.active_id = "sakura"
    resp = client.post("/api/slot", json={"op": "save", "slot": 0}, headers=_csrf_headers())
    assert resp.status_code == 400


def test_restore_state_resets_np_last_key_on_reconnect(tmp_path):
    _client, ctrl = _make_client(tmp_path)
    ctrl._np_active = True
    ctrl._np_last_key = "app|artist|song"
    ctrl.settings.active_mode = "theme"
    ctrl.settings.active_id = "sakura"

    class _FakeBle:
        connected = True
        status = ble_manager.BleStatus(state="connected", device_address="AA:BB")

        async def send_command(self, _op, _payload):
            return True

    ctrl.ble = _FakeBle()
    asyncio.run(ctrl.restore_state())
    assert ctrl._np_last_key == ""


def test_updater_rollback_blocks_broken_bundled_version_and_prunes(tmp_path):
    app_root = tmp_path / "app"
    state_root = tmp_path / "state_root"
    (app_root / "state").mkdir(parents=True)
    (app_root / "VERSION").write_text("1.9.0\n", encoding="utf-8")
    (app_root / "server.py").write_text("# bundled\n", encoding="utf-8")
    (app_root / "state" / "initial-manifest.json").write_text('{"release_sequence": 20}', encoding="utf-8")

    old_ver_dir = state_root / "versions" / "1.8.2"
    old_ver_dir.mkdir(parents=True)
    (old_ver_dir / "server.py").write_text("# old\n", encoding="utf-8")
    stale_dir = state_root / "versions" / "1.7.0"
    stale_dir.mkdir(parents=True)
    (stale_dir / "server.py").write_text("# stale\n", encoding="utf-8")

    updater.write_json_atomic(
        state_root / "state" / "active.json",
        {"version": "1.8.2", "release_sequence": 19, "max_seen_sequence": 19, "use_root": False},
    )
    active = updater.load_active(state_root, app_root=app_root)
    assert active["version"] == "1.9.0"
    assert active["previous_version"] == "1.8.2"

    ok, _msg = updater.rollback_previous(state_root, app_root=app_root)
    assert ok is True

    # Reload MUST stay on 1.8.2 instead of looping back into broken 1.9.0.
    after = updater.load_active(state_root, app_root=app_root)
    assert after["version"] == "1.8.2"
    assert after["blocked_bundled_version"] == "1.9.0"
    assert after["max_seen_sequence"] >= 20

    updater._prune_versions(state_root, {"1.8.2"})
    assert old_ver_dir.exists()
    assert not stale_dir.exists()


def test_media_import_frame_cap_and_atomic_add(tmp_path):
    frames = [Image.new("RGB", (16, 16), (i % 255, 0, 0)) for i in range(4)]
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=100, loop=0)
    raw = buf.getvalue()

    lib = media_import.MediaLibrary(tmp_path)
    entry = lib.add(raw, "anim.gif")
    assert entry["frame_count"] == 4
    assert (tmp_path / "media" / f"{entry['id']}.d16").exists()
    assert (tmp_path / "media" / f"{entry['id']}.preview.json").exists()
    assert not list((tmp_path / "media").glob("*.tmp"))

    orig = media_import.MAX_SOURCE_FRAMES
    try:
        media_import.MAX_SOURCE_FRAMES = 2
        try:
            media_import.convert_upload_to_frames(raw, "too_many.gif")
            raise AssertionError("Expected ValueError for > MAX_SOURCE_FRAMES")
        except ValueError as exc:
            assert "кадров" in str(exc)
    finally:
        media_import.MAX_SOURCE_FRAMES = orig


def test_multiframe_paint_volume_scoreboard_alert_and_notifications(tmp_path):
    client, ctrl = _make_client(tmp_path)

    # Multi-frame paint (saves animated GIF)
    f1 = ["#ff0000"] * 256
    f2 = ["#0000ff"] * 256
    rp = client.post(
        "/api/paint",
        json={"frames": [f1, f2], "delay_ms": 160, "save": True, "name": "мигалка"},
        headers=_csrf_headers(),
    )
    assert rp.status_code == 200
    assert rp.json()["frame_count"] == 2
    assert rp.json()["item"]["frame_count"] == 2

    # Hardware volume
    rv = client.post("/api/controls", json={"action": "volume", "value": 12}, headers=_csrf_headers())
    assert rv.status_code == 200
    assert ctrl.settings.volume == 12

    # Scoreboard
    rs = client.post("/api/scoreboard", json={"left": 3, "right": 14}, headers=_csrf_headers())
    assert rs.status_code == 200
    assert ctrl.settings.active_mode == "scoreboard"
    assert ctrl.settings.active_id == "3:14"

    # Alert saves previous mode and sets active timer (requires connected BLE after B4)
    class _ConnectedAlertBle:
        connected = True
        async def send_animation(self, _anim, **_kw): return True
        async def send_still(self, _rgb, **_kw): return True
        async def set_brightness(self, _val): return True
    prev_ble = ctrl.ble
    ctrl.ble = _ConnectedAlertBle()
    try:
        ra = client.post("/api/alert", json={"text": "Чай готов!", "icon": "heart", "duration_sec": 10}, headers=_csrf_headers())
    finally:
        ctrl.ble = prev_ble
    assert ra.status_code == 200
    assert ra.json()["sent"] is True
    assert ctrl._alert_until > 0
    assert ctrl._alert_saved_mode == "scoreboard"

    # Notifications status shape
    st = client.get("/api/status").json()
    assert "notifications" in st
    assert "alert_active" in st
    assert isinstance(notifications.NotificationsMonitor().status_dict(False), dict)

    # Dead theme renderers removed while all 88 themes remain live
    assert len(themes.THEMES) == 88
    assert not hasattr(themes, "render_sakura")
    assert len(themes.THEMES["sakura"][2]()) > 0
    assert len(themes.THEMES["cat"][2]()) > 0


def test_net_guard_blocks_loopback_and_http():
    for bad in ("http://example.com/a.gif", "https://127.0.0.1/a.gif", "https://169.254.169.254/latest", "https://example.com:8443/a.gif"):
        try:
            net_guard.resolve_public_ip(bad)
            raise AssertionError(f"Should reject {bad}")
        except ValueError:
            pass


def test_notifications_error_precedes_allowed_and_root_rollback_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(notifications, "WINRT_NOTIF_AVAILABLE", True)
    nm = notifications.NotificationsMonitor()
    nm._init_failed = False
    nm._permission_state = "allowed"
    nm._last_error = "boom"
    assert nm.status_dict(True)["status"] == "error"

    app_root = tmp_path / "app"
    state_root = tmp_path / "state_root"
    app_root.mkdir()
    (app_root / "VERSION").write_text("1.9.0\n", encoding="utf-8")
    (app_root / "server.py").write_text("# 1.9.0\n", encoding="utf-8")
    updater.write_json_atomic(
        state_root / "state" / "active.json",
        {"version": "1.8.2", "release_sequence": 19, "use_root": True},
    )
    active = updater.load_active(state_root, app_root=app_root)
    assert active["version"] == "1.9.0"
    assert active["previous_version"] == ""
    ok, _msg = updater.rollback_previous(state_root, app_root=app_root)
    assert ok is False


def test_installer_and_shell_v19_static_guards():
    setup_cs = (ROOT / "installer" / "Setup.cs").read_text(encoding="utf-8")
    assert "portable.marker" in setup_cs
    assert "hasAny && !hasMarker" in setup_cs
    assert 'DitooStudio.exe"))' not in setup_cs.split("hasAny && !hasMarker")[0][-200:]

    prog_cs = (ROOT / "desktop" / "Program.cs").read_text(encoding="utf-8")
    assert "UiPost(" in prog_cs
    assert "OnFirstShown" in prog_cs
    assert "ProcessFailed" in prog_cs
    assert "new WebClient" not in prog_cs

    uninst_cs = (ROOT / "installer" / "Uninstall.cs").read_text(encoding="utf-8")
    assert uninst_cs.index("DeleteSubKeyTree") < uninst_cs.index("File.Delete(markerPath)")
    assert json.loads('{"ok": true}')["ok"] is True
