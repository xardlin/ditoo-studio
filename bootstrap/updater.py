"""Transactional Ed25519-verified updater for Ditoo Studio.

Never overwrites running code in-place and never touches data/.
Stages new releases into versions/<ver>/, updates .venv only when
requirements.txt changes, verifies /api/health, and auto-rolls back on failure.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

BOOTSTRAP_DIR = Path(__file__).resolve().parent
APP_ROOT = BOOTSTRAP_DIR.parent
if str(BOOTSTRAP_DIR) not in sys.path:
    sys.path.insert(0, str(BOOTSTRAP_DIR))

import verify_release  # noqa: E402


def resolve_state_root(app_root: Path = APP_ROOT) -> Path:
    env = os.environ.get("DITOO_STATE_ROOT", "").strip()
    if env:
        return Path(env).resolve()
    if (app_root / "portable.marker").exists() or (app_root / ".venv").exists():
        return app_root
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        return Path(local_app) / "DitooStudio"
    return app_root


STATE_ROOT = resolve_state_root(APP_ROOT)
STATE_DIR = STATE_ROOT / "state"
VERSIONS_DIR = STATE_ROOT / "versions"
DATA_DIR = STATE_ROOT / "data"
LOGS_DIR = STATE_ROOT / "logs"
ACTIVE_FILE = STATE_DIR / "active.json"
TX_FILE = STATE_DIR / "transaction.json"
LAST_UPDATE_FILE = STATE_DIR / "last_update.json"
GITHUB_REPO = "xardlin/ditoo-studio"
ALLOWED_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val or 0)
    except (TypeError, ValueError):
        return default


def _prune_versions(root: Path, keep_versions: set[str]) -> None:
    vdir = root / "versions"
    if not vdir.exists():
        return
    for child in vdir.iterdir():
        if not child.is_dir():
            continue
        if child.name in keep_versions:
            continue
        try:
            shutil.rmtree(child, ignore_errors=True)
        except OSError:
            pass


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def file_sha256(path: Path) -> str:
    if not path.exists():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_ver(ver: str) -> tuple[int, ...]:
    parts = []
    for tok in str(ver or "0").lstrip("vV").split("."):
        digits = "".join(ch for ch in tok if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or [0])


def resolve_python_exe(app_root: Path = APP_ROOT, windowless: bool = False) -> str:
    cands = (
        [app_root / "runtime" / "pythonw.exe", app_root / "runtime" / "python.exe", app_root / ".venv" / "Scripts" / "pythonw.exe", app_root / ".venv" / "Scripts" / "python.exe"]
        if windowless
        else [app_root / "runtime" / "python.exe", app_root / ".venv" / "Scripts" / "python.exe"]
    )
    for c in cands:
        if c.exists():
            return str(c)
    return sys.executable


def load_active(root: Path = STATE_ROOT, app_root: Path = APP_ROOT) -> dict[str, Any]:
    ver_file = app_root / "VERSION"
    bundled_ver = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else "1.0.0"
    init_manifest = read_json(app_root / "state" / "initial-manifest.json", {})
    bundled_seq = _safe_int(init_manifest.get("release_sequence"), 0) if isinstance(init_manifest, dict) else 0
    active = read_json(root / "state" / "active.json", {})
    if isinstance(active, dict) and active.get("version"):
        act_ver = str(active["version"])
        use_root = bool(active.get("use_root", False))
        act_ok = use_root or ((root / "versions" / act_ver / "server.py").exists())
        act_seq = _safe_int(active.get("release_sequence"), 0)
        persisted_max = _safe_int(active.get("max_seen_sequence"), act_seq)
        blocked_bundled = str(active.get("blocked_bundled_version") or "").strip()
        if act_ok and blocked_bundled and blocked_bundled == bundled_ver:
            active["max_seen_sequence"] = max(bundled_seq, act_seq, persisted_max)
            return active
        if act_ok and _parse_ver(act_ver) >= _parse_ver(bundled_ver):
            active["max_seen_sequence"] = max(bundled_seq, act_seq, persisted_max)
            if blocked_bundled and _parse_ver(bundled_ver) > _parse_ver(blocked_bundled):
                active["blocked_bundled_version"] = ""
            return active
        if act_ok:
            if use_root:
                # Setup overwrote app_root binaries; do not advertise the old version as rollback-able.
                return {
                    "version": bundled_ver,
                    "previous_version": "",
                    "previous_use_root": False,
                    "previous_release_sequence": 0,
                    "release_sequence": max(bundled_seq, act_seq),
                    "max_seen_sequence": max(bundled_seq, act_seq, persisted_max),
                    "use_root": True,
                    "blocked_bundled_version": "",
                }
            return {
                "version": bundled_ver,
                "previous_version": act_ver,
                "previous_use_root": False,
                "previous_release_sequence": act_seq,
                "release_sequence": max(bundled_seq, act_seq),
                "max_seen_sequence": max(bundled_seq, act_seq, persisted_max),
                "use_root": True,
                "blocked_bundled_version": "",
            }
    fallback_max = bundled_seq
    if isinstance(active, dict):
        fallback_max = max(
            fallback_max,
            _safe_int(active.get("release_sequence"), 0),
            _safe_int(active.get("max_seen_sequence"), 0),
        )
    return {
        "version": bundled_ver,
        "previous_version": "",
        "previous_release_sequence": 0,
        "release_sequence": bundled_seq,
        "max_seen_sequence": fallback_max,
        "use_root": True,
        "blocked_bundled_version": "",
    }


def server_dir_for(version: str, root: Path = STATE_ROOT, use_root: bool = False, app_root: Path = APP_ROOT) -> Path:
    if use_root:
        return app_root
    cand = root / "versions" / version
    return cand if (cand / "server.py").exists() else app_root


class _AllowedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
            raise verify_release.VerificationError(f"Запрещённый редирект на: {parsed.hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_SAFE_OPENER = urllib.request.build_opener(_AllowedRedirectHandler())


def _download(url: str, dest: Path, max_bytes: int = 25 * 1024 * 1024, timeout: int = 90) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        raise verify_release.VerificationError(f"Недоверенный хост скачивания: {parsed.hostname}")
    req = urllib.request.Request(url, headers={"User-Agent": "ditoo-studio-updater/1.0"})
    with _SAFE_OPENER.open(req, timeout=timeout) as resp:
        final_host = (urllib.parse.urlparse(resp.geturl()).hostname or "").lower()
        if final_host not in ALLOWED_HOSTS:
            raise verify_release.VerificationError(f"Недоверенный хост скачивания: {final_host}")
        written = 0
        with dest.open("wb") as fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    dest.unlink(missing_ok=True)
                    raise verify_release.VerificationError("Превышен размер загрузки")
                fh.write(chunk)


def _fetch_latest_assets(repo: str = GITHUB_REPO) -> tuple[str, dict[str, str]]:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": "ditoo-studio-updater/1.0", "Accept": "application/vnd.github+json"})
    max_json_bytes = 2 * 1024 * 1024
    with _SAFE_OPENER.open(req, timeout=20) as resp:
        raw = resp.read(max_json_bytes + 1)
    if len(raw) > max_json_bytes:
        raise verify_release.VerificationError("Ответ GitHub API слишком большой")
    data = json.loads(raw.decode("utf-8"))
    tag = str(data.get("tag_name") or "").lstrip("vV")
    assets: dict[str, str] = {}
    for a in data.get("assets") or []:
        au = str(a.get("browser_download_url") or "")
        ap = urllib.parse.urlparse(au)
        if ap.scheme == "https" and (ap.hostname or "").lower() in ALLOWED_HOSTS:
            assets[str(a.get("name") or "")] = au
    return tag, assets


def _wait_pid_exit(pid: int, timeout: float = 15.0) -> bool:
    if pid <= 0 or os.name != "nt":
        time.sleep(1.5)
        return True
    SYNCHRONIZE = 0x00100000
    WAIT_OBJECT_0 = 0x00000000
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.WaitForSingleObject.restype = ctypes.c_uint32
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_int
    handle = k32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return True
    try:
        return k32.WaitForSingleObject(handle, int(timeout * 1000)) == WAIT_OBJECT_0
    finally:
        k32.CloseHandle(handle)


def _healthcheck(port: int, expected_ver: str, expected_id: str, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if (
                        data.get("application") == "ditoo-studio"
                        and data.get("ready") is True
                        and data.get("version") == expected_ver
                        and data.get("instance_id") == expected_id
                    ):
                        return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def _is_bundled_runtime(py_path: str) -> bool:
    try:
        rt_root = os.path.normcase(str((APP_ROOT / "runtime").resolve()))
        py_res = os.path.normcase(str(Path(py_path).resolve()))
        return py_res == rt_root or py_res.startswith(rt_root.rstrip("\\/") + os.sep)
    except OSError:
        return False


def _install_requirements_if_changed(old_dir: Path, new_dir: Path) -> tuple[bool, str]:
    old_req = old_dir / "requirements.txt"
    new_req = new_dir / "requirements.txt"
    if not new_req.exists() or (old_req.exists() and file_sha256(old_req) == file_sha256(new_req)):
        return True, "deps unchanged"
    py = resolve_python_exe(APP_ROOT, windowless=False)
    uv_exe = APP_ROOT / "bootstrap" / "uv.exe"
    bsp = ["--break-system-packages"] if _is_bundled_runtime(py) else []
    try:
        if uv_exe.exists() and Path(py).exists():
            cmd = [str(uv_exe), "pip", "install", "--python", py, *bsp, "-r", str(new_req)]
        else:
            cmd = [py, "-m", "pip", "install", "--disable-pip-version-check", *bsp, "-r", str(new_req)]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    except (subprocess.SubprocessError, OSError) as exc:
        return False, f"install deps error: {type(exc).__name__}: {exc}"
    if res.returncode != 0:
        return False, f"install deps failed: {(res.stderr or res.stdout)[-400:]}"
    return True, "deps updated"


def _spawn_server(srv_dir: Path, version: str, port: int, inst_id: str, detached: bool = True) -> subprocess.Popen:
    py = resolve_python_exe(APP_ROOT, windowless=detached)
    env = os.environ.copy()
    env["DITOO_APP_ROOT"] = str(APP_ROOT)
    env["DITOO_STATE_ROOT"] = str(STATE_ROOT)
    env["DITOO_DATA_DIR"] = str(DATA_DIR)
    env["DITOO_VERSION"] = version
    env["DITOO_INSTANCE_ID"] = inst_id
    env["DITOO_PORT"] = str(port)
    env["PYTHONUTF8"] = "1"

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    server_log = LOGS_DIR / "server.log"
    if server_log.exists() and server_log.stat().st_size > 2 * 1024 * 1024:
        try:
            os.replace(server_log, LOGS_DIR / "server.log.old")
        except OSError:
            pass
    log_fh = server_log.open("ab")
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if (detached and os.name == "nt") else 0
    try:
        return subprocess.Popen(
            [py, "-X", "utf8", str(srv_dir / "server.py")],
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


def activate_verified_bundle(
    zip_path: Path,
    manifest_path: Path,
    sig_path: Path,
    wait_pid: int = 0,
    port: int = 18787,
    restart_after: bool = True,
    root: Path = STATE_ROOT,
) -> tuple[bool, str]:
    """Verify Ed25519 manifest + archive, stage into versions/<ver>/, healthcheck, and rollback on failure."""
    active = load_active(root)
    cur_ver = str(active.get("version", "1.0.0"))
    cur_seq = int(active.get("release_sequence", 0) or 0)
    max_seq = int(active.get("max_seen_sequence", cur_seq) or cur_seq)
    cur_dir = server_dir_for(cur_ver, root, use_root=bool(active.get("use_root", False)))

    try:
        manifest = verify_release.verify_manifest(
            manifest_path.read_bytes(),
            sig_path.read_bytes(),
            min_sequence=max_seq,
        )
        verify_release.verify_archive(zip_path, manifest)
    except verify_release.VerificationError as exc:
        msg = f"Обновление отклонено: {exc}"
        write_json_atomic(root / "state" / "last_update.json", {"ok": False, "message": msg, "ts": time.time()})
        return False, msg

    new_ver = str(manifest["version"])
    new_seq = int(manifest["release_sequence"])
    stage_dir = root / "versions" / f"{new_ver}.staging"
    target_dir = root / "versions" / new_ver

    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    try:
        verify_release.safe_extract_zip(zip_path, stage_dir)
        if not (stage_dir / "server.py").exists():
            raise verify_release.VerificationError("В архиве отсутствует server.py")
    except Exception as exc:
        shutil.rmtree(stage_dir, ignore_errors=True)
        msg = f"Ошибка распаковки: {exc}"
        write_json_atomic(root / "state" / "last_update.json", {"ok": False, "message": msg, "ts": time.time()})
        return False, msg

    if wait_pid > 0 and not _wait_pid_exit(wait_pid, timeout=15.0):
        msg = f"Не удалось дождаться завершения процесса (PID {wait_pid}); обновление v{new_ver} отложено"
        write_json_atomic(root / "state" / "last_update.json", {"ok": False, "message": msg, "ts": time.time()})
        return False, msg

    old_backup: Path | None = None
    try:
        for attempt, delay in enumerate((0.3, 0.5, 0.8, 1.2)):
            try:
                if target_dir.exists() and old_backup is None:
                    cand = root / "versions" / f"{new_ver}.old.{uuid.uuid4().hex[:6]}"
                    os.replace(target_dir, cand)
                    old_backup = cand
                os.replace(stage_dir, target_dir)
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(delay)
    except OSError as exc:
        if old_backup and old_backup.exists() and not target_dir.exists():
            try:
                os.replace(old_backup, target_dir)
            except OSError:
                pass
        shutil.rmtree(stage_dir, ignore_errors=True)
        msg = f"Не удалось активировать v{new_ver}: {exc}"
        write_json_atomic(root / "state" / "last_update.json", {"ok": False, "message": msg, "ts": time.time()})
        if restart_after:
            try:
                _spawn_server(cur_dir, cur_ver, port, uuid.uuid4().hex[:12], detached=True)
            except OSError:
                pass
        return False, msg

    write_json_atomic(root / "state" / "transaction.json", {"state": "activating", "from": cur_ver, "to": new_ver, "ts": time.time()})

    deps_base_dir = old_backup if (old_backup and old_backup.exists()) else cur_dir
    ok_deps, deps_msg = _install_requirements_if_changed(deps_base_dir, target_dir)
    if not ok_deps:
        if old_backup and old_backup.exists():
            try:
                failed_dir = root / "versions" / f"{new_ver}.failed.{uuid.uuid4().hex[:6]}"
                if target_dir.exists():
                    os.replace(target_dir, failed_dir)
                os.replace(old_backup, target_dir)
                shutil.rmtree(failed_dir, ignore_errors=True)
            except OSError:
                pass
        elif target_dir.exists() and target_dir != cur_dir:
            shutil.rmtree(target_dir, ignore_errors=True)
        write_json_atomic(root / "state" / "transaction.json", {"state": "rolled_back", "failed": new_ver, "restored": cur_ver, "ts": time.time()})
        write_json_atomic(root / "state" / "last_update.json", {"ok": False, "message": deps_msg, "ts": time.time()})
        if restart_after:
            try:
                _spawn_server(cur_dir, cur_ver, port, uuid.uuid4().hex[:12], detached=True)
            except OSError:
                pass
        return False, deps_msg

    new_active = {
        "version": new_ver,
        "previous_version": cur_ver,
        "previous_use_root": bool(active.get("use_root", False)),
        "previous_release_sequence": cur_seq,
        "release_sequence": new_seq,
        "max_seen_sequence": max(max_seq, new_seq),
        "use_root": False,
        "blocked_bundled_version": "",
        "updated_at": time.time(),
    }

    if not restart_after:
        if old_backup and old_backup.exists():
            shutil.rmtree(old_backup, ignore_errors=True)
        write_json_atomic(root / "state" / "active.json", new_active)
        write_json_atomic(root / "state" / "transaction.json", {"state": "committed", "to": new_ver, "ts": time.time()})
        write_json_atomic(root / "state" / "last_update.json", {"ok": True, "version": new_ver, "message": f"Установлено v{new_ver}", "ts": time.time()})
        _prune_versions(root, {new_ver, cur_ver})
        return True, f"Установлено v{new_ver} ({deps_msg})"

    inst_id = uuid.uuid4().hex[:12]
    proc = None
    try:
        proc = _spawn_server(target_dir, new_ver, port, inst_id, detached=True)
        healthy = _healthcheck(port, new_ver, inst_id, timeout=25.0)
    except OSError:
        healthy = False
    if healthy:
        if old_backup and old_backup.exists():
            shutil.rmtree(old_backup, ignore_errors=True)
        write_json_atomic(root / "state" / "active.json", new_active)
        write_json_atomic(root / "state" / "transaction.json", {"state": "committed", "to": new_ver, "ts": time.time()})
        write_json_atomic(root / "state" / "last_update.json", {"ok": True, "version": new_ver, "message": f"Обновлено до v{new_ver}!", "ts": time.time()})
        _prune_versions(root, {new_ver, cur_ver})
        return True, f"Обновлено до v{new_ver}"

    # Auto-rollback on failed startup/healthcheck
    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            pass
    if old_backup and old_backup.exists():
        try:
            failed_dir = root / "versions" / f"{new_ver}.failed.{uuid.uuid4().hex[:6]}"
            if target_dir.exists():
                os.replace(target_dir, failed_dir)
            os.replace(old_backup, target_dir)
            shutil.rmtree(failed_dir, ignore_errors=True)
        except OSError:
            pass
    elif target_dir.exists() and target_dir != cur_dir:
        shutil.rmtree(target_dir, ignore_errors=True)
    rb_id = uuid.uuid4().hex[:12]
    rb_ok = False
    try:
        _spawn_server(cur_dir, cur_ver, port, rb_id, detached=True)
        rb_ok = _healthcheck(port, cur_ver, rb_id, timeout=15.0)
    except OSError:
        rb_ok = False
    msg = (
        f"v{new_ver} не прошла проверку запуска — выполнен откат на v{cur_ver}"
        if rb_ok
        else f"v{new_ver} не прошла проверку запуска; проверьте запуск v{cur_ver} (repair.bat)"
    )
    write_json_atomic(root / "state" / "transaction.json", {"state": "rolled_back", "failed": new_ver, "restored": cur_ver, "ts": time.time()})
    write_json_atomic(root / "state" / "last_update.json", {"ok": False, "version": cur_ver, "message": msg, "ts": time.time()})
    return False, msg


def rollback_previous(root: Path = STATE_ROOT, app_root: Path = APP_ROOT) -> tuple[bool, str]:
    active = load_active(root, app_root=app_root)
    prev = str(active.get("previous_version") or "")
    if not prev:
        return False, "Нет предыдущей версии для отката."
    prev_use_root = bool(active.get("previous_use_root", False))
    prev_dir = app_root if prev_use_root else (root / "versions" / prev)
    prev_server = prev_dir / "server.py"
    if not prev_server.exists():
        return False, f"Файлы предыдущей версии v{prev} не найдены."
    if prev_use_root:
        ver_file = app_root / "VERSION"
        actual_root_ver = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else ""
        if actual_root_ver and _parse_ver(actual_root_ver) != _parse_ver(prev):
            return False, f"Файлы корневой версии v{prev} уже заменены на v{actual_root_ver}."
    cur_ver = str(active.get("version", ""))
    cur_use_root = bool(active.get("use_root", False))
    cur_seq = _safe_int(active.get("release_sequence"), 0)
    prev_seq = _safe_int(active.get("previous_release_sequence"), 0)
    max_seq = max(_safe_int(active.get("max_seen_sequence"), cur_seq), cur_seq)
    blocked_bundled = cur_ver if (cur_use_root and not prev_use_root) else str(active.get("blocked_bundled_version") or "")
    new_active = {
        "version": prev,
        "previous_version": cur_ver,
        "previous_use_root": cur_use_root,
        "previous_release_sequence": cur_seq,
        "release_sequence": prev_seq,
        "max_seen_sequence": max_seq,
        "use_root": prev_use_root,
        "blocked_bundled_version": blocked_bundled,
        "updated_at": time.time(),
    }
    write_json_atomic(root / "state" / "active.json", new_active)
    return True, f"Откат выполнен на v{prev}. Запустите start.bat"


def apply_local_bundle(zip_path: Path, wait_pid: int = 0, port: int = 18787, restart_after: bool = True) -> tuple[bool, str]:
    if not zip_path.exists():
        return False, f"Файл не найден: {zip_path}"
    manifest_path = zip_path.with_name("release-manifest.json")
    sig_path = zip_path.with_name("release-manifest.json.sig")
    if not manifest_path.exists() or not sig_path.exists():
        return False, "Рядом с архивом должны лежать release-manifest.json и release-manifest.json.sig"
    return activate_verified_bundle(zip_path, manifest_path, sig_path, wait_pid=wait_pid, port=port, restart_after=restart_after)


def apply_from_github(wait_pid: int = 0, port: int = 18787, restart_after: bool = True, repo: str = GITHUB_REPO) -> tuple[bool, str]:
    try:
        tag, assets = _fetch_latest_assets(repo)
        zip_name = f"ditoo-studio-v{tag}.zip"
        if zip_name not in assets or "release-manifest.json" not in assets or "release-manifest.json.sig" not in assets:
            return False, f"В релизе v{tag} не найдены нужные файлы"
        with tempfile.TemporaryDirectory(prefix="ditoo_upd_") as td:
            tdir = Path(td)
            zp = tdir / zip_name
            mp = tdir / "release-manifest.json"
            sp = tdir / "release-manifest.json.sig"
            _download(assets[zip_name], zp)
            _download(assets["release-manifest.json"], mp, max_bytes=1024 * 1024)
            _download(assets["release-manifest.json.sig"], sp, max_bytes=4096)
            return activate_verified_bundle(zp, mp, sp, wait_pid=wait_pid, port=port, restart_after=restart_after)
    except Exception as exc:
        msg = f"Не удалось обновиться с GitHub: {exc}"
        write_json_atomic(STATE_ROOT / "state" / "last_update.json", {"ok": False, "message": msg, "ts": time.time()})
        return False, msg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply-github", action="store_true")
    ap.add_argument("--from-dir", type=Path, help="Directory with zip + manifest + sig")
    ap.add_argument("--zip", type=Path, help="Local release zip")
    ap.add_argument("--wait-pid", type=int, default=0)
    ap.add_argument("--port", type=int, default=18787)
    ap.add_argument("--no-restart", action="store_true")
    args = ap.parse_args()

    if args.zip:
        ok, msg = apply_local_bundle(args.zip, wait_pid=args.wait_pid, port=args.port, restart_after=not args.no_restart)
    elif args.from_dir:
        zips = list(args.from_dir.glob("ditoo-studio-v*.zip"))
        if not zips:
            print("Не найден ditoo-studio-v*.zip")
            raise SystemExit(1)
        ok, msg = activate_verified_bundle(
            zips[0],
            args.from_dir / "release-manifest.json",
            args.from_dir / "release-manifest.json.sig",
            wait_pid=args.wait_pid,
            port=args.port,
            restart_after=not args.no_restart,
        )
    else:
        ok, msg = apply_from_github(wait_pid=args.wait_pid, port=args.port, restart_after=not args.no_restart)
    print(msg)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
