"""Offline regression tests for Wave B1 OTA & native hardening fixes."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from nacl.signing import SigningKey

from bootstrap import updater, verify_release


def _sign_manifest(payload: dict) -> tuple[bytes, bytes, str]:
    sk = SigningKey.generate()
    raw = json.dumps(payload).encode("utf-8")
    sig = sk.sign(raw).signature
    return raw, sig, sk.verify_key.encode().hex()


def _base_manifest(**overrides) -> dict:
    data = {
        "product": verify_release.PRODUCT_ID,
        "version": "1.2.3-rc.1",
        "release_sequence": 10,
        "minimum_bootstrap": 1,
        "archive_sha256": "0" * 64,
        "archive_size": 123,
    }
    data.update(overrides)
    return data


def _make_bundle_zip(path: Path, members: dict[str, bytes]) -> tuple[str, int]:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    raw = path.read_bytes()
    return hashlib.sha256(raw).hexdigest(), len(raw)


def test_ota1_rejects_bool_sequence_and_unsafe_version():
    # bool release_sequence rejected (True is an int subclass in Python)
    for bad_seq in (True, False, "10", 10.5, 0, -1):
        raw, sig, pk = _sign_manifest(_base_manifest(release_sequence=bad_seq))
        with pytest.raises(verify_release.VerificationError):
            verify_release.verify_manifest(raw, sig, pubkey_hex=pk, min_sequence=1)

    # Unsafe version strings rejected
    for bad_ver in ("../evil", "1.0/sub", "1.0\\sub", "C:\\x", "C:1.0", "/abs", "1..2", "1.0.", "1.0\n", "", "CON"):
        raw, sig, pk = _sign_manifest(_base_manifest(version=bad_ver))
        with pytest.raises(verify_release.VerificationError):
            verify_release.verify_manifest(raw, sig, pubkey_hex=pk, min_sequence=1)

    # Valid version accepted; strict monotonic sequence rejects replay (seq <= min_sequence)
    raw, sig, pk = _sign_manifest(_base_manifest(version="1.2.3-rc.1", release_sequence=10))
    with pytest.raises(verify_release.VerificationError):
        verify_release.verify_manifest(raw, sig, pubkey_hex=pk, min_sequence=10)
    parsed = verify_release.verify_manifest(raw, sig, pubkey_hex=pk, min_sequence=9)
    assert parsed["version"] == "1.2.3-rc.1"
    assert parsed["release_sequence"] == 10
    raw0, sig0, pk0 = _sign_manifest(_base_manifest(version="1.0.0", release_sequence=1))
    assert verify_release.verify_manifest(raw0, sig0, pubkey_hex=pk0, min_sequence=0)["release_sequence"] == 1


def test_ota3_safe_extract_zip_cleans_only_new_files_on_failure(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    keep = dest / "keep.txt"
    keep.write_text("preexisting", encoding="utf-8")

    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("sub/new.txt", b"hello")
        zf.writestr("../escape.txt", b"nope")

    with pytest.raises(verify_release.VerificationError):
        verify_release.safe_extract_zip(bad_zip, dest)

    assert keep.read_text(encoding="utf-8") == "preexisting"
    assert not (dest / "sub" / "new.txt").exists()
    assert not (dest / "sub").exists()


def _prep_activation_state(tmp_path: Path, version: str = "2.0.0", seq: int = 20):
    root = tmp_path / "state_root"
    cur_dir = root / "versions" / "1.0.0"
    cur_dir.mkdir(parents=True)
    (cur_dir / "server.py").write_text("# cur\n", encoding="utf-8")
    active = {
        "version": "1.0.0",
        "release_sequence": 10,
        "max_seen_sequence": 15,
        "use_root": False,
    }
    updater.write_json_atomic(root / "state" / "active.json", active)

    zp = tmp_path / "bundle.zip"
    sha, size = _make_bundle_zip(zp, {"server.py": b"# new\n", "requirements.txt": b"foo==1.0\n"})
    mp = tmp_path / "release-manifest.json"
    sp = tmp_path / "release-manifest.json.sig"
    manifest = _base_manifest(version=version, release_sequence=seq, archive_sha256=sha, archive_size=size)
    mp.write_text(json.dumps(manifest), encoding="utf-8")
    sp.write_bytes(b"\x00" * 64)
    return root, zp, mp, sp, manifest, active


def test_ota2_first_install_pip_failure_cleans_target_and_marks_rolled_back(tmp_path, monkeypatch):
    root, zp, mp, sp, manifest, active = _prep_activation_state(tmp_path)
    monkeypatch.setattr(updater.verify_release, "verify_manifest", lambda *_a, **_kw: manifest)
    monkeypatch.setattr(updater.verify_release, "verify_archive", lambda *_a, **_kw: None)
    monkeypatch.setattr(updater, "_install_requirements_if_changed", lambda *_a, **_kw: (False, "pip boom"))

    ok, msg = updater.activate_verified_bundle(zp, mp, sp, restart_after=False, root=root)
    assert ok is False
    assert "pip boom" in msg
    assert not (root / "versions" / "2.0.0").exists()
    assert updater.read_json(root / "state" / "transaction.json", {})["state"] == "rolled_back"
    after = updater.read_json(root / "state" / "active.json", {})
    assert after == active
    assert after["max_seen_sequence"] == 15


def test_ota4_wait_pid_exit_timeout_aborts_without_swapping(tmp_path, monkeypatch):
    root, zp, mp, sp, manifest, active = _prep_activation_state(tmp_path)
    spawned: list[object] = []
    monkeypatch.setattr(updater.verify_release, "verify_manifest", lambda *_a, **_kw: manifest)
    monkeypatch.setattr(updater.verify_release, "verify_archive", lambda *_a, **_kw: None)
    monkeypatch.setattr(updater, "_wait_pid_exit", lambda *_a, **_kw: False)
    monkeypatch.setattr(updater, "_spawn_server", lambda *a, **kw: spawned.append((a, kw)))

    ok, _msg = updater.activate_verified_bundle(zp, mp, sp, wait_pid=4242, restart_after=True, root=root)
    assert ok is False
    assert not (root / "versions" / "2.0.0").exists()
    assert (root / "versions" / "2.0.0.staging" / "server.py").exists()
    assert spawned == []
    assert updater.read_json(root / "state" / "active.json", {}) == active


def test_ota3_preserves_existing_file_on_overwrite_and_dir_collision(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    keep = dest / "keep.txt"
    keep.write_text("original-bytes", encoding="utf-8")
    (dest / "collide").mkdir()

    bad_overwrite = tmp_path / "bad_overwrite.zip"
    with zipfile.ZipFile(bad_overwrite, "w") as zf:
        zf.writestr("keep.txt", "corrupted-new-content")
        zf.writestr("../escape.txt", "nope")
    with pytest.raises(verify_release.VerificationError):
        verify_release.safe_extract_zip(bad_overwrite, dest)
    assert keep.read_text(encoding="utf-8") == "original-bytes"
    assert not list(dest.glob("*.tmp"))

    dir_collide = tmp_path / "dir_collide.zip"
    with zipfile.ZipFile(dir_collide, "w") as zf:
        zf.writestr("keep.txt", "updated-content")
        zf.writestr("collide", "file-over-dir")
    with pytest.raises(verify_release.VerificationError):
        verify_release.safe_extract_zip(dir_collide, dest)
    assert keep.read_text(encoding="utf-8") == "original-bytes"
    assert (dest / "collide").is_dir()
    assert not list(dest.glob("*.tmp"))
    assert not list(dest.glob("*.bak"))
