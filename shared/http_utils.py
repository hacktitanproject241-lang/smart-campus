"""Shared HTTP request/response utilities and rate limiter."""

from __future__ import annotations

import json
import mimetypes
import os
import threading
import time
from http.server import BaseHTTPRequestHandler
from typing import Any


class SimpleRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client/action."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.time()
        cutoff = now - window_seconds
        with self._lock:
            entries = [ts for ts in self._hits.get(key, []) if ts > cutoff]
            if len(entries) >= max_requests:
                self._hits[key] = entries
                return False
            entries.append(now)
            self._hits[key] = entries
            return True


def read_request_body(handler: BaseHTTPRequestHandler, max_bytes: int = 12 * 1024 * 1024) -> bytes:
    """Read HTTP request body safely with content-length bounds."""
    raw_len = handler.headers.get("Content-Length", "0")
    try:
        length = int(raw_len)
    except ValueError as exc:
        raise ValueError("Invalid Content-Length header") from exc
    if length < 0 or length > max_bytes:
        raise ValueError(f"Request payload exceeds maximum allowed size ({max_bytes} bytes)")
    if length == 0:
        return b""
    return handler.rfile.read(length)


def read_json_body(handler: BaseHTTPRequestHandler, max_bytes: int = 1024 * 1024) -> dict[str, Any]:
    """Read and parse JSON request body."""
    raw = read_request_body(handler, max_bytes=max_bytes)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid JSON payload") from exc
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


def send_json(
    handler: BaseHTTPRequestHandler,
    status: int,
    payload: Any,
    extra_headers: list[tuple[str, str]] | None = None,
) -> None:
    """Send JSON response with security headers."""
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Cache-Control", "no-store")
    if extra_headers:
        for k, v in extra_headers:
            handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(body)


def send_html(handler: BaseHTTPRequestHandler, status: int, html: str) -> None:
    """Send HTML document response with standard security headers."""
    body = html.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.end_headers()
    handler.wfile.write(body)


def send_bytes(
    handler: BaseHTTPRequestHandler,
    status: int,
    data: bytes,
    content_type: str,
    download_filename: str | None = None,
) -> None:
    """Send binary payload (e.g., private photo/evidence) safely."""
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Cache-Control", "private, no-store")
    if download_filename:
        safe_name = os.path.basename(download_filename).replace('"', "")
        handler.send_header("Content-Disposition", f'inline; filename="{safe_name}"')
    handler.end_headers()
    handler.wfile.write(data)


def serve_static_file(handler: BaseHTTPRequestHandler, base_dir: str, rel_path: str) -> bool:
    """Safely serve a file inside base_dir preventing path traversal."""
    clean_rel = os.path.normpath(rel_path).lstrip("\\/")
    if clean_rel.startswith(".."):
        return False
    abs_base = os.path.abspath(base_dir)
    abs_target = os.path.abspath(os.path.join(abs_base, clean_rel))
    if not abs_target.startswith(abs_base + os.sep) and abs_target != abs_base:
        return False
    if not os.path.isfile(abs_target):
        return False
    ctype, _ = mimetypes.guess_type(abs_target)
    with open(abs_target, "rb") as f:
        data = f.read()
    handler.send_response(200)
    handler.send_header("Content-Type", ctype or "application/octet-stream")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(data)
    return True

