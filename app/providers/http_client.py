"""Zero-dependency HTTP JSON and SSE streaming client with thread-safe Keep-Alive connection pooling."""
import atexit
from collections import deque
from collections.abc import Iterator
import http.client
import json
import os
import ssl
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

_POOL_MAX_PER_HOST = 4
_POOL_IDLE_TTL_SEC = 60.0
_SSL_CONTEXT = ssl.create_default_context()


def _has_proxy_env() -> bool:
    return any(
        os.getenv(var, "").strip()
        for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")
    )


class KeepAliveHTTPPool:
    """Thread-safe pool of persistent HTTP/HTTPS connections avoiding repeated TCP+TLS handshakes."""

    def __init__(self, max_per_host: int = _POOL_MAX_PER_HOST, idle_ttl: float = _POOL_IDLE_TTL_SEC):
        self._max_per_host = max_per_host
        self._idle_ttl = idle_ttl
        self._lock = threading.Lock()
        self._pools: dict[tuple[str, str, int], deque[tuple[float, http.client.HTTPConnection]]] = {}
        self.reused_connections = 0
        self.created_connections = 0

    def _make_connection(self, scheme: str, host: str, port: int, timeout: int) -> http.client.HTTPConnection:
        self.created_connections += 1
        if scheme == "https":
            return http.client.HTTPSConnection(host, port, timeout=timeout, context=_SSL_CONTEXT)
        return http.client.HTTPConnection(host, port, timeout=timeout)

    def acquire(self, scheme: str, host: str, port: int, timeout: int) -> tuple[http.client.HTTPConnection, bool]:
        key = (scheme, host, port)
        now = time.monotonic()
        with self._lock:
            bucket = self._pools.get(key)
            while bucket:
                ts, conn = bucket.pop()
                if now - ts <= self._idle_ttl and conn.sock is not None:
                    conn.timeout = timeout
                    try:
                        conn.sock.settimeout(timeout)
                    except OSError:
                        self._safe_close(conn)
                        continue
                    self.reused_connections += 1
                    return conn, True
                self._safe_close(conn)
        return self._make_connection(scheme, host, port, timeout), False

    def release(self, scheme: str, host: str, port: int, conn: http.client.HTTPConnection) -> None:
        if conn.sock is None:
            return
        key = (scheme, host, port)
        now = time.monotonic()
        with self._lock:
            bucket = self._pools.setdefault(key, deque())
            while len(bucket) >= self._max_per_host:
                _old_ts, old_conn = bucket.popleft()
                self._safe_close(old_conn)
            bucket.append((now, conn))

    @staticmethod
    def _safe_close(conn: http.client.HTTPConnection) -> None:
        try:
            conn.close()
        except Exception:
            pass

    def close_all(self) -> None:
        with self._lock:
            for bucket in self._pools.values():
                while bucket:
                    _ts, conn = bucket.popleft()
                    self._safe_close(conn)
            self._pools.clear()


_DEFAULT_POOL = KeepAliveHTTPPool()
atexit.register(_DEFAULT_POOL.close_all)


def get_http_pool() -> KeepAliveHTTPPool:
    return _DEFAULT_POOL


def close_http_pool() -> None:
    _DEFAULT_POOL.close_all()


def _parse_url(url: str) -> tuple[str, str, int, str]:
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"URL inválida: {url}")
    port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return scheme, parsed.hostname, port, path


def _send_pooled_post(
    url: str,
    body_bytes: bytes,
    headers: dict[str, str],
    label: str,
    timeout: int,
) -> tuple[tuple[str, str, int], http.client.HTTPConnection, http.client.HTTPResponse]:
    scheme, host, port, path = _parse_url(url)
    req_headers = {
        "Content-Type": "application/json",
        "User-Agent": "SalTerrae/2.0",
        "Connection": "keep-alive",
        "Content-Length": str(len(body_bytes)),
        **headers,
    }
    last_exc: Exception | None = None
    for attempt in range(2):
        conn, was_reused = _DEFAULT_POOL.acquire(scheme, host, port, timeout)
        try:
            conn.request("POST", path, body=body_bytes, headers=req_headers)
            resp = conn.getresponse()
            return (scheme, host, port), conn, resp
        except (http.client.HTTPException, BrokenPipeError, ConnectionResetError, OSError) as exc:
            _DEFAULT_POOL._safe_close(conn)
            last_exc = exc
            # Retry once immediately if a reused keep-alive socket went stale
            if was_reused and attempt == 0:
                continue
            raise RuntimeError(f"Falha de conexão com {label}: {exc}") from exc
    raise RuntimeError(f"Falha de conexão com {label}: {last_exc}")


def post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    label: str = "API",
    timeout: int = 90,
) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if _has_proxy_env():
        req_headers = {
            "Content-Type": "application/json",
            "User-Agent": "SalTerrae/2.0",
            **headers,
        }
        request = Request(url, data=data, headers=req_headers)
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:600]
            raise RuntimeError(f"{label} HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise RuntimeError(f"Falha de conexão com {label}: {exc.reason}") from exc

    (scheme, host, port), conn, resp = _send_pooled_post(url, data, headers, label, timeout)
    try:
        raw = resp.read()
        status = resp.status
        will_close = resp.will_close
    except Exception as exc:
        _DEFAULT_POOL._safe_close(conn)
        raise RuntimeError(f"Falha ao ler resposta de {label}: {exc}") from exc

    if will_close:
        _DEFAULT_POOL._safe_close(conn)
    else:
        _DEFAULT_POOL.release(scheme, host, port, conn)

    if status >= 400:
        detail = raw.decode("utf-8", "replace")[:600]
        raise RuntimeError(f"{label} HTTP {status}: {detail}")
    return json.loads(raw)


def _iter_sse_lines(stream) -> Iterator[tuple[str, str]]:
    event_name = ""
    data_lines: list[str] = []
    for raw_line in stream:
        line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
        if not line:
            if data_lines:
                yield event_name, "\n".join(data_lines)
                event_name = ""
                data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    if data_lines:
        yield event_name, "\n".join(data_lines)


def post_sse_stream(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    label: str = "API",
    timeout: int = 120,
) -> Iterator[tuple[str, str]]:
    """Sends a POST request over a pooled Keep-Alive connection and yields SSE `(event, data)` pairs."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sse_headers = {"Accept": "text/event-stream", **headers}

    if _has_proxy_env():
        req_headers = {
            "Content-Type": "application/json",
            "User-Agent": "SalTerrae/2.0",
            **sse_headers,
        }
        request = Request(url, data=data, headers=req_headers)
        try:
            with urlopen(request, timeout=timeout) as response:
                yield from _iter_sse_lines(response)
            return
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:600]
            raise RuntimeError(f"{label} HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise RuntimeError(f"Falha de conexão com {label}: {exc.reason}") from exc

    (scheme, host, port), conn, resp = _send_pooled_post(url, data, sse_headers, label, timeout)
    completed_cleanly = False
    try:
        if resp.status >= 400:
            detail = resp.read().decode("utf-8", "replace")[:600]
            status = resp.status
            if resp.will_close:
                _DEFAULT_POOL._safe_close(conn)
            else:
                _DEFAULT_POOL.release(scheme, host, port, conn)
            raise RuntimeError(f"{label} HTTP {status}: {detail}")

        yield from _iter_sse_lines(resp)
        completed_cleanly = True
    finally:
        if completed_cleanly and not resp.will_close:
            _DEFAULT_POOL.release(scheme, host, port, conn)
        else:
            _DEFAULT_POOL._safe_close(conn)
