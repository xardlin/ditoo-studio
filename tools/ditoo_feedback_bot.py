"""24/7 Telegram feedback bot (@Divolesyabot) for Ditoo Studio.

Collects bug reports, ideas, screenshots, and diagnostic .txt files from users,
stores tickets in DATA_DIR (HA /share/ditoo_feedback), notifies the owner chat
with inline status buttons, and fetches the latest GitHub Release info.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import signal
import socket
import threading
import time
from pathlib import Path
from typing import Any

import requests
import urllib3.util.connection as _urllib3_conn

_urllib3_conn.allowed_gai_family = lambda: socket.AF_INET

BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
OWNER_CHAT_ID = int(os.environ.get("OWNER_CHAT_ID", "611912670"))
GITHUB_REPO = os.environ.get("GITHUB_REPO", "xardlin/ditoo-studio").strip()
DATA_DIR = Path(os.environ.get("DATA_DIR", "/share/ditoo_feedback"))
FILES_DIR = DATA_DIR / "files"
TICKETS_DIR = DATA_DIR / "tickets"
TICKETS_FILE = DATA_DIR / "tickets.json"
SUBS_FILE = DATA_DIR / "subscribers.json"
OFFSET_FILE = DATA_DIR / "offset.txt"
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_TICKETS = 500
_TID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

_TOKEN_RE = re.compile(r"(/bot)\d+:[A-Za-z0-9_-]+")


def _redact_text(text: str) -> str:
    return _TOKEN_RE.sub(r"\1<REDACTED>", text) if "/bot" in text else text


class _RedactingFormatter(logging.Formatter):
    def __init__(self, base: logging.Formatter | None) -> None:
        super().__init__()
        self._base = base

    def format(self, record: logging.LogRecord) -> str:
        text = self._base.format(record) if self._base is not None else super().format(record)
        return _redact_text(text)


def _install_redacting_formatters(logger: logging.Logger | None = None) -> None:
    target = logger or logging.getLogger()
    for handler in target.handlers:
        if not isinstance(handler.formatter, _RedactingFormatter):
            handler.setFormatter(_RedactingFormatter(handler.formatter))


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ditoo.bot")
_install_redacting_formatters()

_lock = threading.Lock()
_stop = threading.Event()
_user_modes: dict[int, str] = {}
_release_cache: dict[str, Any] = {"ts": 0.0, "text": ""}

MENU_KB = {
    "keyboard": [
        [{"text": "🐞 Сообщить о баге"}, {"text": "💡 Предложить идею"}],
        [{"text": "⬇️ Актуальная версия"}, {"text": "📋 Мои заявки"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}

WELCOME_TEXT = (
    "Привет! Я бот-помощник **Ditoo Studio** для колонки Divoom Ditoo Pro.\n\n"
    "Сюда можно просто прислать:\n"
    "• описание бага или что неудобно;\n"
    "• скриншот или фото колонки;\n"
    "• файл диагностики `.txt` из программы;\n"
    "• идею новой темы, часов или фишки.\n\n"
    "Всё сразу улетает разработчику, а когда выйдет фикс — здесь появится обновление."
)


def _tg(method: str, payload: dict[str, Any] | None = None, timeout: int = 35) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    try:
        r = requests.post(url, json=payload or {}, timeout=timeout)
        return r.json()
    except Exception as exc:
        log.warning("TG %s error: %s", method, type(exc).__name__)
        return {"ok": False, "error": type(exc).__name__}


def _send(chat_id: int, text: str, reply_markup: dict | None = None, parse_mode: str | None = None) -> dict:
    body: dict[str, Any] = {"chat_id": chat_id, "text": text[:4000]}
    if reply_markup is not None:
        body["reply_markup"] = reply_markup
    if parse_mode:
        body["parse_mode"] = parse_mode
    return _tg("sendMessage", body)


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _ticket_path(ticket_id: str) -> Path:
    tid = str(ticket_id or "").strip()
    if not _TID_RE.fullmatch(tid):
        raise ValueError(f"Invalid ticket id: {tid!r}")
    return TICKETS_DIR / f"{tid}.json"


def _save_ticket(entry: dict[str, Any]) -> None:
    _write_atomic(_ticket_path(entry["id"]), json.dumps(entry, ensure_ascii=False, indent=2))


def _migrate_legacy_tickets() -> None:
    if not TICKETS_FILE.exists():
        return
    TICKETS_DIR.mkdir(parents=True, exist_ok=True)
    bak = TICKETS_FILE.with_suffix(".json.bak")
    if not bak.exists():
        try:
            bak.write_bytes(TICKETS_FILE.read_bytes())
        except OSError:
            pass
    raw = _load_json(TICKETS_FILE, [])
    if not isinstance(raw, list):
        return
    for it in raw:
        if isinstance(it, dict) and _TID_RE.fullmatch(str(it.get("id", ""))):
            tp = _ticket_path(str(it["id"]))
            if not tp.exists():
                _save_ticket(it)
    try:
        if TICKETS_FILE.exists():
            os.replace(TICKETS_FILE, TICKETS_FILE.with_suffix(".json.migrated"))
    except OSError:
        pass


def _load_tickets() -> list[dict[str, Any]]:
    _migrate_legacy_tickets()
    if not TICKETS_DIR.exists():
        return []
    items: list[dict[str, Any]] = []
    for p in TICKETS_DIR.glob("*.json"):
        data = _load_json(p, None)
        if isinstance(data, dict) and data.get("id"):
            items.append(data)
    items.sort(key=lambda x: int(x.get("created_at", 0) or 0))
    return items[-MAX_TICKETS:]


def _record_subscriber(chat_id: int, first_name: str, username: str) -> None:
    with _lock:
        subs = _load_json(SUBS_FILE, {})
        if not isinstance(subs, dict):
            subs = {}
        subs[str(chat_id)] = {
            "chat_id": chat_id,
            "first_name": first_name,
            "username": username,
            "last_seen": int(time.time()),
        }
        _write_atomic(SUBS_FILE, json.dumps(subs, ensure_ascii=False, indent=2))


def _download_tg_file(file_id: str, ticket_id: str, hint_name: str) -> str | None:
    info = _tg("getFile", {"file_id": file_id}, timeout=20)
    if not info.get("ok"):
        return None
    f_path = info["result"].get("file_path", "")
    f_size = int(info["result"].get("file_size", 0) or 0)
    if not f_path or f_size > MAX_FILE_BYTES:
        return None
    ext = Path(hint_name or f_path).suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
        ext = ".bin"
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    dest = FILES_DIR / f"{ticket_id}{ext}"
    url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{f_path}"
    try:
        with requests.get(url, timeout=45, stream=True) as r:
            r.raise_for_status()
            written = 0
            with dest.open("wb") as fh:
                for chunk in r.iter_content(65536):
                    written += len(chunk)
                    if written > MAX_FILE_BYTES:
                        dest.unlink(missing_ok=True)
                        return None
                    fh.write(chunk)
        return dest.name
    except Exception as exc:
        log.warning("Download failed for %s: %s", ticket_id, type(exc).__name__)
        return None


def _get_latest_release_text() -> str:
    now = time.time()
    if _release_cache["text"] and now - _release_cache["ts"] < 1800:
        return _release_cache["text"]
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    try:
        r = requests.get(url, headers={"User-Agent": "ditoo-studio-bot/1.0"}, timeout=10)
        if r.status_code == 200:
            data = r.json()
            tag = data.get("tag_name", "?")
            body = (data.get("body") or "Улучшения и исправления.").strip()[:1200]
            html_url = data.get("html_url", f"https://github.com/{GITHUB_REPO}/releases/latest")
            txt = (
                f"⬇️ Последняя версия Ditoo Studio: {tag}\n\n"
                f"{body}\n\n"
                f"Страница релиза: {html_url}\n"
                "В программе достаточно нажать кнопку «Обновить» вверху окна ✨"
            )
            _release_cache["ts"] = now
            _release_cache["text"] = txt
            return txt
    except Exception as exc:
        log.warning("Release fetch failed: %s", type(exc).__name__)
    return f"Актуальные релизы доступны здесь:\nhttps://github.com/{GITHUB_REPO}/releases/latest"


def _forward_alert_to_owner(entry: dict[str, Any], orig_chat_id: int, orig_msg_id: int) -> None:
    if orig_chat_id == OWNER_CHAT_ID:
        return
    kind_label = "🐞 БАГ" if entry["kind"] == "bug" else "💡 ИДЕЯ"
    txt = (
        f"{kind_label} #{entry['id']} от {entry['author']}\n"
        f"{entry['text'] or '(без текста)'}"
    )
    if entry.get("file_name"):
        txt += f"\n📎 Файл: {entry['file_name']}"
    kb = {
        "inline_keyboard": [
            [
                {"text": "👀 В работе", "callback_data": f"t_wip:{entry['id']}"},
                {"text": "✅ Готово", "callback_data": f"t_done:{entry['id']}"},
            ]
        ]
    }
    _send(OWNER_CHAT_ID, txt, reply_markup=kb)
    if entry.get("file_name"):
        _tg("copyMessage", {"chat_id": OWNER_CHAT_ID, "from_chat_id": orig_chat_id, "message_id": orig_msg_id})


def _new_ticket_id() -> str:
    for _ in range(32):
        tid = secrets.token_hex(3)
        if not _ticket_path(tid).exists():
            return tid
    raise RuntimeError("Failed to generate unique ticket id")


def _find_ticket_case_insensitive(tid: str) -> tuple[Path | None, dict[str, Any] | None]:
    target = tid.lower()
    if not TICKETS_DIR.exists():
        return None, None
    for p in sorted(TICKETS_DIR.glob("*.json")):
        data = _load_json(p, None)
        if isinstance(data, dict) and str(data.get("id", "")).lower() == target:
            return p, data
    return None, None


def _create_ticket(msg: dict[str, Any], kind: str, text: str) -> None:
    chat_id = int(msg["chat"]["id"])
    msg_id = int(msg.get("message_id", 0))
    user = msg.get("from") or {}
    author = (user.get("first_name") or user.get("username") or str(chat_id)).strip()[:40]
    if user.get("username"):
        author = f"{author} (@{user['username']})"

    file_id = None
    hint_name = ""
    if msg.get("photo"):
        best = msg["photo"][-1]
        file_id = best.get("file_id")
        hint_name = "screenshot.jpg"
    elif msg.get("document"):
        doc = msg["document"]
        file_id = doc.get("file_id")
        hint_name = doc.get("file_name") or "file.txt"

    with _lock:
        items = _load_tickets()
        if msg_id and any(it.get("chat_id") == chat_id and it.get("message_id") == msg_id for it in items):
            return
        ticket_id = _new_ticket_id()

    saved_file = _download_tg_file(file_id, ticket_id, hint_name) if file_id else None

    entry = {
        "id": ticket_id,
        "kind": kind,
        "status": "open",
        "chat_id": chat_id,
        "author": author,
        "text": (text or "").strip()[:2000],
        "file_name": saved_file,
        "message_id": msg_id,
        "created_at": int(time.time()),
    }
    with _lock:
        items = _load_tickets()
        if msg_id and any(it.get("chat_id") == chat_id and it.get("message_id") == msg_id for it in items):
            if saved_file:
                (FILES_DIR / saved_file).unlink(missing_ok=True)
            return
        _save_ticket(entry)

    label = "баг" if kind == "bug" else "идея"
    extra = " + вложение" if saved_file else ""
    _send(
        chat_id,
        f"✅ Записано #{ticket_id} ({label}{extra})! Спасибо, разработчик уже получил уведомление.",
        reply_markup=MENU_KB,
    )
    _forward_alert_to_owner(entry, chat_id, msg_id)


def _handle_callback(cb: dict[str, Any]) -> None:
    cb_id = cb.get("id", "")
    data = str(cb.get("data", ""))
    from_id = int((cb.get("from") or {}).get("id", 0))
    if from_id != OWNER_CHAT_ID:
        _tg("answerCallbackQuery", {"callback_query_id": cb_id, "text": "Только для владельца"})
        return
    if not (data.startswith("t_wip:") or data.startswith("t_done:")):
        _tg("answerCallbackQuery", {"callback_query_id": cb_id})
        return
    action, tid = data.split(":", 1)
    if not _TID_RE.fullmatch(tid):
        _tg("answerCallbackQuery", {"callback_query_id": cb_id, "text": "Некорректный ID"})
        return
    new_status = "in_progress" if action == "t_wip" else "done"
    author_chat = 0
    found = None
    with _lock:
        tp, cand = _find_ticket_case_insensitive(tid)
        if tp is not None and isinstance(cand, dict):
            cand["status"] = new_status
            author_chat = int(cand.get("chat_id") or 0)
            _write_atomic(tp, json.dumps(cand, ensure_ascii=False, indent=2))
            found = cand
    if not found:
        _tg("answerCallbackQuery", {"callback_query_id": cb_id, "text": "Заявка не найдена"})
        return
    label = "В работе 👀" if new_status == "in_progress" else "Готово ✅"
    _tg("answerCallbackQuery", {"callback_query_id": cb_id, "text": label})
    canon_id = found["id"]
    if author_chat and author_chat != OWNER_CHAT_ID:
        if new_status == "in_progress":
            _send(author_chat, f"👀 Заявка #{canon_id} взята в работу!")
        else:
            _send(author_chat, f"✅ Заявка #{canon_id} исправлена/добавлена! Скоро прилетит обновление в программе ✨")
    msg = cb.get("message") or {}
    if msg.get("chat", {}).get("id") and msg.get("message_id"):
        _tg("editMessageReplyMarkup", {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"], "reply_markup": {"inline_keyboard": []}})


def _handle_message(msg: dict[str, Any]) -> None:
    chat_id = int(msg["chat"]["id"])
    user = msg.get("from") or {}
    _record_subscriber(chat_id, user.get("first_name", ""), user.get("username", ""))
    text = (msg.get("text") or msg.get("caption") or "").strip()
    has_media = bool(msg.get("photo") or msg.get("document"))

    if text in ("/start", "/help", "/menu"):
        _user_modes.pop(chat_id, None)
        _send(chat_id, WELCOME_TEXT, reply_markup=MENU_KB, parse_mode="Markdown")
        return
    if text == "🐞 Сообщить о баге":
        _user_modes[chat_id] = "bug"
        _send(chat_id, "Опиши, что пошло не так — можно сразу со скриншотом, фото колонки или файлом диагностики:", reply_markup=MENU_KB)
        return
    if text == "💡 Предложить идею":
        _user_modes[chat_id] = "idea"
        _send(chat_id, "Напиши, какую тему, часы или функцию хочется добавить (можно с картинкой-примером):", reply_markup=MENU_KB)
        return
    if text == "⬇️ Актуальная версия" or text == "/latest":
        _send(chat_id, _get_latest_release_text(), reply_markup=MENU_KB)
        return
    if text == "📋 Мои заявки" or text == "/my":
        mine = [t for t in _load_tickets() if int(t.get("chat_id") or 0) == chat_id][-10:]
        if not mine:
            _send(chat_id, "Пока нет ни одной заявки — просто напиши сюда, если что-то заметишь ✨", reply_markup=MENU_KB)
            return
        st_map = {"open": "⏳ новая", "in_progress": "👀 в работе", "done": "✅ готово"}
        lines = ["📋 Твои последние заявки:"]
        for t in reversed(mine):
            icon = "🐞" if t.get("kind") == "bug" else "💡"
            lines.append(f"{icon} #{t['id']} — {st_map.get(t.get('status'), '?')}: {(t.get('text') or '(вложение)')[:70]}")
        _send(chat_id, "\n".join(lines), reply_markup=MENU_KB)
        return

    if chat_id == OWNER_CHAT_ID and text.startswith("/bugs"):
        open_items = [t for t in _load_tickets() if t.get("status") in ("open", "in_progress")]
        if not open_items:
            _send(chat_id, "Открытых заявок нет ✓")
            return
        lines = [f"🐞 Открыто: {len(open_items)}"]
        for t in open_items[-15:]:
            lines.append(f"#{t['id']} [{t['kind']}] ({t['status']}) {t['author']}: {(t.get('text') or '')[:80]}" + (" 📎" if t.get("file_name") else ""))
        _send(chat_id, "\n".join(lines))
        return

    if chat_id == OWNER_CHAT_ID and text.startswith("/bugdone "):
        parts = text.split(None, 2)
        tid = parts[1].lstrip("#").lower() if len(parts) > 1 else ""
        note = parts[2] if len(parts) > 2 else ""
        with _lock:
            tp, found = _find_ticket_case_insensitive(tid) if _TID_RE.fullmatch(tid) else (None, None)
            if tp is not None and isinstance(found, dict):
                found["status"] = "done"
                if note:
                    found["note"] = note
                _write_atomic(tp, json.dumps(found, ensure_ascii=False, indent=2))
        if not found:
            _send(chat_id, f"Заявка #{tid} не найдена")
        else:
            _send(chat_id, f"✅ Закрыто #{found['id']}")
            author_chat = int(found.get("chat_id") or 0)
            if author_chat and author_chat != OWNER_CHAT_ID:
                _send(author_chat, f"✅ Заявка #{found['id']} готова!" + (f"\n{note}" if note else ""))
        return

    if chat_id == OWNER_CHAT_ID and text.startswith("/announce "):
        body = text[len("/announce "):].strip()
        subs = _load_json(SUBS_FILE, {})
        count = 0
        for s in (subs.values() if isinstance(subs, dict) else []):
            if _send(int(s["chat_id"]), body, reply_markup=MENU_KB).get("ok"):
                count += 1
            time.sleep(0.05)
        _send(chat_id, f"Разослано: {count} чел.")
        return

    if text.startswith("/bug "):
        _create_ticket(msg, "bug", text[5:])
        return
    if text.startswith("/idea "):
        _create_ticket(msg, "idea", text[6:])
        return
    if text or has_media:
        mode = _user_modes.pop(chat_id, None) or ("bug" if has_media else "idea")
        _create_ticket(msg, mode, text)


def _setup_bot_profile() -> None:
    _tg("setMyName", {"name": "Ditoo Studio ✨"})
    _tg("setMyShortDescription", {"short_description": "Поддержка и идеи для Ditoo Studio (Divoom Ditoo Pro) — баги, скриншоты, обновления."})
    _tg(
        "setMyDescription",
        {
            "description": (
                "Помощник Ditoo Studio для колонки Divoom Ditoo Pro.\n"
                "Присылайте баги, скриншоты, файлы диагностики и идеи новых тем — "
                "разработчик получит всё мгновенно и выпустит обновление прямо в программу."
            )
        },
    )
    _tg(
        "setMyCommands",
        {
            "commands": [
                {"command": "start", "description": "Главное меню"},
                {"command": "latest", "description": "Актуальная версия Ditoo Studio"},
                {"command": "my", "description": "Мои заявки"},
                {"command": "bug", "description": "Сообщить о баге"},
                {"command": "idea", "description": "Предложить идею"},
            ]
        },
    )


def _is_valid_message(msg: Any) -> bool:
    if not isinstance(msg, dict) or not isinstance(msg.get("chat"), dict):
        return False
    cid = msg["chat"].get("id")
    return isinstance(cid, int) and not isinstance(cid, bool)


def _process_updates(updates: list[Any], offset: int) -> int:
    for upd in updates:
        if not isinstance(upd, dict) or "update_id" not in upd:
            log.warning("Skipping malformed update: %s", type(upd).__name__)
            continue
        try:
            next_offset = max(offset, int(upd["update_id"]) + 1)
        except (TypeError, ValueError):
            log.warning("Skipping update with invalid update_id")
            continue
        try:
            if "callback_query" in upd:
                cb = upd["callback_query"]
                if isinstance(cb, dict):
                    _handle_callback(cb)
                else:
                    log.warning("Skipping malformed callback_query")
            elif "message" in upd:
                msg = upd["message"]
                if _is_valid_message(msg):
                    _handle_message(msg)
                else:
                    log.warning("Skipping malformed message")
        except Exception:
            log.exception("Update handling error %s; halting offset advance", upd.get("update_id"))
            break
        try:
            _write_atomic(OFFSET_FILE, str(next_offset))
        except OSError:
            log.exception("Failed to persist offset %s; halting batch", next_offset)
            break
        offset = next_offset
    return offset


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("TG_BOT_TOKEN is not set")
    _install_redacting_formatters()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    TICKETS_DIR.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_tickets()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: _stop.set())

    _tg("deleteWebhook", {"drop_pending_updates": False})
    _setup_bot_profile()
    offset = int(OFFSET_FILE.read_text().strip()) if OFFSET_FILE.exists() and OFFSET_FILE.read_text().strip().isdigit() else 0
    log.info("Ditoo feedback bot started (data=%s, repo=%s)", DATA_DIR, GITHUB_REPO)

    while not _stop.is_set():
        res = _tg("getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message", "callback_query"]}, timeout=35)
        if not res.get("ok"):
            time.sleep(3)
            continue
        updates = res.get("result") or []
        prev_offset = offset
        offset = _process_updates(updates, offset)
        if updates and offset == prev_offset:
            time.sleep(3)


if __name__ == "__main__":
    main()
