"""Deploy local Ditoo Studio files and shell to %LOCALAPPDATA%\\Programs\\DitooStudio and restart cleanly."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import secrets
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


def _parse_tasklist_pids(output: str, image_name: str = "DitooStudio.exe") -> list[str]:
    pids: list[str] = []
    target = image_name.lower()
    for row in csv.reader(output.splitlines()):
        if len(row) >= 2 and row[0].strip().lower() == target:
            pids.append(row[1].strip())
    return pids


def _find_pids_by_path(exe_path: Path) -> list[str]:
    target = os.path.normcase(str(exe_path.resolve()))
    name = exe_path.name.replace("'", "''")
    ps = (
        f"Get-CimInstance Win32_Process -Filter \"Name='{name}'\" | "
        "Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if res.returncode != 0 or not res.stdout.strip():
        return []
    try:
        raw = json.loads(res.stdout)
    except json.JSONDecodeError:
        return []
    rows = raw if isinstance(raw, list) else [raw]
    pids: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ep = row.get("ExecutablePath")
        pid = row.get("ProcessId")
        if ep and pid is not None and os.path.normcase(str(Path(ep).resolve())) == target:
            pids.append(str(pid))
    return pids


def stop_ditoo_only(exe_path: Path = EXE_PATH) -> None:
    for pid in _find_pids_by_path(exe_path):
        subprocess.run(["taskkill", "/PID", pid, "/F", "/T"], capture_output=True)
    pids: list[str] = []
    for _ in range(40):
        pids = _find_pids_by_path(exe_path)
        if not pids:
            return
        time.sleep(0.25)
    pid_info = ", ".join(pids) if pids else "unknown"
    raise SystemExit(f"DitooStudio.exe still running (PID: {pid_info}) — aborting deploy before copy")


def sync_requirements(rt_py: Path, req_path: Path) -> None:
    if not req_path.exists():
        raise SystemExit(f"Requirements file missing: {req_path}")
    if not rt_py.exists():
        raise SystemExit(f"Bundled runtime Python missing: {rt_py}")
    sha = hashlib.sha256(req_path.read_bytes()).hexdigest()
    stamp_path = rt_py.parent / ".req_sha256"
    if stamp_path.exists():
        try:
            current = stamp_path.read_text(encoding="utf-8").strip()
        except OSError:
            current = ""
        if current == sha:
            return
    uv_bin = shutil.which("uv")
    if not uv_bin:
        raise SystemExit("uv executable not found on PATH — aborting requirements sync")
    print(f"Syncing requirements into {rt_py} (sha256={sha[:12]}...)...")
    res = subprocess.run(
        [uv_bin, "pip", "install", "--python", str(rt_py), "--break-system-packages", "-r", str(req_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise SystemExit(
            f"uv pip install failed (rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
        )
    tmp = stamp_path.with_name(f"{stamp_path.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}")
    tmp.write_text(sha + "\n", encoding="utf-8")
    os.replace(tmp, stamp_path)
    print(f"Updated {stamp_path}.")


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

    sync_requirements(INSTALL_DIR / "runtime" / "python.exe", ROOT / "requirements.txt")

    copied = 0
    for rel in pub.UPDATE_FILES:
        src = ROOT / rel
        dst = INSTALL_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1

    for rel in pub.PORTABLE_EXTRAS:
        src = ROOT / rel
        dst = INSTALL_DIR / rel
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1

    built_exe = ROOT / "out" / "ditoo_desktop" / "shell" / "DitooStudio.exe"
    if not built_exe.exists():
        print(
            f"WARNING: fresh built shell exe not found at {built_exe}; keeping existing installed DitooStudio.exe",
            file=sys.stderr,
        )
    elif EXE_PATH.exists():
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
    tmp = STATE_FILE.with_name(f"{STATE_FILE.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}")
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
