"""Host CLI to inspect/close Ditoo Studio Telegram feedback tickets & announce releases."""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_FILE = ROOT / ".secrets" / "ditoo_bot_token.txt"
DEFAULT_DATA_DIR = Path(r"\\192.168.1.100\share\ditoo_feedback")
_TID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _load_json(path: Path, default, *, strict: bool = True):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        level = "Error" if strict else "Warning"
        print(f"{level}: failed to read JSON {path}: {exc}", file=sys.stderr)
        if strict:
            sys.exit(1)
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _migrate_legacy(data_dir: Path) -> None:
    legacy = data_dir / "tickets.json"
    tdir = data_dir / "tickets"
    if not legacy.exists():
        return
    tdir.mkdir(parents=True, exist_ok=True)
    bak = data_dir / "tickets.json.bak"
    if not bak.exists():
        tmp = bak.with_name(f"{bak.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        try:
            tmp.write_bytes(legacy.read_bytes())
            os.replace(tmp, bak)
        except OSError as exc:
            print(f"Warning: failed to backup legacy {legacy}: {exc}", file=sys.stderr)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    raw = _load_json(legacy, None, strict=False)
    if raw is None:
        return
    if isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict) and _TID_RE.fullmatch(str(it.get("id", ""))):
                tp = tdir / f"{it['id']}.json"
                if not tp.exists():
                    _save_json(tp, it)
    if legacy.exists():
        try:
            os.replace(legacy, data_dir / "tickets.json.migrated")
        except OSError as exc:
            print(f"Warning: failed to archive legacy {legacy}: {exc}", file=sys.stderr)


def _load_all_tickets(data_dir: Path) -> tuple[list[dict], dict[str, Path]]:
    _migrate_legacy(data_dir)
    tdir = data_dir / "tickets"
    if not tdir.exists():
        return [], {}
    items: list[dict] = []
    paths: dict[str, Path] = {}
    for p in sorted(tdir.glob("*.json")):
        data = _load_json(p, None, strict=False)
        if isinstance(data, dict) and data.get("id"):
            items.append(data)
            key = str(data["id"]).lower()
            if key in paths:
                print(
                    f"Warning: duplicate case-insensitive ticket id {data['id']!r}: keeping {paths[key].name}, skipping {p.name}",
                    file=sys.stderr,
                )
            else:
                paths[key] = p
    items.sort(key=lambda x: int(x.get("created_at", 0) or 0))
    return items, paths


def _tg_send(chat_id: int, text: str) -> bool:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    req = urllib.request.Request(
        url,
        data=json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return bool(json.loads(r.read().decode("utf-8")).get("ok"))


def main() -> None:
    ap = argparse.ArgumentParser(description="Ditoo Studio Telegram tickets CLI")
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)

    ls = sub.add_parser("list", help="List tickets")
    ls.add_argument("--all", action="store_true", help="Include closed tickets")

    done = sub.add_parser("done", help="Close ticket and optionally notify author")
    done.add_argument("ticket_id")
    done.add_argument("note", nargs="?", default="")

    ann = sub.add_parser("announce", help="Notify all subscribers about a new release")
    ann.add_argument("message")

    args = ap.parse_args()
    subs_path = args.data_dir / "subscribers.json"

    try:
        if args.cmd == "list":
            tickets, _ = _load_all_tickets(args.data_dir)
            if not args.all:
                tickets = [t for t in tickets if t.get("status") in ("open", "in_progress")]
            if not tickets:
                print("No matching tickets.")
                return
            for t in tickets:
                att = f" [file={t['file_name']}]" if t.get("file_name") else ""
                print(f"#{t['id']} [{t.get('kind')}] ({t.get('status')}) {t.get('author')}: {t.get('text','')}{att}")
        elif args.cmd == "done":
            tickets, paths = _load_all_tickets(args.data_dir)
            tid = args.ticket_id.lstrip("#").lower()
            found = next((t for t in tickets if str(t.get("id", "")).lower() == tid), None)
            if not found:
                print(f"Ticket #{tid} not found", file=sys.stderr)
                sys.exit(1)
            tp = paths[tid]
            fresh = _load_json(tp, found)
            fresh["status"] = "done"
            fresh["note"] = args.note
            _save_json(tp, fresh)
            print(f"Closed #{fresh['id']} (saved {tp.name}).")
            msg = f"✅ Заявка #{fresh['id']} выполнена!" + (f"\n{args.note}" if args.note else "")
            if fresh.get("chat_id"):
                try:
                    ok = _tg_send(int(fresh["chat_id"]), msg)
                    if ok:
                        print(f"Telegram notification sent to {fresh.get('chat_id')}.")
                    else:
                        print(f"Telegram notification failed for {fresh.get('chat_id')}: ok=False", file=sys.stderr)
                except Exception as exc:
                    print(
                        f"Telegram notification failed for {fresh.get('chat_id')}: {type(exc).__name__}",
                        file=sys.stderr,
                    )
            else:
                print("Telegram notification skipped (no chat_id).")
        elif args.cmd == "announce":
            subs = _load_json(subs_path, {})
            if not isinstance(subs, dict):
                print(f"Warning: expected dict in {subs_path}, got {type(subs).__name__}", file=sys.stderr)
                subs = {}
            sent = 0
            for s in subs.values():
                if not isinstance(s, dict) or not s.get("chat_id"):
                    continue
                try:
                    if _tg_send(int(s["chat_id"]), args.message):
                        sent += 1
                except Exception as exc:
                    print(f"Failed for {s.get('chat_id')}: {type(exc).__name__}", file=sys.stderr)
            print(f"Announced to {sent} subscriber(s).")
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
