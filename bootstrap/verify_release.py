"""Ed25519 manifest verification & safe zip extraction for Ditoo Studio updates."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

PRODUCT_ID = "ditoo-studio"
PUBKEY_HEX = "f1e55ce975a566ab9bb2d0325c9f5105cfe7004c0398d8df7a6e20b1e9a98606"
BOOTSTRAP_VERSION = 1

MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_EXTRACTED_BYTES = 50 * 1024 * 1024
MAX_MEMBERS = 500
_SAFE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


class VerificationError(RuntimeError):
    """Raised when a release manifest or archive fails security verification."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(
    manifest_bytes: bytes,
    sig_bytes: bytes,
    pubkey_hex: str = PUBKEY_HEX,
    min_sequence: int = 0,
) -> dict:
    """Verify detached Ed25519 signature over exact manifest bytes and validate fields."""
    if len(sig_bytes) != 64:
        # Support hex-encoded signature files too
        try:
            sig_bytes = bytes.fromhex(sig_bytes.decode("ascii").strip())
        except Exception as exc:
            raise VerificationError("Некорректный формат подписи") from exc
    if len(sig_bytes) != 64:
        raise VerificationError("Некорректная длина Ed25519 подписи")

    try:
        vk = VerifyKey(bytes.fromhex(pubkey_hex))
        vk.verify(manifest_bytes, sig_bytes)
    except (BadSignatureError, ValueError) as exc:
        raise VerificationError("Подпись релиза недействительна") from exc

    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except Exception as exc:
        raise VerificationError("Манифест повреждён") from exc

    if not isinstance(manifest, dict):
        raise VerificationError("Манифест повреждён")

    if manifest.get("product") != PRODUCT_ID:
        raise VerificationError(f"Чужой product id: {manifest.get('product')!r}")

    raw_seq = manifest.get("release_sequence", 0)
    if isinstance(raw_seq, bool) or not isinstance(raw_seq, int) or raw_seq <= 0:
        raise VerificationError("Некорректный release_sequence")
    seq = raw_seq
    if min_sequence > 0 and seq <= min_sequence:
        raise VerificationError(f"Откат или повтор релиза запрещён: {seq} <= {min_sequence}")

    raw_min_bs = manifest.get("minimum_bootstrap", 1)
    if isinstance(raw_min_bs, bool) or not isinstance(raw_min_bs, int):
        raise VerificationError("Некорректный minimum_bootstrap")
    min_bs = raw_min_bs
    if min_bs > BOOTSTRAP_VERSION:
        raise VerificationError(f"Требуется новый bootstrap v{min_bs} (текущий v{BOOTSTRAP_VERSION})")

    for key in ("version", "archive_sha256", "archive_size"):
        if key not in manifest:
            raise VerificationError(f"В манифесте нет поля {key}")

    ver = manifest["version"]
    if (
        not isinstance(ver, str)
        or not _SAFE_VERSION_RE.fullmatch(ver)
        or ".." in ver
        or ver.endswith(".")
        or ver.split(".")[0].upper() in RESERVED_NAMES
    ):
        raise VerificationError(f"Недопустимая версия в манифесте: {ver!r}")
    return manifest


def verify_archive(archive_path: Path, manifest: dict) -> None:
    size = archive_path.stat().st_size
    if size > MAX_ARCHIVE_BYTES or size != int(manifest["archive_size"]):
        raise VerificationError(f"Размер архива не совпадает: {size} vs {manifest['archive_size']}")
    actual = sha256_file(archive_path)
    if actual.lower() != str(manifest["archive_sha256"]).lower():
        raise VerificationError("Контрольная сумма SHA-256 архива не совпадает")


def _validate_member_path(name: str) -> PurePosixPath:
    if "\x00" in name or "\\" in name or ":" in name:
        raise VerificationError(f"Недопустимый путь в архиве: {name!r}")
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts:
        raise VerificationError(f"Path traversal в архиве: {name!r}")
    for part in p.parts:
        if part.endswith((".", " ")):
            raise VerificationError(f"Недопустимое завершение имени Windows: {name!r}")
        stem = part.split(".")[0].upper()
        if stem in RESERVED_NAMES:
            raise VerificationError(f"Зарезервированное имя Windows в архиве: {name!r}")
    return p


def safe_extract_zip(archive_path: Path, dest_dir: Path) -> None:
    """Safely extract zip with zip-slip, symlink, reserved-name, duplicate, and size checks."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    seen_lower: set[str] = set()
    declared_bytes = 0
    total_bytes = 0
    staged: list[tuple[Path, Path]] = []
    created_dirs: list[Path] = []

    def _ensure_dir(d: Path) -> None:
        missing: list[Path] = []
        cur = d
        while cur != dest_root and not cur.exists():
            missing.append(cur)
            if cur.parent == cur:
                break
            cur = cur.parent
        d.mkdir(parents=True, exist_ok=True)
        for m in reversed(missing):
            if m not in created_dirs:
                created_dirs.append(m)

    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_MEMBERS:
                raise VerificationError(f"Слишком много файлов в архиве: {len(infos)}")

            for info in infos:
                mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    raise VerificationError(f"Символическая ссылка запрещена в архиве: {info.filename!r}")
                rel = _validate_member_path(info.filename)
                if not rel.parts:
                    continue
                key = str(rel).lower()
                if key in seen_lower:
                    raise VerificationError(f"Дубликат имени в архиве: {info.filename!r}")
                seen_lower.add(key)

                target = (dest_root / Path(*rel.parts)).resolve()
                if not target.is_relative_to(dest_root):
                    raise VerificationError(f"Выход за пределы каталога при распаковке: {info.filename!r}")

                if info.is_dir():
                    _ensure_dir(target)
                    continue

                declared_bytes += max(0, int(info.file_size))
                if declared_bytes > MAX_EXTRACTED_BYTES:
                    raise VerificationError("Распакованный архив превышает допустимый лимит размера")

                _ensure_dir(target.parent)
                tmp = target.with_name(f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
                staged.append((tmp, target))
                overflow = False
                with zf.open(info, "r") as src, tmp.open("wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > MAX_EXTRACTED_BYTES:
                            overflow = True
                            break
                        dst.write(chunk)
                if overflow:
                    raise VerificationError("Распакованный архив превышает допустимый лимит размера")
        for _tmp, target in staged:
            if target.is_dir():
                raise VerificationError(f"Целевой путь уже является каталогом: {target.name}")
        committed: list[tuple[Path, Path | None]] = []
        backups: list[Path] = []
        try:
            for tmp, target in staged:
                bak: Path | None = None
                if target.exists() or target.is_symlink():
                    bak = target.with_name(f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.bak")
                    os.replace(target, bak)
                    backups.append(bak)
                committed.append((target, bak))
                os.replace(tmp, target)
        except Exception:
            for target, bak in reversed(committed):
                try:
                    if bak is not None and (bak.exists() or bak.is_symlink()):
                        os.replace(bak, target)
                    else:
                        target.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        for bak in backups:
            try:
                bak.unlink(missing_ok=True)
            except OSError:
                pass
    except Exception:
        for tmp, _ in reversed(staged):
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        for d in sorted(created_dirs, key=lambda p: len(p.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
        raise
