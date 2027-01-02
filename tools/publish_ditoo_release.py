"""Build, Ed25519-sign, and publish a Ditoo Studio release to GitHub (xardlin/ditoo-studio).

Usage:
    python -X utf8 tools/publish_ditoo_release.py --version 1.0.0 --seq 1 --notes "Первый релиз" [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from nacl.signing import SigningKey

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT
DIST_DIR = ROOT / "out" / "ditoo_releases"
KEY_FILE = ROOT / ".secrets" / "ditoo_release_ed25519.key"
REPO = "xardlin/ditoo-studio"

UPDATE_FILES = [
    "VERSION",
    "net_guard.py",
    "protocol.py",
    "ble_manager.py",
    "themes.py",
    "themes_extra.py",
    "themes_github.py",
    "themes_glam.py",
    "media_import.py",
    "weather_text.py",
    "scenes.py",
    "now_playing.py",
    "notifications.py",
    "diagnostics.py",
    "discover.py",
    "discover_providers.py",
    "server.py",
    "requirements.txt",
    "THIRD_PARTY_NOTICES.md",
    "static/index.html",
    "static/style.css",
    "static/app.js",
    "static/painter.js",
    "assets/weather_hd/clear-day.png",
    "assets/weather_hd/clear-night.png",
    "assets/weather_hd/partly-cloudy-day.png",
    "assets/weather_hd/partly-cloudy-night.png",
    "assets/weather_hd/cloudy.png",
    "assets/weather_hd/rain.png",
    "assets/weather_hd/snow.png",
    "assets/weather_hd/fog.png",
    "assets/weather_hd/wind.png",
    "assets/weather_hd/raspberry.png",
    "assets/gifs/sailor_usagi.gif",
    "assets/gifs/sailor_luna.gif",
    "assets/gifs/sailor_brooch.gif",
    "assets/gifs/sailor_wand.gif",
    "assets/gifs/bratz_lips.gif",
    "assets/gifs/bratz_doll.gif",
    "assets/gifs/bratz_crown.gif",
    "assets/gifs/bratz_bag.gif",
]

PORTABLE_EXTRAS = [
    "install.bat",
    "start.bat",
    "update.bat",
    "repair.bat",
    "autostart-enable.bat",
    "autostart-disable.bat",
    "README.md",
    "README.txt",
    "LICENSE",
    "bootstrap/verify_release.py",
    "bootstrap/updater.py",
    "bootstrap/launcher.py",
    "bootstrap/start-hidden.vbs",
    "bootstrap/start-gui.vbs",
    "docs/assets/ditoo-studio-avatar.png",
    "docs/assets/ditoo-studio.ico",
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_uv() -> Path | None:
    which = shutil.which("uv")
    return Path(which) if which else None


def build_release(version: str, seq: int, notes: str, dry_run: bool = False, build_portable: bool = True) -> Path:
    if not KEY_FILE.exists():
        raise SystemExit(f"Signing key missing: {KEY_FILE}")
    sk = SigningKey(bytes.fromhex(KEY_FILE.read_text(encoding="utf-8").strip()))

    if not dry_run:
        (APP_DIR / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    out_dir = DIST_DIR / f"v{version}"
    if not dry_run and (out_dir / f"DitooStudio-Setup-v{version}.exe").exists():
        raise SystemExit(
            f"Refusing to overwrite desktop release in {out_dir}. "
            "Use --publish-existing to upload the built artifacts intact."
        )
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Signed update archive (code only — small ~20-40 KB)
    upd_zip = out_dir / f"ditoo-studio-v{version}.zip"
    with zipfile.ZipFile(upd_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in UPDATE_FILES:
            src = APP_DIR / rel
            if not src.exists():
                raise SystemExit(f"Missing required file: {src}")
            zf.write(src, arcname=rel)

    manifest = {
        "product": "ditoo-studio",
        "version": version,
        "release_sequence": seq,
        "archive_name": upd_zip.name,
        "archive_sha256": _sha256(upd_zip),
        "archive_size": upd_zip.stat().st_size,
        "requirements_sha256": _sha256(APP_DIR / "requirements.txt"),
        "minimum_bootstrap": 1,
        "notes": notes,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_path = out_dir / "release-manifest.json"
    manifest_path.write_bytes(manifest_bytes)

    sig = sk.sign(manifest_bytes).signature
    sig_path = out_dir / "release-manifest.json.sig"
    sig_path.write_bytes(sig)

    # 2. Full Windows portable archive (includes bootstrap + optional uv.exe)
    port_zip = out_dir / f"DitooStudio-v{version}-Windows-Portable.zip"
    if build_portable:
        uv_bin = _find_uv()
        with zipfile.ZipFile(port_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in UPDATE_FILES + PORTABLE_EXTRAS:
                src = APP_DIR / rel
                if src.exists():
                    zf.write(src, arcname=f"DitooStudio/{rel}")
            if uv_bin and uv_bin.exists():
                zf.write(uv_bin, arcname="DitooStudio/bootstrap/uv.exe")
            zf.write(manifest_path, arcname="DitooStudio/state/initial-manifest.json")
            initial_active = json.dumps(
                {
                    "version": version,
                    "previous_version": "",
                    "release_sequence": seq,
                    "use_root": True,
                },
                ensure_ascii=False,
                indent=2,
            )
            zf.writestr("DitooStudio/state/active.json", initial_active)
        sum_files = (upd_zip, manifest_path, sig_path, port_zip)
    else:
        sum_files = (upd_zip, manifest_path, sig_path)

    sums = "\n".join(
        f"{_sha256(p)}  {p.name}" for p in sum_files
    ) + "\n"
    sums_path = out_dir / "SHA256SUMS.txt"
    sums_path.write_text(sums, encoding="utf-8")

    print(f"Built v{version} (seq={seq}) in {out_dir}")
    print(f"  {upd_zip.name}: {upd_zip.stat().st_size:,} B")
    if build_portable:
        print(f"  {port_zip.name}: {port_zip.stat().st_size:,} B")

    if dry_run:
        return out_dir

    tag = f"v{version}"
    cmd = [
        "gh", "release", "create", tag,
        str(upd_zip), str(manifest_path), str(sig_path), str(port_zip), str(sums_path),
        "--repo", REPO,
        "--title", f"Ditoo Studio {tag}",
        "--notes", notes,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        print(res.stdout, res.stderr, file=sys.stderr)
        raise SystemExit(res.returncode)
    print(res.stdout.strip())
    return out_dir


def publish_existing(
    out_dir: Path,
    version: str,
    notes: str,
    *,
    expected_seq: int | None = None,
    pubkey_hex: str | None = None,
    dry_run: bool = False,
) -> Path:
    expected = [
        f"ditoo-studio-v{version}.zip",
        "release-manifest.json",
        "release-manifest.json.sig",
        f"DitooStudio-v{version}-Windows-Portable.zip",
        f"DitooStudio-Setup-v{version}.exe",
    ]
    sums_path = out_dir / "SHA256SUMS.txt"
    missing = [fn for fn in expected + ["SHA256SUMS.txt"] if not (out_dir / fn).exists()]
    if missing:
        raise SystemExit(f"Missing release artifacts in {out_dir}: {', '.join(missing)}")
    recorded: dict[str, str] = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            recorded[parts[1].strip()] = parts[0].strip().lower()
    for fn in expected:
        if fn not in recorded:
            raise SystemExit(f"{fn} missing from SHA256SUMS.txt")
        actual = _sha256(out_dir / fn).lower()
        if actual != recorded[fn]:
            raise SystemExit(f"SHA-256 mismatch for {fn}: {actual} vs {recorded[fn]}")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from bootstrap import verify_release

    try:
        manifest = verify_release.verify_manifest(
            (out_dir / "release-manifest.json").read_bytes(),
            (out_dir / "release-manifest.json.sig").read_bytes(),
            pubkey_hex=pubkey_hex or verify_release.PUBKEY_HEX,
        )
        if manifest["version"] != version:
            raise verify_release.VerificationError(f"Версия манифеста {manifest['version']!r} != {version!r}")
        if expected_seq is not None and int(manifest["release_sequence"]) != expected_seq:
            raise verify_release.VerificationError(f"release_sequence {manifest['release_sequence']} != {expected_seq}")
        verify_release.verify_archive(out_dir / f"ditoo-studio-v{version}.zip", manifest)
    except verify_release.VerificationError as exc:
        raise SystemExit(f"Release Ed25519 verification failed: {exc}") from exc
    if dry_run:
        return out_dir
    tag = f"v{version}"
    assets = [str(out_dir / fn) for fn in expected] + [str(sums_path)]
    cmd = [
        "gh", "release", "create", tag,
        *assets,
        "--repo", REPO,
        "--title", f"Ditoo Studio {tag}",
        "--notes", notes,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        print(res.stdout, res.stderr, file=sys.stderr)
        raise SystemExit(res.returncode)
    print(res.stdout.strip())
    return out_dir


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--seq", type=int, required=True)
    ap.add_argument("--notes", default="Обновление Ditoo Studio")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--publish-existing", action="store_true", help="Verify SHA256SUMS and upload existing desktop artifacts without rebuilding")
    args = ap.parse_args()
    if args.publish_existing:
        publish_existing(DIST_DIR / f"v{args.version}", args.version, args.notes, expected_seq=args.seq, dry_run=args.dry_run)
    else:
        build_release(args.version, args.seq, args.notes, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
