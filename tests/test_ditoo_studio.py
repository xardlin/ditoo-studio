"""Unit & API smoke tests for apps/ditoo-studio (no physical hardware needed)."""
from __future__ import annotations

import struct
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path

from PIL import Image
from starlette.testclient import TestClient

STUDIO_DIR = Path(__file__).resolve().parent.parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import protocol  # noqa: E402
import themes  # noqa: E402
from media_import import MediaLibrary, convert_upload_to_frames  # noqa: E402
from server import StudioController, create_app  # noqa: E402
from weather_text import StudioSettings, render_scrolling_text, scheduled_brightness  # noqa: E402


def test_ble_envelope_and_response_parser():
    wire = protocol.encode_ble_envelope(protocol.OP_GET_VOLUME, b"", 0x0101)
    assert wire[:4] == bytes([0xFE, 0xEF, 0xAA, 0x55])
    length = struct.unpack_from("<H", wire, 4)[0]
    seq = struct.unpack_from(">H", wire, 6)[0]
    assert length == 8
    assert seq == 0x0101
    assert struct.unpack_from("<H", wire, len(wire) - 2)[0] == protocol.checksum16(wire[4:-2])

    # Round-trip a transport ACK response (0x04, 0x33, 0x55, seq_lo, 0, 0, 0)
    inner = bytes([0x04, 0x33, 0x55, 0x01, 0x00, 0x00, 0x00])
    body = struct.pack("<H", len(inner) + 2) + inner
    resp_frame = b"\x01" + body + struct.pack("<H", protocol.checksum16(body)) + b"\x02"
    resps, rem = protocol.parse_response_stream(resp_frame)
    assert rem == b""
    assert len(resps) == 1
    assert resps[0].original_command == 0x33
    assert resps[0].ack is True
    assert resps[0].data == b"\x01\x00\x00\x00"


    # Oversized bogus header must not buffer indefinitely
    bogus = b"\x01\xff\xff" + b"\x00" * 50
    resps2, rem2 = protocol.parse_response_stream(bogus)
    assert resps2 == []
    assert len(rem2) < 3


def test_frame_encoding_solid_and_many_colors():
    solid = bytes([255, 100, 180]) * 256
    encoded = protocol.encode_frame_rgb(solid, 200)
    assert encoded[0] == 0xAA
    length, time_ms, reuse, count = struct.unpack_from("<HHBB", encoded, 1)
    assert length == len(encoded)
    assert time_ms == 200
    assert reuse == 0
    assert count == 2  # solid frame keeps 2nd dummy color -> 1 bpp

    # 256 unique colors must be quantized down to <= 255
    uniq = bytearray()
    for i in range(256):
        uniq.extend((i, (i * 3) & 255, (255 - i)))
    enc256 = protocol.encode_frame_rgb(bytes(uniq), 100)
    assert enc256[6] <= 255
    assert struct.unpack_from("<H", enc256, 1)[0] == len(enc256)


def test_themes_and_clock_dimensions():
    assert len(themes.THEMES) == 60
    for tid, (_, _, fn) in themes.THEMES.items():
        frames = fn()
        assert frames, f"Theme {tid} returned no frames"
        for rgb, ms in frames:
            assert len(rgb) == 768
            assert ms >= 40
    for style in ("pastel", "sakura_clock", "space_clock", "neon", "retro", "minimal"):
        rgb = themes.render_clock_frame(style, temp_c=-3.4, weather_code=71, now=datetime(2026, 12, 22, 12, 34, 56))
        assert len(rgb) == 768
    # Upgraded HD weather scene uses 16x16 sprite sheet frames
    assert len(themes.render_weather_scene(61, hour=14)) >= 8


def test_media_import_and_library(tmp_path: Path):
    # Static wide transparent PNG -> center-cropped 16x16
    img = Image.new("RGBA", (80, 40), (255, 120, 180, 180))
    buf = BytesIO()
    img.save(buf, format="PNG")
    frames = convert_upload_to_frames(buf.getvalue(), "heart.png")
    assert len(frames) == 1 and len(frames[0][0]) == 768

    # Animated 3-frame GIF
    g1 = Image.new("RGB", (24, 24), (255, 0, 0))
    g2 = Image.new("RGB", (24, 24), (0, 255, 0))
    g3 = Image.new("RGB", (24, 24), (0, 0, 255))
    gbuf = BytesIO()
    g1.save(gbuf, format="GIF", save_all=True, append_images=[g2, g3], duration=120, loop=0)
    lib = MediaLibrary(tmp_path)
    entry = lib.add(gbuf.getvalue(), "rgb.gif")
    assert entry["frame_count"] == 3
    assert lib.get_anim_bytes(entry["id"]) is not None
    assert lib.playlist_ids() == [entry["id"]]
    assert lib.set_playlist(entry["id"], False) is True
    assert lib.playlist_ids() == []
    assert lib.delete(entry["id"]) is True


def test_brightness_schedule_and_cyrillic_text():
    s = StudioSettings(auto_brightness=True, day_brightness=80, evening_brightness=45, night_brightness=12)
    assert scheduled_brightness(s, hour=12) == 80
    assert scheduled_brightness(s, hour=20) == 45
    assert scheduled_brightness(s, hour=2) == 12
    frames = render_scrolling_text("Привет!", (255, 150, 200))
    assert len(frames) >= 2 and all(len(rgb) == 768 for rgb, _ in frames)


def test_http_api_smoke(tmp_path: Path):
    import server
    assert server.DEFAULT_PORT == 18787
    assert StudioSettings().active_mode == "keep"
    assert StudioSettings().city == "Петрозаводск"
    sys.path.insert(0, str(STUDIO_DIR / "bootstrap"))
    import updater as _upd
    port_dir = tmp_path / "port_app"
    port_dir.mkdir()
    (port_dir / "portable.marker").write_text("1", encoding="utf-8")
    assert _upd.resolve_state_root(port_dir) == port_dir
    (port_dir / "VERSION").write_text("1.4.0\n", encoding="utf-8")
    st_dir = tmp_path / "st"
    (st_dir / "versions" / "1.3.0").mkdir(parents=True)
    (st_dir / "versions" / "1.3.0" / "server.py").write_text("# old\n", encoding="utf-8")
    (st_dir / "state").mkdir(parents=True)
    (st_dir / "state" / "active.json").write_text('{"version":"1.3.0","release_sequence":4,"use_root":false}', encoding="utf-8")
    promoted = _upd.load_active(st_dir, port_dir)
    assert promoted["version"] == "1.4.0" and promoted["use_root"] is True and promoted["previous_version"] == "1.3.0"
    ctrl = StudioController(data_dir=tmp_path, enable_ble=False)
    app = create_app(ctrl)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/status").status_code == 200
        t = client.get("/api/themes").json()
        assert len(t["themes"]) == len(themes.THEMES)
        # Seeded glam GIFs should appear once and not be re-added after deletion
        csrf = client.get("/").text.split('name="ditoo-csrf" content="')[1].split('"')[0]
        hdr = {"x-ditoo-token": csrf}
        media_items = client.get("/api/media").json()["items"]
        assert len(media_items) == 8
        first_id = media_items[0]["id"]
        assert client.delete(f"/api/media/{first_id}", headers=hdr).status_code == 200
        reloaded = MediaLibrary(tmp_path, seed_dir=STUDIO_DIR / "assets" / "gifs")
        assert len(reloaded.list()) == 7
        assert client.post("/api/hardware", json={"kind": "cloud_channel"}, headers=hdr).status_code == 200
        assert ctrl.settings.active_mode == "cloud"
        assert client.post("/api/slot", json={"op": "show", "slot": 2}, headers=hdr).status_code == 200
        assert ctrl.settings.active_mode == "slot" and ctrl.settings.active_id == "2"
        assert client.post("/api/hardware", json={"kind": "vj", "index": 3}, headers=hdr).status_code == 200
        assert ctrl.settings.active_mode == "vj" and ctrl.settings.active_id == "3"
        assert client.post("/api/slot", json={"op": "show", "slot": "bad"}, headers=hdr).status_code == 400
        assert client.post("/api/hardware", json={"kind": "vj", "index": "bad"}, headers=hdr).status_code == 400
        assert client.post("/api/theme", json={"id": "cat"}, headers=hdr).status_code == 200
        assert client.post("/api/theme", json={"id": "nope"}, headers=hdr).status_code == 400
        assert client.post("/api/theme", json={"id": "cat"}, headers={**hdr, "origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/theme", json={"id": "cat"}, headers={**hdr, "origin": "http://127.0.0.1.evil.example"}).status_code == 403
        assert client.post("/api/clock", json={"style": "neon"}, headers=hdr).status_code == 200
        assert client.post("/api/text", json={"text": "Привет!"}, headers=hdr).status_code == 200
        assert client.post("/api/text", json={"text": ""}, headers=hdr).status_code == 400
        assert client.post("/api/controls", json={"action": "brightness", "value": 55}, headers=hdr).status_code == 200
        assert client.post("/api/themes/mix", headers=hdr).status_code == 200
        pr = client.post("/api/paint", json={"pixels": ["#ff80bd"] * 256, "save": True, "name": "testart"}, headers=hdr)
        assert pr.status_code == 200 and pr.json()["item"]["frame_count"] == 1
        assert client.post("/api/paint", json={"pixels": ["#000000"] * 10}, headers=hdr).status_code == 400


def test_release_verification_and_zip_slip(tmp_path: Path):
    import json
    import zipfile
    from nacl.signing import SigningKey
    sys.path.insert(0, str(STUDIO_DIR / "bootstrap"))
    import verify_release

    sk = SigningKey.generate()
    pub_hex = sk.verify_key.encode().hex()

    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("server.py", "# ok\n")
        zf.writestr("static/index.html", "<h1>hi</h1>")

    manifest = {
        "product": "ditoo-studio",
        "version": "1.0.1",
        "release_sequence": 2,
        "archive_sha256": verify_release.sha256_file(good_zip),
        "archive_size": good_zip.stat().st_size,
        "minimum_bootstrap": 1,
    }
    mb = json.dumps(manifest).encode("utf-8")
    sig = sk.sign(mb).signature

    # Valid manifest + archive
    assert verify_release.verify_manifest(mb, sig, pubkey_hex=pub_hex, min_sequence=1)["version"] == "1.0.1"
    verify_release.verify_archive(good_zip, manifest)

    # Tampered signature rejected
    bad_sig = bytes([sig[0] ^ 0xFF]) + sig[1:]
    try:
        verify_release.verify_manifest(mb, bad_sig, pubkey_hex=pub_hex)
        assert False, "Expected VerificationError"
    except verify_release.VerificationError:
        pass

    # Downgrade rejected
    try:
        verify_release.verify_manifest(mb, sig, pubkey_hex=pub_hex, min_sequence=5)
        assert False, "Expected downgrade rejection"
    except verify_release.VerificationError:
        pass

    # Safe extract ok
    out_ok = tmp_path / "extract_ok"
    verify_release.safe_extract_zip(good_zip, out_ok)
    assert (out_ok / "server.py").exists()

    # Zip-slip rejected
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    try:
        verify_release.safe_extract_zip(evil_zip, tmp_path / "extract_evil")
        assert False, "Expected zip-slip rejection"
    except verify_release.VerificationError:
        pass


def test_diagnostics_and_health(tmp_path: Path):
    import re
    import diagnostics
    san = diagnostics.sanitize_text(r"err in C:\Users\Lesya\Desktop\app /bot12345:ABC-xyz/ AA:BB:CC:DD:EE:FF token=secret123")
    assert "Lesya" not in san
    assert "ABC-xyz" not in san
    assert "AA:BB:CC" not in san
    assert "secret123" not in san

    # Hardware command encoders
    assert protocol.build_show_slot(1)[1][0] == protocol.OP_EXTENDED
    assert protocol.build_game(5) == (protocol.OP_GAME, bytes([1, 5]))
    assert protocol.build_game(0) == (protocol.OP_GAME, bytes([0, 0]))
    assert protocol.build_sleep(30, 3, 40)[0] == protocol.OP_SLEEP

    ctrl = StudioController(data_dir=tmp_path, enable_ble=False)
    app = create_app(ctrl)
    with TestClient(app) as client:
        html = client.get("/").text
        csrf = re.search(r'name="ditoo-csrf"\s+content="([^"]+)"', html).group(1)
        hdr = {"X-Ditoo-Token": csrf}
        h = client.get("/api/health").json()
        assert h["application"] == "ditoo-studio" and h["ready"] is True
        d = client.get("/api/diagnostics").json()
        assert d["ok"] is True and "Ditoo Studio Diagnostics" in d["report"]
        assert client.post("/api/update/apply").status_code == 403  # missing CSRF token
        # SSRF blocks on /api/media/url
        assert client.post("/api/media/url", json={"url": "http://example.com/a.gif"}, headers=hdr).status_code == 400
        assert client.post("/api/media/url", json={"url": "https://127.0.0.1/a.gif"}, headers=hdr).status_code == 400
        assert client.post("/api/media/url", json={"url": "https://169.254.169.254/latest"}, headers=hdr).status_code == 400
        assert client.post("/api/hardware", json={"kind": "game", "id": 3}, headers=hdr).status_code == 200
        assert client.post("/api/slot", json={"op": "show", "slot": 0}, headers=hdr).status_code == 200


def test_updater_bundled_pip_timeout_and_rollback_sequence(tmp_path: Path, monkeypatch):
    import json
    import subprocess
    sys.path.insert(0, str(STUDIO_DIR / "bootstrap"))
    import updater as _upd

    # 1. Bundled runtime requires --break-system-packages and catches TimeoutExpired
    fake_app = tmp_path / "app"
    fake_rt_py = fake_app / "runtime" / "python.exe"
    fake_rt_py.parent.mkdir(parents=True)
    fake_rt_py.write_bytes(b"")
    old_dir = tmp_path / "old"
    new_dir = tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()
    (old_dir / "requirements.txt").write_text("bleak>=3.0\n", encoding="utf-8")
    (new_dir / "requirements.txt").write_text("bleak>=3.1\n", encoding="utf-8")
    monkeypatch.setattr(_upd, "APP_ROOT", fake_app)

    seen_cmds = []

    def _fake_run(cmd, **_kw):
        seen_cmds.append(cmd)
        raise subprocess.TimeoutExpired(cmd, timeout=1)

    monkeypatch.setattr(_upd.subprocess, "run", _fake_run)
    ok, msg = _upd._install_requirements_if_changed(old_dir, new_dir)
    assert ok is False and "TimeoutExpired" in msg
    assert seen_cmds and "--break-system-packages" in seen_cmds[0]

    # 2. rollback_previous restores previous_release_sequence while keeping max_seen_sequence
    st_root = tmp_path / "state_root"
    (st_root / "state").mkdir(parents=True)
    (st_root / "versions" / "1.4.1").mkdir(parents=True)
    (st_root / "versions" / "1.4.1" / "server.py").write_text("# new\n", encoding="utf-8")
    (st_root / "versions" / "1.4.0").mkdir(parents=True)
    (st_root / "versions" / "1.4.0" / "server.py").write_text("# old\n", encoding="utf-8")
    (st_root / "state" / "active.json").write_text(
        json.dumps({
            "version": "1.4.1",
            "previous_version": "1.4.0",
            "previous_use_root": False,
            "previous_release_sequence": 5,
            "release_sequence": 10,
            "max_seen_sequence": 10,
            "use_root": False,
        }),
        encoding="utf-8",
    )
    rb_ok, _ = _upd.rollback_previous(st_root)
    assert rb_ok is True
    after = json.loads((st_root / "state" / "active.json").read_text(encoding="utf-8"))
    assert after["version"] == "1.4.0"
    assert after["release_sequence"] == 5
    assert after["max_seen_sequence"] == 10


def test_per_ticket_migration_and_isolation(tmp_path: Path):
    import json
    tools_dir = STUDIO_DIR.parent.parent / "tools"
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    import ditoo_bugs

    legacy = tmp_path / "tickets.json"
    legacy.write_text(
        json.dumps([
            {"id": "aaa111", "kind": "bug", "status": "open", "author": "u1", "text": "one", "created_at": 1},
            {"id": "bbb222", "kind": "idea", "status": "open", "author": "u2", "text": "two", "created_at": 2},
        ]),
        encoding="utf-8",
    )
    items, paths = ditoo_bugs._load_all_tickets(tmp_path)
    assert [i["id"] for i in items] == ["aaa111", "bbb222"]
    assert (tmp_path / "tickets.json.bak").exists()
    assert (tmp_path / "tickets.json.migrated").exists()
    assert not legacy.exists()
    # Updating one ticket file never touches the other ticket file
    b_before = paths["bbb222"].read_text(encoding="utf-8")
    t1 = json.loads(paths["aaa111"].read_text(encoding="utf-8"))
    t1["status"] = "done"
    ditoo_bugs._save_json(paths["aaa111"], t1)
    assert paths["bbb222"].read_text(encoding="utf-8") == b_before
    # Reject invalid traversal ticket IDs
    legacy2 = tmp_path / "tickets.json"
    legacy2.write_text(json.dumps([{"id": "../evil", "created_at": 3}]), encoding="utf-8")
    ditoo_bugs._migrate_legacy(tmp_path)
    assert not (tmp_path / "evil.json").exists()


def test_p1_csrf_upload_and_validation(tmp_path: Path):
    ctrl = StudioController(data_dir=tmp_path, enable_ble=False)
    app = create_app(ctrl)
    with TestClient(app) as client:
        csrf = client.get("/").text.split('name="ditoo-csrf" content="')[1].split('"')[0]
        hdr = {"X-Ditoo-Token": csrf}

        # (a) Missing CSRF -> 403 on mutating routes
        assert client.post("/api/theme", json={"id": "cat"}).status_code == 403
        assert client.post("/api/media", files={"file": ("a.png", b"123", "image/png")}).status_code == 403
        assert client.post("/api/settings", json={"day_brightness": 50}).status_code == 403
        assert client.delete("/api/media/nonexistent").status_code == 403

        # (b) Upload > 8 MB -> 413 (header pre-check and streaming chunk limit)
        assert client.post(
            "/api/media",
            headers={**hdr, "content-length": str(8 * 1024 * 1024 + 300 * 1024)},
            content=b"x",
        ).status_code == 413
        oversized = b"0" * (8 * 1024 * 1024 + 1)
        assert client.post(
            "/api/media",
            headers=hdr,
            files={"file": ("big.gif", oversized, "image/gif")},
        ).status_code == 413

        # (c) Malformed JSON & bad int -> 400
        assert client.post("/api/theme", headers=hdr, content=b"{bad-json").status_code == 400
        assert client.post("/api/settings", headers=hdr, json=["not", "a", "dict"]).status_code == 400
        assert client.post("/api/clock", headers=hdr, json={"style": "native", "native_index": "bad"}).status_code == 400
        assert client.post("/api/text", headers=hdr, json={"text": "hi", "speed_ms": "fast"}).status_code == 400
        assert client.post("/api/controls", headers=hdr, json={"action": "brightness", "value": "loud"}).status_code == 400
        old_day = ctrl.settings.day_brightness
        assert client.post(
            "/api/settings",
            headers=hdr,
            json={"day_brightness": 99, "playlist_interval_sec": "nope"},
        ).status_code == 400
        assert ctrl.settings.day_brightness == old_day


def test_p1_empty_playlist_interval_bleak_503_and_waiter_cleanup(tmp_path: Path, monkeypatch):
    import asyncio
    from bleak.exc import BleakError
    import ble_manager
    import server

    # (d) Empty playlist respects playlist_interval_sec
    ctrl = StudioController(data_dir=tmp_path, enable_ble=False)
    for item in list(ctrl.library.list()):
        ctrl.library.set_playlist(item["id"], False)
    ctrl.settings.playlist_interval_sec = 60
    pushes = 0

    async def _fake_push(_frames):
        nonlocal pushes
        pushes += 1
        return True

    monkeypatch.setattr(ctrl, "_push_frames", _fake_push)
    assert asyncio.run(ctrl._advance_playlist(force=False)) is True
    assert pushes == 1
    assert asyncio.run(ctrl._advance_playlist(force=False)) is True
    assert pushes == 1  # gated by interval, no 5s spam
    ctrl._last_playlist_ts -= 61.0
    assert asyncio.run(ctrl._advance_playlist(force=False)) is True
    assert pushes == 2

    # (e) BleakError -> HTTP 503
    async def _boom(*_a, **_kw):
        raise BleakError("ble down")

    monkeypatch.setattr(ctrl.ble, "send_command", _boom)
    app = create_app(ctrl)
    with TestClient(app) as client:
        csrf = client.get("/").text.split('name="ditoo-csrf" content="')[1].split('"')[0]
        r = client.post("/api/controls", json={"action": "brightness", "value": 50}, headers={"X-Ditoo-Token": csrf})
        assert r.status_code == 503
        assert r.json() == {"error": "Колонка не подключена"}

    # (f) _query_firmware_locked removes waiter on error/timeout and tolerates already-popped waiter
    mgr = ble_manager.DitooBleManager()

    async def _run_waiter_checks():
        monkeypatch.setattr(mgr, "_send_locked", _boom)
        try:
            await mgr._query_firmware_locked()
            assert False, "Expected BleakError"
        except BleakError:
            pass
        assert mgr._reply_waiters == []

        async def _ok_send(*_a, **_kw):
            return True

        async def _timeout_wait(coro, **_kw):
            raise TimeoutError()

        monkeypatch.setattr(mgr, "_send_locked", _ok_send)
        monkeypatch.setattr(ble_manager.asyncio, "wait_for", _timeout_wait)
        assert await mgr._query_firmware_locked() == ""
        assert mgr._reply_waiters == []

        async def _popped_wait(_fut, **_kw):
            mgr._reply_waiters.clear()
            return b"\x01\x02\x00\x00\x00"

        monkeypatch.setattr(ble_manager.asyncio, "wait_for", _popped_wait)
        assert await mgr._query_firmware_locked() == "2"
        assert mgr._reply_waiters == []

    asyncio.run(_run_waiter_checks())

    # NAT64 non-global address rejected by _resolve_public_ip
    monkeypatch.setattr(
        server.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(server.socket.AF_INET6, server.socket.SOCK_STREAM, 0, "", ("64:ff9b::102:304", 443, 0, 0))],
    )
    try:
        server._resolve_public_ip("https://nat64.example/a.gif")
        assert False, "Expected ValueError for NAT64"
    except ValueError:
        pass


def test_p1_lazy_server_import_does_not_create_data_dir(tmp_path: Path):
    import os
    import subprocess

    target_dir = tmp_path / "lazy_never_created"
    env = {**os.environ, "DITOO_DATA_DIR": str(target_dir)}
    script = (
        f"import sys; sys.path.insert(0, {str(STUDIO_DIR)!r}); "
        "import server; "
        "assert 'app' not in server.__dict__"
    )
    proc = subprocess.run([sys.executable, "-X", "utf8", "-c", script], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert not target_dir.exists()
    assert not (target_dir / "library.json").exists()
