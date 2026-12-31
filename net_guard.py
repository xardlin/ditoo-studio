"""Shared SSRF-safe pinned HTTPS fetcher and atomic file writers."""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import socket
import ssl
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Collection

_SSL_CTX = ssl.create_default_context()
DEFAULT_USER_AGENT = "ditoo-studio/1.9"


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def atomic_write_json(path: Path, data: Any, *, indent: int | None = 2) -> None:
    kwargs: dict[str, Any] = {"ensure_ascii": False}
    if indent is not None:
        kwargs["indent"] = indent
    else:
        kwargs["separators"] = (",", ":")
    atomic_write_text(path, json.dumps(data, **kwargs))


def resolve_public_ip(
    url: str,
    allowed_hosts: Collection[str] | None = None,
    *,
    require_port_443: bool = True,
) -> tuple[str, str, int, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Разрешены только https:// ссылки")
    host = parsed.hostname.lower()
    if allowed_hosts is not None and host not in {h.lower() for h in allowed_hosts}:
        raise ValueError("Источник не входит в список разрешённых")
    port = parsed.port or 443
    if require_port_443 and port != 443:
        raise ValueError("Разрешён только порт 443")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Не удалось разрешить домен") from exc
    if not infos:
        raise ValueError("Не удалось разрешить домен")
    pinned_ip = ""
    for info in infos:
        ip_str = info[4][0]
        ip = ipaddress.ip_address(ip_str)
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ValueError("Запрещён доступ к локальным/приватным адресам")
        if not pinned_ip:
            pinned_ip = ip_str
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return host, pinned_ip, port, path


def fetch_public_bytes(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    allowed_hosts: Collection[str] | None = None,
    max_bytes: int = 8 * 1024 * 1024,
    connect_timeout: float = 5.0,
    read_timeout: float = 15.0,
    max_redirects: int = 5,
    user_agent: str = DEFAULT_USER_AGENT,
) -> tuple[bytes, str]:
    """Fetch an HTTPS resource with DNS validation, IP pinning, redirect checks, and byte cap."""
    cur_url = url
    redirects = max(0, int(max_redirects)) if method.upper() == "GET" else 0
    for _ in range(redirects + 1):
        host, pinned_ip, port, path = resolve_public_ip(cur_url, allowed_hosts=allowed_hosts)
        conn = http.client.HTTPSConnection(host, port, timeout=read_timeout, context=_SSL_CTX)
        raw_sock = None
        try:
            raw_sock = socket.create_connection((pinned_ip, port), timeout=connect_timeout)
            raw_sock.settimeout(read_timeout)
            try:
                tls_sock = _SSL_CTX.wrap_socket(raw_sock, server_hostname=host)
            except Exception:
                raw_sock.close()
                raise
            tls_sock.settimeout(read_timeout)
            conn.sock = tls_sock
            req_headers = {"Host": host, "User-Agent": user_agent}
            if headers:
                req_headers.update(headers)
            if body is not None and not any(k.lower() == "content-length" for k in req_headers):
                req_headers["Content-Length"] = str(len(body))
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                if method.upper() != "GET":
                    raise ValueError(f"Неожиданный редирект HTTP {resp.status}")
                loc = resp.getheader("Location")
                if not loc:
                    raise ValueError("Пустой редирект")
                cur_url = urllib.parse.urljoin(cur_url, loc)
                continue
            if resp.status != 200:
                raise ValueError(f"Сервер вернул HTTP {resp.status}")
            buf = bytearray()
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    raise ValueError("Ответ сервера превышает допустимый размер")
            return bytes(buf), cur_url
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Не удалось скачать по ссылке: {exc}") from exc
        finally:
            conn.close()
    raise ValueError("Слишком много редиректов")


def fetch_public_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    allowed_hosts: Collection[str] | None = None,
    max_bytes: int = 2 * 1024 * 1024,
    connect_timeout: float = 4.0,
    read_timeout: float = 10.0,
    max_redirects: int = 3,
    user_agent: str = DEFAULT_USER_AGENT,
) -> object:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    raw, _ = fetch_public_bytes(
        url,
        method=method,
        body=body,
        headers=headers,
        allowed_hosts=allowed_hosts,
        max_bytes=max_bytes,
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        max_redirects=max_redirects,
        user_agent=user_agent,
    )
    return json.loads(raw.decode("utf-8"))
