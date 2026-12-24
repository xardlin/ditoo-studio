"""Stable immutable launcher for Ditoo Studio (Windows).

Owns single-instance mutex, port discovery, child server healthcheck,
browser opening AFTER readiness, and offline recovery menu (repair.bat).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
import webbrowser
from pathlib import Path

BOOTSTRAP_DIR = Path(__file__).resolve().parent
APP_ROOT = BOOTSTRAP_DIR.parent
if str(BOOTSTRAP_DIR) not in sys.path:
    sys.path.insert(0, str(BOOTSTRAP_DIR))

import updater  # noqa: E402

MUTEX_NAME = "Local\\DitooStudioInstanceMutex"
STATE_ROOT = updater.STATE_ROOT


def _acquire_mutex():
    if os.name != "nt":
        return None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = k32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        if handle:
            k32.CloseHandle(handle)
        return False
    return handle


def _pick_free_port(start: int = 18787) -> int:
    for p in range(start, start + 10):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError(f"Нет свободного порта в диапазоне {start}..{start + 9}")


def _find_running_port(start: int = 18787) -> int | None:
    for p in range(start, start + 10):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/health", timeout=0.4) as r:
                if r.status == 200:
                    data = json.loads(r.read().decode("utf-8"))
                    if data.get("application") == "ditoo-studio":
                        return p
        except Exception:
            continue
    return None


def _python_exe() -> str:
    return updater.resolve_python_exe(APP_ROOT, windowless=False)


EXIT_UPDATE = 42


def _run_server(open_browser: bool = True, preferred_port: int = 18787) -> int:
    mutex = _acquire_mutex()
    if mutex is False:
        existing = _find_running_port(preferred_port)
        if existing and open_browser:
            webbrowser.open(f"http://127.0.0.1:{existing}")
        print(f"Ditoo Studio уже запущен (порт {existing or '?'}).")
        return 0

    port = _pick_free_port(preferred_port)
    browser_opened = False
    rollback_tried = False
    try:
        while True:
            active = updater.load_active(STATE_ROOT, APP_ROOT)
            version = str(active.get("version", "1.0.0"))
            use_root = bool(active.get("use_root", False))
            srv_dir = updater.server_dir_for(version, STATE_ROOT, use_root=use_root, app_root=APP_ROOT)
            server_py = srv_dir / "server.py"
            if not server_py.exists():
                print(f"[ОШИБКА] Не найден {server_py}. Запустите repair.bat")
                return 1

            inst_id = uuid.uuid4().hex[:12]
            env = os.environ.copy()
            env["DITOO_APP_ROOT"] = str(APP_ROOT)
            env["DITOO_STATE_ROOT"] = str(STATE_ROOT)
            env["DITOO_DATA_DIR"] = str(STATE_ROOT / "data")
            env["DITOO_VERSION"] = version
            env["DITOO_INSTANCE_ID"] = inst_id
            env["DITOO_PORT"] = str(port)
            env["DITOO_SUPERVISED"] = "1"
            env["PYTHONUTF8"] = "1"

            cmd = [_python_exe(), "-X", "utf8", str(server_py)]
            log_dir = STATE_ROOT / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            server_log = log_dir / "server.log"
            if server_log.exists() and server_log.stat().st_size > 2 * 1024 * 1024:
                os.replace(server_log, log_dir / "server.log.old")
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            log_fh = server_log.open("ab")
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(srv_dir),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                    close_fds=True,
                    creationflags=flags,
                )
            finally:
                log_fh.close()

            ready = updater._healthcheck(port, version, inst_id, timeout=25.0)
            if ready:
                url = f"http://127.0.0.1:{port}"
                updater.write_json_atomic(
                    STATE_ROOT / "state" / "runtime.json",
                    {"port": port, "url": url, "version": version, "instance_id": inst_id, "pid": proc.pid, "ts": time.time()},
                )
                print(f"Ditoo Studio v{version} запущен: {url}", flush=True)
                if open_browser and not browser_opened:
                    webbrowser.open(url)
                    browser_opened = True
            else:
                print(f"[ВНИМАНИЕ] Сервер v{version} не ответил на /api/health за 25с.")
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=6)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                if active.get("previous_version") and not rollback_tried:
                    rollback_tried = True
                    rb_ok, rb_msg = updater.rollback_previous(STATE_ROOT)
                    print(f"[ОТКАТ] {rb_msg}")
                    if rb_ok:
                        continue
                return 1

            try:
                rc = proc.wait()
            except KeyboardInterrupt:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return 0

            if rc == EXIT_UPDATE:
                print("[Ditoo Studio] Установка обновления…")
                ok, msg = updater.apply_from_github(port=port, restart_after=False)
                print(f"[Ditoo Studio] {msg}")
                continue
            return rc
    finally:
        if mutex and os.name == "nt":
            ctypes.windll.kernel32.CloseHandle(mutex)


def _repair_menu() -> int:
    print("=== Ditoo Studio — Восстановление ===")
    print("[1] Вернуть предыдущую рабочую версию (без интернета)")
    print("[2] Скачать и установить последнее обновление с GitHub")
    print("[3] Установить обновление из локального файла .zip")
    print("[4] Сохранить диагностику в файл")
    choice = input("Выберите пункт (1-4): ").strip()
    if choice == "1":
        ok, msg = updater.rollback_previous()
        print(msg)
        return 0 if ok else 1
    if choice == "2":
        ok, msg = updater.apply_from_github()
        print(msg)
        return 0 if ok else 1
    if choice == "3":
        zp = input("Путь к файлу ditoo-studio-vX.Y.Z.zip: ").strip().strip('"')
        ok, msg = updater.apply_local_bundle(Path(zp))
        print(msg)
        return 0 if ok else 1
    if choice == "4":
        out = STATE_ROOT / "logs" / "repair_diagnostics.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        info = {
            "active": updater.load_active(STATE_ROOT, APP_ROOT),
            "last_update": updater.read_json(STATE_ROOT / "state" / "last_update.json", {}),
            "tx": updater.read_json(STATE_ROOT / "state" / "transaction.json", {}),
            "python": sys.version,
        }
        out.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Сохранено в {out}")
        return 0
    print("Отмена.")
    return 0


def _create_desktop_shortcut() -> bool:
    if os.name != "nt":
        return False
    vbs_q = str(APP_ROOT / "bootstrap" / "start-gui.vbs").replace("'", "''")
    root_q = str(APP_ROOT).replace("'", "''")
    ico = APP_ROOT / "docs" / "assets" / "ditoo-studio.ico"
    ico_q = str(ico).replace("'", "''")
    ps = (
        "$sh = New-Object -ComObject WScript.Shell; "
        "$lnk = $sh.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\\Ditoo Studio.lnk'); "
        "$lnk.TargetPath = 'wscript.exe'; "
        f"$lnk.Arguments = '\"{vbs_q}\"'; "
        f"$lnk.WorkingDirectory = '{root_q}'; "
        + (f"$lnk.IconLocation = '{ico_q}'; " if ico.exists() else "")
        + "$lnk.Save()"
    )
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, creationflags=flags)
    return res.returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--repair", action="store_true")
    ap.add_argument("--create-shortcut", action="store_true")
    ap.add_argument("--port", type=int, default=18787)
    args = ap.parse_args()
    if args.create_shortcut:
        ok = _create_desktop_shortcut()
        print("OK" if ok else "FAILED")
        raise SystemExit(0 if ok else 1)
    if args.repair:
        raise SystemExit(_repair_menu())
    raise SystemExit(_run_server(open_browser=not args.no_browser, preferred_port=args.port))


if __name__ == "__main__":
    main()
