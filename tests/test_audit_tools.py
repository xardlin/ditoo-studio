"""Offline mocked regression tests for Wave B1 tool fixes."""
from __future__ import annotations

import importlib.util
import io
import json
import logging
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_tool(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _point_bot_dir(mod, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(mod, "FILES_DIR", tmp_path / "files")
    monkeypatch.setattr(mod, "TICKETS_DIR", tmp_path / "tickets")
    monkeypatch.setattr(mod, "TICKETS_FILE", tmp_path / "tickets.json")
    monkeypatch.setattr(mod, "SUBS_FILE", tmp_path / "subscribers.json")
    monkeypatch.setattr(mod, "OFFSET_FILE", tmp_path / "offset.txt")


def test_tool1_redacts_exc_info_exc_text_and_urllib3_child():
    bot = _load_tool("ditoo_feedback_bot")
    secret = "123456:ABC_def-789"
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    old_level = root.level
    root.setLevel(logging.INFO)
    try:
        bot._install_redacting_formatters(root)
        # 1. exc_info traceback
        try:
            raise RuntimeError(f"boom https://api.telegram.org/bot{secret}/getUpdates")
        except RuntimeError:
            logging.getLogger("ditoo.bot").exception("failed")
        # 2. cached exc_text
        rec = logging.LogRecord("ditoo.bot", logging.ERROR, __file__, 1, "cached", (), None)
        rec.exc_text = f"Trace /bot{secret}/sendMessage"
        logging.getLogger("ditoo.bot").handle(rec)
        # 3. propagated urllib3 child logger
        logging.getLogger("urllib3.connectionpool").warning(
            "POST https://api.telegram.org/bot%s/getFile", secret
        )
        out = buf.getvalue()
        assert secret not in out
        assert out.count("/bot<REDACTED>/") >= 3
        assert rec.exc_text == f"Trace /bot{secret}/sendMessage"
    finally:
        root.removeHandler(handler)
        root.setLevel(old_level)


def test_tool2_offset_preserved_on_oserror_and_advances_on_malformed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    bot = _load_tool("ditoo_feedback_bot")
    _point_bot_dir(bot, tmp_path, monkeypatch)
    seen: list[int] = []

    def _boom(msg):
        seen.append(msg["message_id"])
        raise OSError("SMB offline")

    monkeypatch.setattr(bot, "_handle_message", _boom)
    updates = [
        {"update_id": 10, "message": {"chat": {"id": 1}, "message_id": 100, "text": "a"}},
        {"update_id": 11, "message": {"chat": {"id": 1}, "message_id": 101, "text": "b"}},
    ]
    assert bot._process_updates(updates, 10) == 10
    assert seen == [100]
    assert not bot.OFFSET_FILE.exists()

    malformed = [
        "not-a-dict",
        {"update_id": 12, "message": "not-a-dict"},
    ]
    assert bot._process_updates(malformed, 10) == 13
    assert bot.OFFSET_FILE.read_text(encoding="utf-8") == "13"


def test_tool3_dedupe_before_download_and_case_insensitive_callback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    bot = _load_tool("ditoo_feedback_bot")
    _point_bot_dir(bot, tmp_path, monkeypatch)
    bot.TICKETS_DIR.mkdir(parents=True)
    bot._save_ticket({"id": "AbC123", "kind": "bug", "status": "open", "chat_id": 42, "message_id": 7, "created_at": 1})

    downloaded = []
    monkeypatch.setattr(bot, "_download_tg_file", lambda *a: downloaded.append(a) or "x.jpg")
    monkeypatch.setattr(bot, "_tg", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(bot, "_send", lambda *a, **kw: {"ok": True})

    bot._create_ticket({"chat": {"id": 42}, "message_id": 7, "photo": [{"file_id": "f1"}]}, "bug", "dup")
    assert downloaded == []

    bot._handle_callback({"id": "cb1", "data": "t_done:abc123", "from": {"id": bot.OWNER_CHAT_ID}})
    saved = json.loads((bot.TICKETS_DIR / "AbC123.json").read_text(encoding="utf-8"))
    assert saved["status"] == "done"
    assert sorted(p.name for p in bot.TICKETS_DIR.glob("*.json")) == ["AbC123.json"]


def test_tool4_corrupt_ticket_note_and_non_dict_subscribers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    bugs = _load_tool("ditoo_bugs")
    tdir = tmp_path / "tickets"
    tdir.mkdir()
    (tdir / "bad.json").write_text("{broken", encoding="utf-8")
    (tdir / "ok.json").write_text(json.dumps({"id": "a1b2c3", "status": "open", "created_at": 5}), encoding="utf-8")
    (tdir / "dup1.json").write_text(json.dumps({"id": "DdEe11", "status": "open", "created_at": 6}), encoding="utf-8")
    (tdir / "dup2.json").write_text(json.dumps({"id": "ddee11", "status": "open", "created_at": 7}), encoding="utf-8")

    items, paths = bugs._load_all_tickets(tmp_path)
    assert [it["id"] for it in items] == ["a1b2c3", "DdEe11", "ddee11"]
    assert paths["ddee11"].name == "dup1.json"
    err = capsys.readouterr().err
    assert "Warning:" in err

    # Non-dict subscribers.json handled safely in announce
    (tmp_path / "subscribers.json").write_text("[]", encoding="utf-8")
    with patch.object(sys, "argv", ["ditoo_bugs.py", "--data-dir", str(tmp_path), "announce", "hi"]):
        bugs.main()
    assert "Announced to 0 subscriber(s)." in capsys.readouterr().out

    # /bugdone persists note in ditoo_feedback_bot
    bot = _load_tool("ditoo_feedback_bot")
    _point_bot_dir(bot, tmp_path, monkeypatch)
    monkeypatch.setattr(bot, "_send", lambda *a, **kw: {"ok": True})
    bot._handle_message({"chat": {"id": bot.OWNER_CHAT_ID}, "text": "/bugdone A1B2C3 fixed crash"})
    updated = json.loads((tdir / "ok.json").read_text(encoding="utf-8"))
    assert updated["status"] == "done"
    assert updated["note"] == "fixed crash"


def test_tool5_dry_run_does_not_mutate_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from nacl.signing import SigningKey

    pub = _load_tool("publish_ditoo_release")
    sk = SigningKey.generate()
    key_file = tmp_path / "ed25519.key"
    key_file.write_text(sk.encode().hex(), encoding="utf-8")
    ver_file = tmp_path / "VERSION"
    ver_file.write_text("1.2.3\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("pynacl\n", encoding="utf-8")

    monkeypatch.setattr(pub, "APP_DIR", tmp_path)
    monkeypatch.setattr(pub, "DIST_DIR", tmp_path / "dist")
    monkeypatch.setattr(pub, "KEY_FILE", key_file)
    monkeypatch.setattr(pub, "UPDATE_FILES", ["VERSION", "requirements.txt"])

    pub.build_release("9.9.9", 99, "dry", dry_run=True, build_portable=False)
    assert ver_file.read_text(encoding="utf-8") == "1.2.3\n"


def _make_existing_release(out_dir: Path, sk, version: str = "1.9.1", seq: int = 12, zip_bytes: bytes = b"zip-ok"):
    import hashlib

    out_dir.mkdir(parents=True, exist_ok=True)
    upd = out_dir / f"ditoo-studio-v{version}.zip"
    upd.write_bytes(zip_bytes)
    (out_dir / f"DitooStudio-v{version}-Windows-Portable.zip").write_bytes(b"port")
    (out_dir / f"DitooStudio-Setup-v{version}.exe").write_bytes(b"setup")
    manifest = {
        "product": "ditoo-studio",
        "version": version,
        "release_sequence": seq,
        "archive_sha256": hashlib.sha256(zip_bytes).hexdigest(),
        "archive_size": len(zip_bytes),
        "minimum_bootstrap": 1,
    }
    mb = json.dumps(manifest).encode("utf-8")
    sig = sk.sign(mb).signature
    (out_dir / "release-manifest.json").write_bytes(mb)
    (out_dir / "release-manifest.json.sig").write_bytes(sig)
    names = [
        upd.name,
        "release-manifest.json",
        "release-manifest.json.sig",
        f"DitooStudio-v{version}-Windows-Portable.zip",
        f"DitooStudio-Setup-v{version}.exe",
    ]
    sums = [f"{hashlib.sha256((out_dir / n).read_bytes()).hexdigest()}  {n}" for n in names]
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return sk.verify_key.encode().hex(), names


def test_tool5_publish_existing_ed25519_verification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import hashlib
    import subprocess
    from nacl.signing import SigningKey

    pub = _load_tool("publish_ditoo_release")
    sk = SigningKey.generate()
    gh_calls: list[list[str]] = []
    monkeypatch.setattr(
        pub.subprocess,
        "run",
        lambda cmd, **_kw: gh_calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr=""),
    )

    ok_dir = tmp_path / "ok"
    pk, _names = _make_existing_release(ok_dir, sk, "1.9.1", 12)
    pub.publish_existing(ok_dir, "1.9.1", "notes", expected_seq=12, pubkey_hex=pk, dry_run=True)
    assert gh_calls == []
    pub.publish_existing(ok_dir, "1.9.1", "notes", expected_seq=12, pubkey_hex=pk, dry_run=False)
    assert len(gh_calls) == 1

    # Bad signature rejected before gh
    bad_sig_dir = tmp_path / "bad_sig"
    pk, names = _make_existing_release(bad_sig_dir, sk, "1.9.1", 12)
    sig_p = bad_sig_dir / "release-manifest.json.sig"
    raw_sig = sig_p.read_bytes()
    sig_p.write_bytes(bytes([raw_sig[0] ^ 0xFF]) + raw_sig[1:])
    sums = [f"{hashlib.sha256((bad_sig_dir / n).read_bytes()).hexdigest()}  {n}" for n in names]
    (bad_sig_dir / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        pub.publish_existing(bad_sig_dir, "1.9.1", "notes", expected_seq=12, pubkey_hex=pk)

    # Version mismatch, seq mismatch, and tampered zip (even with updated SHA256SUMS) rejected before gh
    with pytest.raises(SystemExit):
        pub.publish_existing(ok_dir, "1.9.1", "notes", expected_seq=13, pubkey_hex=pk)
    ver_dir = tmp_path / "bad_ver"
    pk, _names = _make_existing_release(ver_dir, sk, "1.9.2", 12)
    (ver_dir / "ditoo-studio-v1.9.1.zip").write_bytes((ver_dir / "ditoo-studio-v1.9.2.zip").read_bytes())
    (ver_dir / "DitooStudio-v1.9.1-Windows-Portable.zip").write_bytes(b"port")
    (ver_dir / "DitooStudio-Setup-v1.9.1.exe").write_bytes(b"setup")
    n1 = ["ditoo-studio-v1.9.1.zip", "release-manifest.json", "release-manifest.json.sig", "DitooStudio-v1.9.1-Windows-Portable.zip", "DitooStudio-Setup-v1.9.1.exe"]
    (ver_dir / "SHA256SUMS.txt").write_text("\n".join(f"{hashlib.sha256((ver_dir / n).read_bytes()).hexdigest()}  {n}" for n in n1) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        pub.publish_existing(ver_dir, "1.9.1", "notes", expected_seq=12, pubkey_hex=pk)

    zip_dir = tmp_path / "bad_zip"
    pk, names = _make_existing_release(zip_dir, sk, "1.9.1", 12)
    (zip_dir / "ditoo-studio-v1.9.1.zip").write_bytes(b"tampered")
    (zip_dir / "SHA256SUMS.txt").write_text("\n".join(f"{hashlib.sha256((zip_dir / n).read_bytes()).hexdigest()}  {n}" for n in names) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        pub.publish_existing(zip_dir, "1.9.1", "notes", expected_seq=12, pubkey_hex=pk)
    assert len(gh_calls) == 1
