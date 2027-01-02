"""Offline mocked regression tests for BLE/Server/FW-306001 audit fixes."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from starlette.testclient import TestClient

import ble_manager
import diagnostics
import notifications
import now_playing
import protocol
import server
import themes
import weather_text


def _csrf() -> dict[str, str]:
    return {"X-Ditoo-Token": server.CSRF_TOKEN}


class _FakeBle:
    def __init__(self, connected: bool = True, anim_ok: bool = True) -> None:
        self._connected = connected
        self._anim_ok = anim_ok
        self._last_anim_superseded = False
        self.cmds: list[tuple[int, bytes]] = []
        self.stills: list[bytes] = []
        self.anims: list[bytes] = []

    @property
    def connected(self) -> bool:
        return self._connected

    async def send_command(self, op: int, payload: bytes) -> bool:
        self.cmds.append((op, payload))
        return self._connected

    async def send_still(self, rgb: bytes) -> bool:
        self.stills.append(rgb)
        return self._connected

    async def send_animation(self, anim: bytes, inter_packet_delay: float = 0.05) -> bool:
        self.anims.append(anim)
        return self._connected and self._anim_ok


def _make_ctrl(tmp_path: Path, connected: bool = True, anim_ok: bool = True):
    ctrl = server.StudioController(data_dir=tmp_path, enable_ble=False)
    fake = _FakeBle(connected=connected, anim_ok=anim_ok)
    ctrl.ble = fake  # type: ignore[assignment]
    return ctrl, fake


def test_b1_tick_now_playing_aborts_if_screen_turned_off_during_poll(tmp_path):
    ctrl, fake = _make_ctrl(tmp_path)
    ctrl.settings.now_playing_enabled = True
    ctrl.settings.active_mode = "theme"
    ctrl.now_playing._init_failed = False

    async def _run():
        async def _poll():
            ctrl._suppress_now_playing_on_manual()
            ctrl.settings.active_mode = "off"
            ctrl._last_brightness = 0
            return now_playing.NowPlayingTrack(
                title="Song", artist="Artist", source="app", is_playing=True, track_key="app|Artist|Song"
            )

        ctrl.now_playing.poll = _poll  # type: ignore[method-assign]
        await ctrl._tick_now_playing()

    # Ensure monitor looks available without touching WinRT
    ctrl.now_playing.__class__ = type(
        "_AvailNP", (now_playing.NowPlayingMonitor,), {"available": property(lambda self: True)}
    )
    asyncio.run(_run())
    assert ctrl._np_active is False
    assert fake.cmds == []
    assert fake.anims == []


def test_b2_apply_scene_slot_skips_when_off(tmp_path, monkeypatch):
    ctrl, fake = _make_ctrl(tmp_path)
    ctrl.settings.active_mode = "off"
    ctrl.settings.special_dates_enabled = True
    ctrl._last_brightness = 0
    monkeypatch.setattr(ctrl.dates, "get_for_today", lambda: {"theme_id": "", "greeting": "Hi!"})
    asyncio.run(ctrl._apply_scene_slot("morning"))
    assert ctrl.settings.active_mode == "off"
    assert ctrl._last_special_greeting_day == ""
    assert fake.cmds == []
    assert fake.anims == []


def test_b3_apply_media_failure_restores_off_brightness_without_clobbering(tmp_path):
    ctrl, fake = _make_ctrl(tmp_path, connected=True, anim_ok=False)
    ctrl.settings.active_mode = "off"
    ctrl.settings.pre_off_mode = "theme"
    ctrl.settings.pre_off_id = "sakura"
    ctrl._last_brightness = 0
    ctrl.library.get_anim_bytes = lambda _id: b"\x00\x01"  # type: ignore[method-assign]
    ctrl.library.get_preview = lambda _id: []  # type: ignore[method-assign]
    ctrl.library.get_item_meta = lambda _id: {"avg_ms": 100}  # type: ignore[method-assign]

    ok = asyncio.run(ctrl.apply_media("item1"))
    assert ok is False
    assert ctrl.settings.active_mode == "off"
    assert ctrl.settings.pre_off_mode == "theme"
    assert ctrl.settings.pre_off_id == "sakura"
    assert ctrl._last_brightness == 0
    assert fake.stills == [bytes(768)]
    assert fake.cmds[-1] == protocol.build_screen_off()


def test_b3_stale_media_failure_does_not_extinguish_newer_mode(tmp_path):
    ctrl, fake = _make_ctrl(tmp_path, connected=True, anim_ok=False)
    ctrl.settings.active_mode = "off"
    ctrl._last_brightness = 0
    ctrl.library.get_anim_bytes = lambda _id: b"\x00\x01"  # type: ignore[method-assign]
    ctrl.library.get_preview = lambda _id: []  # type: ignore[method-assign]
    ctrl.library.get_item_meta = lambda _id: {"avg_ms": 100}  # type: ignore[method-assign]

    async def _send_superseded(_anim):
        ctrl._mode_gen += 1
        ctrl.settings.active_mode = "theme"
        return False

    fake.send_animation = _send_superseded  # type: ignore[method-assign]
    ok = asyncio.run(ctrl.apply_media("item1"))
    assert ok is False
    assert ctrl.settings.active_mode == "theme"
    assert fake.stills == []
    assert all(cmd != protocol.build_screen_off() for cmd in fake.cmds)


def test_b4_push_alert_noop_when_off_or_disconnected(tmp_path):
    for connected, mode in ((True, "off"), (False, "theme")):
        ctrl, fake = _make_ctrl(tmp_path, connected=connected)
        ctrl.settings.active_mode = mode
        ctrl.current_preview = [["#123456"] * 256]
        ok = asyncio.run(ctrl.push_alert("Hello", duration_sec=15))
        assert ok is False
        assert ctrl._alert_until == 0.0
        assert ctrl._alert_saved_mode == ""
        assert ctrl.current_preview == [["#123456"] * 256]
        assert fake.cmds == []
        assert fake.anims == []


def test_s02_restore_saved_mode_scoreboard_native_clock_text_paint(tmp_path):
    ctrl, fake = _make_ctrl(tmp_path)
    ctrl._last_scoreboard_colors = ((10, 20, 30), (40, 50, 60))
    asyncio.run(ctrl._restore_saved_mode("scoreboard", "7:12", "pastel"))
    expected_sb = themes.render_scoreboard_frame(7, 12, (10, 20, 30), (40, 50, 60))
    assert fake.stills == [expected_sb]

    fake.cmds.clear()
    ctrl._last_native_clock = (5, (1, 2, 3))
    asyncio.run(ctrl._restore_saved_mode("native_clock", "", "pastel"))
    assert fake.cmds == [protocol.build_clock(5, (1, 2, 3), True, True, True, True)]

    fake.stills.clear()
    fake.anims.clear()
    # Missing snapshot does nothing (no blank frame or silent clock fallback)
    asyncio.run(ctrl._restore_saved_mode("text", "", "pastel"))
    asyncio.run(ctrl._restore_saved_mode("paint", "", "pastel"))
    assert fake.stills == []
    assert fake.anims == []

    # Present in-memory snapshot replays
    snap = [(bytes([0x11] * 768), 1000)]
    ctrl._last_custom_frames["paint"] = snap
    asyncio.run(ctrl._restore_saved_mode("paint", "", "pastel"))
    assert fake.stills == [snap[0][0]]


def test_s03_restore_after_alert_resumes_now_playing(tmp_path):
    ctrl, _fake = _make_ctrl(tmp_path)
    ctrl.settings.now_playing_enabled = True
    ctrl.settings.active_mode = "theme"
    ctrl.settings.active_id = "sakura"
    ctrl._np_active = True
    ctrl._np_saved_mode = "theme"
    ctrl._np_saved_id = "sakura"
    ctrl._np_last_key = "app|A|S"
    ctrl._np_suppressed_key = ""

    ticked: list[str] = []

    async def _fake_tick():
        ticked.append(ctrl._np_last_key)

    ctrl._tick_now_playing = _fake_tick  # type: ignore[method-assign]
    assert asyncio.run(ctrl.push_alert("Ping", duration_sec=5)) is True
    asyncio.run(ctrl._restore_after_alert())
    assert ctrl._np_active is True
    assert ctrl._np_suppressed_key == ""
    assert ticked == [""]


def test_s05_paint_budget_failure_does_not_persist_mode(tmp_path, monkeypatch):
    ctrl, _fake = _make_ctrl(tmp_path)
    ctrl.settings.active_mode = "theme"
    ctrl.settings.active_id = "sakura"
    weather_text.save_settings(ctrl.settings_path, ctrl.settings)

    def _boom(_frames):
        raise ValueError("Слишком большая анимация")

    monkeypatch.setattr(server, "_encode_within_ble_budget", _boom)
    client = TestClient(server.create_app(ctrl))
    r = client.post(
        "/api/paint",
        json={"frames": [["#ff0000"] * 256, ["#00ff00"] * 256], "delay_ms": 150},
        headers=_csrf(),
    )
    assert r.status_code == 400
    assert ctrl.settings.active_mode == "theme"
    assert weather_text.load_settings(ctrl.settings_path).active_mode == "theme"


def test_b5_send_command_and_save_slot_recheck_connected_after_lock(tmp_path):
    mgr = ble_manager.DitooBleManager()
    mgr._client = SimpleNamespace(is_connected=True)  # type: ignore[assignment]
    mgr.status.state = "connected"

    async def _run():
        await mgr._write_lock.acquire()
        t_cmd = asyncio.create_task(mgr.send_command(protocol.OP_SET_BRIGHTNESS, b"\x32"))
        t_slot = asyncio.create_task(mgr.save_slot(0, b"\x00\x01\x02"))
        await asyncio.sleep(0)
        mgr._client.is_connected = False  # type: ignore[union-attr]
        mgr.status.state = "disconnected"
        mgr._write_lock.release()
        return await asyncio.gather(t_cmd, t_slot)

    assert asyncio.run(_run()) == [False, False]


def test_b6_supervise_does_not_mark_connected_when_disconnected_during_prime(monkeypatch):
    mgr = ble_manager.DitooBleManager()
    fired: list[str] = []
    mgr.on_connected = lambda: fired.append(mgr.status.state)

    class _DeadClient:
        def __init__(self, _dev, disconnected_callback=None, timeout=15.0):
            self.is_connected = True
            self._cb = disconnected_callback

        async def connect(self):
            return None

        async def start_notify(self, _uuid, _cb):
            return None

        async def stop_notify(self, _uuid):
            return None

        async def disconnect(self):
            return None

    async def _fake_discover():
        return SimpleNamespace(name="DitooPro-Light", address="AA:BB:CC:DD:EE:FF")

    async def _fake_prime(_client):
        mgr._disconnect_event.set()
        mgr._stop_event.set()
        return True

    async def _fake_fw():
        return "306001"

    async def _fake_send(_op, _payload, timeout=4.0):
        return True

    monkeypatch.setattr(ble_manager, "BleakClient", _DeadClient)
    monkeypatch.setattr(mgr, "_discover", _fake_discover)
    monkeypatch.setattr(mgr, "_prime", _fake_prime)
    monkeypatch.setattr(mgr, "_query_firmware_locked", _fake_fw)
    monkeypatch.setattr(mgr, "_send_locked", _fake_send)
    asyncio.run(mgr._supervise())
    assert fired == []
    assert mgr.status.state != "connected"


def test_b7_b8_routes_reject_nonfinite_and_string_booleans(tmp_path):
    ctrl, _fake = _make_ctrl(tmp_path)
    client = TestClient(server.create_app(ctrl))
    hdr = {**_csrf(), "Content-Type": "application/json"}
    cases = [
        ("/api/clock", '{"style":"native","native_index":Infinity}'),
        ("/api/text", '{"text":"hi","speed_ms":NaN}'),
        ("/api/controls", '{"action":"volume","value":Infinity}'),
        ("/api/settings", '{"day_brightness":Infinity}'),
        ("/api/paint", '{"pixels":[' + ",".join(['"#000000"'] * 256) + '],"delay_ms":-Infinity}'),
        ("/api/slot", '{"slot":Infinity,"op":"show"}'),
        ("/api/hardware", '{"kind":"vj","index":Infinity}'),
        ("/api/scoreboard", '{"left":Infinity,"right":0}'),
        ("/api/alert", '{"text":"hi","duration_sec":Infinity}'),
    ]
    for path, raw in cases:
        resp = client.post(path, content=raw, headers=hdr)
        assert resp.status_code == 400, f"{path} returned {resp.status_code}"

    for bkey in (
        "auto_scenes",
        "now_playing_enabled",
        "now_playing_show_cover",
        "now_playing_scroll_text",
        "special_dates_enabled",
        "notifications_enabled",
        "onboarding_done",
    ):
        resp = client.post("/api/settings", json={bkey: "false"}, headers=_csrf())
        assert resp.status_code == 400, f"{bkey} accepted string"


def test_b9_b12_diagnostics_cache_and_redaction(tmp_path, monkeypatch):
    def _offline_open(_req, timeout=10):
        raise OSError("mocked offline")

    monkeypatch.setattr(diagnostics._UPDATE_OPENER, "open", _offline_open)
    cache_path = tmp_path / "update_cache.json"
    cache_path.write_text("[]", encoding="utf-8")
    res_list = diagnostics.check_latest_release("1.0.0", cache_path, repo="xardlin/ditoo-studio")
    assert isinstance(res_list, dict)
    cache_path.write_text(json.dumps({"checked_at": "bad", "latest_version": "1.0.0"}), encoding="utf-8")
    res_bad = diagnostics.check_latest_release("1.0.0", cache_path, repo="xardlin/ditoo-studio")
    assert isinstance(res_bad, dict)

    raw = 'C:/Users/Alice/file.txt {"token": "abc123"} Authorization: Bearer xyz.999 AA-BB-CC-DD-EE-FF'
    red = diagnostics.sanitize_text(raw)
    assert "Alice" not in red
    assert "abc123" not in red
    assert "xyz.999" not in red
    assert "AA-BB-CC-DD-EE-FF" not in red


def test_b10_notifications_latches_denied_until_reset(monkeypatch):
    calls = 0

    class _FakeListener:
        async def request_access_async(self):
            nonlocal calls
            calls += 1
            return 2  # DENIED

    monkeypatch.setattr(notifications, "WINRT_NOTIF_AVAILABLE", True)
    monkeypatch.setattr(
        notifications,
        "UserNotificationListenerAccessStatus",
        SimpleNamespace(ALLOWED=1, DENIED=2),
    )
    nm = notifications.NotificationsMonitor()
    nm._listener = _FakeListener()
    asyncio.run(nm.poll_new())
    asyncio.run(nm.poll_new())
    assert calls == 1
    nm.reset_permission_cache()
    asyncio.run(nm.poll_new())
    assert calls == 2


def test_b11_parse_response_stream_resyncs_and_keeps_mtu_fragment():
    valid_ack = b"\x01\x09\x00\x04\x33\x55\x01\x00\x00\x00"
    valid_ack = valid_ack + protocol.checksum16(valid_ack[1:]).to_bytes(2, "little") + b"\x02"

    # (a) noise 0x01 + bogus in-range length + non-0x04 type byte -> immediate resync
    resps_a, rem_a = protocol.parse_response_stream(b"\x01\xf0\x03\xff" + valid_ack)
    assert len(resps_a) == 1 and resps_a[0].ack is True and rem_a == b""

    # (b) genuine 20-byte MTU-fragmented outer frame containing an embedded valid_ack inside payload
    payload = valid_ack + bytes(range(12))
    inner = bytes([0x04, 0x46, 0x55]) + payload
    body = (len(inner) + 2).to_bytes(2, "little") + inner
    full = b"\x01" + body + protocol.checksum16(body).to_bytes(2, "little") + b"\x02"
    r1, rem1 = protocol.parse_response_stream(full[:20])
    assert r1 == [] and rem1 == full[:20]
    r2, rem2 = protocol.parse_response_stream(rem1 + full[20:])
    assert len(r2) == 1 and r2[0].original_command == 0x46 and r2[0].data == payload and rem2 == b""

    # (c) plausible 0x04 header with incomplete length stays buffered (never splits outer frame)
    bogus_plausible = b"\x01\xf0\x03\x04" + valid_ack
    r3, rem3 = protocol.parse_response_stream(bogus_plausible)
    assert r3 == [] and rem3 == bogus_plausible
