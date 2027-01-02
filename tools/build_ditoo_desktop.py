"""Build Ditoo Studio desktop artifacts: signed OTA zip, self-contained Portable zip, and Setup.exe."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT
DIST_ROOT = ROOT / "out" / "ditoo_releases"
DESK_WORK = ROOT / "out" / "ditoo_desktop"
SHELL_DIR = DESK_WORK / "shell"
WV2_DIR = ROOT / "build_deps" / "webview2_pkg" / "extracted"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
UV_PY312 = Path(os.environ.get("APPDATA", "")) / "uv" / "python" / "cpython-3.12-windows-x86_64-none"

if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
import publish_ditoo_release as pub  # noqa: E402

RUNTIME_SKIP_DIRS = {"tcl", "test", "tests", "__pycache__", "Doc", "include", "libs"}


def _set_medium_integrity(exe_path: Path) -> None:
    if not exe_path.exists():
        raise SystemExit(f"Cannot set integrity level; file missing: {exe_path}")
    res = subprocess.run(
        ["icacls", str(exe_path), "/setintegritylevel", "M"],
        capture_output=True,
    )
    if res.returncode != 0:
        err = (res.stdout + res.stderr).decode("utf-8", errors="replace")
        raise SystemExit(f"icacls /setintegritylevel M failed for {exe_path} (rc={res.returncode}):\n{err}")
    chk = subprocess.run(
        ["icacls", str(exe_path)],
        capture_output=True,
    )
    if chk.returncode != 0:
        err = (chk.stdout + chk.stderr).decode("utf-8", errors="replace")
        raise SystemExit(f"icacls verification failed for {exe_path} (rc={chk.returncode}):\n{err}")
    raw = chk.stdout + chk.stderr
    for enc in ("utf-8", "cp866", "cp1251"):
        txt = raw.decode(enc, errors="replace")
        # Strip exact file path prefix so folder names containing "low" cannot false-positive.
        cleaned_lines = []
        prefix = str(exe_path)
        for line in txt.splitlines():
            if line.lower().startswith(prefix.lower()):
                cleaned_lines.append(line[len(prefix):])
            else:
                cleaned_lines.append(line)
        check_txt = "\n".join(cleaned_lines)
        check_low = check_txt.lower()
        if "low" in check_low or "низкий" in check_low or "s-1-16-4096" in check_low:
            raise SystemExit(f"Low integrity label remains on {exe_path}:\n{txt}")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_runtime(dest_rt: Path) -> None:
    if dest_rt.exists():
        shutil.rmtree(dest_rt)
    if not UV_PY312.exists():
        raise SystemExit(f"Cached CPython 3.12 not found at {UV_PY312}")

    def _ignore(dirpath: str, names: list[str]) -> set[str]:
        rel = Path(dirpath).relative_to(UV_PY312)
        if len(rel.parts) == 0:
            return {n for n in names if n in RUNTIME_SKIP_DIRS}
        return {n for n in names if n == "__pycache__" or n.endswith(".pyc")}

    shutil.copytree(UV_PY312, dest_rt, ignore=_ignore)
    # Remove tkinter/idle/pip bloat if present
    for sub in ("Lib/tkinter", "Lib/idlelib", "Lib/turtle.py", "Lib/turtledemo", "Lib/test"):
        p = dest_rt / sub
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            p.unlink(missing_ok=True)
    rt_py = dest_rt / "python.exe"
    uv_bin = shutil.which("uv")
    if not uv_bin:
        raise SystemExit("uv executable not found on PATH")
    res = subprocess.run(
        [uv_bin, "pip", "install", "--python", str(rt_py), "--break-system-packages", "--no-cache", "-r", str(APP_DIR / "requirements.txt")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    if res.returncode != 0:
        raise SystemExit(f"uv pip install into runtime failed:\n{res.stdout}\n{res.stderr}")
    # Strip pycache inside site-packages
    for pc in dest_rt.rglob("__pycache__"):
        shutil.rmtree(pc, ignore_errors=True)
    # Isolated smoke test on bundled runtime (must not leak user/system site-packages)
    norm_rt = os.path.normcase(str(dest_rt.resolve()))
    probe = (
        "import os, sys, bleak, starlette, uvicorn, PIL, nacl\n"
        f"rt = {norm_rt!r}.rstrip(os.sep)\n"
        "rt_prefix = rt + os.sep\n"
        "mods = [bleak, starlette, uvicorn, PIL, nacl]\n"
        "if sys.platform == 'win32':\n"
        "    import winrt.windows.media.control as _wmc\n"
        "    import winrt.windows.ui.notifications as _wun\n"
        "    import winrt.windows.ui.notifications.management as _wunm\n"
        "    import winrt.windows.applicationmodel as _wam\n"
        "    mods.extend([_wmc, _wun, _wunm, _wam])\n"
        "def _mod_paths(m):\n"
        "    f = getattr(m, '__file__', None)\n"
        "    if f:\n"
        "        return [f]\n"
        "    locs = getattr(getattr(m, '__spec__', None), 'submodule_search_locations', None)\n"
        "    return list(locs) if locs else []\n"
        "bad = []\n"
        "for m in mods:\n"
        "    paths = _mod_paths(m)\n"
        "    if not paths or any(\n"
        "        not (os.path.normcase(os.path.abspath(p)) == rt or os.path.normcase(os.path.abspath(p)).startswith(rt_prefix))\n"
        "        for p in paths\n"
        "    ):\n"
        "        bad.append(m.__name__ + ':' + str(paths))\n"
        "assert not bad, 'Leaked imports outside bundled runtime: ' + ', '.join(bad)\n"
        "print('RT_OK')\n"
    )
    chk = subprocess.run(
        [str(rt_py), "-I", "-X", "utf8", "-c", probe],
        cwd=str(dest_rt),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if chk.returncode != 0 or "RT_OK" not in chk.stdout:
        raise SystemExit(f"Bundled runtime import check failed:\n{chk.stdout}\n{chk.stderr}")
    # Second smoke test: verify app's discover_providers imports cleanly using only bundled runtime (no network)
    dp_probe = (
        "import sys\n"
        f"sys.path.insert(0, {str(APP_DIR.resolve())!r})\n"
        "import discover_providers\n"
        "print('DP_OK')\n"
    )
    chk_dp = subprocess.run(
        [str(rt_py), "-I", "-X", "utf8", "-c", dp_probe],
        cwd=str(dest_rt),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if chk_dp.returncode != 0 or "DP_OK" not in chk_dp.stdout:
        raise SystemExit(f"Bundled runtime discover_providers import check failed:\n{chk_dp.stdout}\n{chk_dp.stderr}")


def _numeric_asm_version(version: str) -> str:
    base = version.split("-", 1)[0].split("+", 1)[0].strip()
    parts = [p for p in base.split(".") if p.isdigit()]
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


def _compile_shell(version: str) -> None:
    lib_dir = WV2_DIR / "lib" / "net462"
    if not lib_dir.exists():
        lib_dir = WV2_DIR / "lib" / "net45"
    core_dll = lib_dir / "Microsoft.Web.WebView2.Core.dll"
    wf_dll = lib_dir / "Microsoft.Web.WebView2.WinForms.dll"
    loader = WV2_DIR / "runtimes" / "win-x64" / "native" / "WebView2Loader.dll"
    missing_sdk = [str(p) for p in (core_dll, wf_dll, loader) if not p.exists()]
    if missing_sdk:
        raise SystemExit("Missing WebView2 SDK files:\n  " + "\n  ".join(missing_sdk))
    SHELL_DIR.mkdir(parents=True, exist_ok=True)
    asm_info = DESK_WORK / "ShellAsmInfo.cs"
    asm_ver = _numeric_asm_version(version)
    asm_info.write_text(
        f'using System.Reflection;\n[assembly: AssemblyVersion("{asm_ver}")]\n[assembly: AssemblyFileVersion("{asm_ver}")]\n',
        encoding="utf-8",
    )
    exe = SHELL_DIR / "DitooStudio.exe"
    print(f"Compiling desktop shell {exe.name} (v{asm_ver})...")
    _compile_cs(
        exe,
        APP_DIR / "desktop" / "Program.cs",
        [
            str(core_dll), str(wf_dll),
            "System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll", "System.Net.dll",
        ],
        [f"/win32manifest:{APP_DIR / 'desktop' / 'app.manifest'}", str(asm_info)],
    )
    _set_medium_integrity(exe)
    for src in (core_dll, wf_dll, loader):
        shutil.copy2(src, SHELL_DIR / src.name)


def _populate_stage(stage: Path, runtime_cache: Path, manifest_path: Path, version: str, seq: int, portable: bool) -> None:
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)
    missing_update = [rel for rel in pub.UPDATE_FILES if not (APP_DIR / rel).exists()]
    if missing_update:
        raise SystemExit("Missing required UPDATE_FILES:\n  " + "\n  ".join(missing_update))
    for rel in pub.UPDATE_FILES + pub.PORTABLE_EXTRAS:
        src = APP_DIR / rel
        if src.exists():
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    for fn in ("DitooStudio.exe", "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"):
        src = SHELL_DIR / fn
        if not src.exists():
            raise SystemExit(f"Missing shell binary: {src}")
        shutil.copy2(src, stage / fn)
        if fn == "DitooStudio.exe":
            _set_medium_integrity(stage / fn)
    shutil.copytree(runtime_cache, stage / "runtime")
    uv_bin = shutil.which("uv")
    if uv_bin and Path(uv_bin).exists():
        (stage / "bootstrap").mkdir(exist_ok=True)
        shutil.copy2(uv_bin, stage / "bootstrap" / "uv.exe")
    (stage / "state").mkdir(exist_ok=True)
    shutil.copy2(manifest_path, stage / "state" / "initial-manifest.json")
    if portable:
        (stage / "portable.marker").write_text("portable\n", encoding="utf-8")
        (stage / "state" / "active.json").write_text(
            json.dumps({
                "version": version,
                "previous_version": "",
                "previous_release_sequence": 0,
                "release_sequence": seq,
                "max_seen_sequence": seq,
                "use_root": True,
            }, indent=2),
            encoding="utf-8",
        )


def _compile_cs(out_exe: Path, src_cs: Path, refs: list[str], extra_args: list[str] | None = None) -> None:
    cmd = [
        str(CSC), "/nologo", "/platform:x64", "/target:winexe", "/optimize+",
        f"/out:{out_exe}",
        f"/win32icon:{APP_DIR / 'docs' / 'assets' / 'ditoo-studio.ico'}",
        *[f"/r:{r}" for r in refs],
        *(extra_args or []),
        str(src_cs),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        print(res.stdout, res.stderr, file=sys.stderr)
        raise SystemExit(f"csc.exe failed for {out_exe.name}: rc={res.returncode}")


def _zip_dir(src_dir: Path, out_zip: Path, prefix: str = "") -> None:
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(src_dir.rglob("*")):
            if p.is_file():
                rel = p.relative_to(src_dir).as_posix()
                zf.write(p, arcname=f"{prefix}/{rel}" if prefix else rel)


def build_all(version: str, seq: int, notes: str) -> None:
    # 1. Build signed OTA zip + manifest + sig (skip duplicate Portable.zip — packed below with bundled runtime)
    out_dir = pub.build_release(version, seq, notes, dry_run=True, build_portable=False)
    manifest_path = out_dir / "release-manifest.json"
    sig_path = out_dir / "release-manifest.json.sig"
    upd_zip = out_dir / f"ditoo-studio-v{version}.zip"

    # 1b. Always compile desktop shell from current Program.cs before staging
    _compile_shell(version)

    # 2. Prepare cached relocatable CPython 3.12 runtime
    rt_cache = DESK_WORK / "runtime_py312"
    print("Preparing bundled CPython 3.12 runtime...")
    _copy_runtime(rt_cache)

    # 3. Stage Installed + Portable trees
    stage_inst = DESK_WORK / "stage_installed"
    stage_port = DESK_WORK / "stage_portable"
    print("Staging installed tree...")
    _populate_stage(stage_inst, rt_cache, manifest_path, version, seq, portable=False)
    print("Staging portable tree...")
    _populate_stage(stage_port, rt_cache, manifest_path, version, seq, portable=True)

    # 4. Pack self-contained Portable zip
    port_zip = out_dir / f"DitooStudio-v{version}-Windows-Portable.zip"
    print(f"Packing {port_zip.name}...")
    _zip_dir(stage_port, port_zip, "DitooStudio")

    # 5. Compile Uninstall.exe into stage_installed, pack payload zip, and build native C# Setup.exe
    print("Compiling Uninstall.exe...")
    _compile_cs(
        stage_inst / "Uninstall.exe",
        APP_DIR / "installer" / "Uninstall.cs",
        ["System.dll", "System.Windows.Forms.dll"],
        [f"/win32manifest:{APP_DIR / 'desktop' / 'app.manifest'}"],
    )
    _set_medium_integrity(stage_inst / "Uninstall.exe")
    payload_zip = DESK_WORK / "payload_installed.zip"
    if payload_zip.exists():
        payload_zip.unlink()
    print("Packing installer payload...")
    _zip_dir(stage_inst, payload_zip, prefix="")

    asm_ver = _numeric_asm_version(version)
    asm_info = DESK_WORK / "SetupAsmInfo.cs"
    asm_info.write_text(
        f'using System.Reflection;\n[assembly: AssemblyVersion("{asm_ver}")]\n[assembly: AssemblyFileVersion("{asm_ver}")]\n',
        encoding="utf-8",
    )
    setup_exe = out_dir / f"DitooStudio-Setup-v{version}.exe"
    print(f"Compiling {setup_exe.name}...")
    _compile_cs(
        setup_exe,
        APP_DIR / "installer" / "Setup.cs",
        [
            "System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
            "System.IO.Compression.dll", "System.IO.Compression.FileSystem.dll",
        ],
        [
            f"/win32manifest:{APP_DIR / 'desktop' / 'app.manifest'}",
            f"/resource:{payload_zip},DitooPayload.zip",
            str(asm_info),
        ],
    )
    if not setup_exe.exists():
        raise SystemExit(f"Expected installer missing: {setup_exe}")
    _set_medium_integrity(setup_exe)

    # 6. Verify/enforce Medium IL on all output artifacts and refresh SHA256SUMS.txt
    files = [upd_zip, manifest_path, sig_path, port_zip, setup_exe]
    for p in files:
        _set_medium_integrity(p)
    sums = "\n".join(f"{_sha256(p)}  {p.name}" for p in files) + "\n"
    (out_dir / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")

    print(f"\nALL ARTIFACTS READY in {out_dir}:")
    for p in files:
        print(f"  {p.name}: {p.stat().st_size:,} B")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--seq", type=int, required=True)
    ap.add_argument("--notes", default="Ditoo Studio Desktop Release")
    args = ap.parse_args()
    build_all(args.version, args.seq, args.notes)
