"""Deploy local Ditoo Studio files and shell to %LOCALAPPDATA%\\Programs\\DitooStudio and restart cleanly."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import publish_ditoo_release as pub  # noqa: E402

INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "DitooStudio"
STATE_FILE = Path(os.environ["LOCALAPPDATA"]) / "DitooStudio" / "state" / "active.json"
EXE_PATH = INSTALL_DIR / "DitooStudio.exe"


def stop_ditoo_only() -> None:
    subprocess.run(
        ["taskkill", "/IM", "DitooStudio.exe", "/F", "/T"],
        capture_output=True,
    )
    for _ in range(20):
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq DitooStudio.exe", "/NH"],
            capture_output=True,
            text=True,
        ).stdout
        if "DitooStudio.exe" not in out:
            return
        time.sleep(0.25)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq", type=int, required=True, help="Release sequence number")
    ap.add_argument("--no-restart", action="store_true")
    args = ap.parse_args()

    if not INSTALL_DIR.exists():
        raise SystemExit(f"Install dir missing: {INSTALL_DIR}")
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

    print(f"Stopping DitooStudio.exe (target v{version}, seq={args.seq})...")
    stop_ditoo_only()

    copied = 0
    for rel in pub.UPDATE_FILES:
        src = ROOT / rel
        dst = INSTALL_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1

    built_exe = ROOT / "out" / "ditoo_desktop" / "shell" / "DitooStudio.exe"
    if built_exe.exists() and EXE_PATH.exists():
        shutil.copy2(built_exe, EXE_PATH)
        print("Updated DitooStudio.exe shell.")

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    prev: dict = {}
    if STATE_FILE.exists():
        try:
            prev = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    active = {
        "version": version,
        "previous_version": prev.get("version", ""),
        "previous_use_root": prev.get("use_root", True),
        "previous_release_sequence": prev.get("release_sequence", 0),
        "release_sequence": args.seq,
        "max_seen_sequence": max(int(prev.get("max_seen_sequence", 0)), args.seq),
        "use_root": True,
        "updated_at": time.time(),
    }
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(active, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)
    print(f"Copied {copied} UPDATE_FILES, updated {STATE_FILE}.")

    if args.no_restart:
        return
    ps_cmd = (
        f"Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
        f"-Arguments @{{ CommandLine = '\"{EXE_PATH}\"'; CurrentDirectory = '{INSTALL_DIR}' }}"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    print("Launch rc:", res.returncode)
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip())


if __name__ == "__main__":
    main()
