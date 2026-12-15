"""Shared cryptographic, session, validation, and multipart upload helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from email.parser import BytesParser
from email.policy import default as email_policy
from typing import Any


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password using scrypt with a random 16-byte salt."""
    if salt is None:
        salt = os.urandom(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${base64.b64encode(salt).decode('ascii')}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    try:
        scheme, salt_b64, digest_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_session_token(payload: dict[str, Any], secret: str, ttl_seconds: int = 86400) -> str:
    """Create an HMAC-SHA256 signed session token."""
    body = dict(payload)
    body["exp"] = int(time.time()) + ttl_seconds
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), b64_payload.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{b64_payload}.{b64_sig}"


def verify_session_token(token: str, secret: str) -> dict[str, Any] | None:
    """Verify an HMAC-SHA256 signed session token and return payload if valid and unexpired."""
    if not token or "." not in token:
        return None
    try:
        b64_payload, b64_sig = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode("utf-8"), b64_payload.encode("ascii"), hashlib.sha256
        ).digest()
        padded_sig = b64_sig + "=" * (-len(b64_sig) % 4)
        actual_sig = base64.urlsafe_b64decode(padded_sig.encode("ascii"))
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        padded_payload = b64_payload + "=" * (-len(b64_payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded_payload.encode("ascii")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def parse_cookies(cookie_header: str | None) -> dict[str, str]:
    """Parse HTTP Cookie header into a dictionary."""
    cookies: dict[str, str] = {}
    if not cookie_header:
        return cookies
    for part in cookie_header.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    return cookies


def normalize_card_number(card_number: str) -> str:
    """Normalize ID card numbers for consistent matching."""
    return re.sub(r"\s+", "", card_number.strip()).upper()


def validate_image_magic_bytes(data: bytes) -> str | None:
    """Return canonical image extension ('png', 'jpg', 'webp') if magic bytes match, else None."""
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def validate_evidence_magic_bytes(data: bytes, declared_ext: str = "") -> tuple[str, str] | None:
    """Validate safe evidence upload magic bytes. Returns (ext, mime_type) or None."""
    img_ext = validate_image_magic_bytes(data)
    if img_ext == "png":
        return ("png", "image/png")
    if img_ext == "jpg":
        return ("jpg", "image/jpeg")
    if img_ext == "webp":
        return ("webp", "image/webp")
    if data.startswith(b"%PDF-"):
        return ("pdf", "application/pdf")
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return ("mp3", "audio/mpeg")
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return ("mp4", "video/mp4")
    if declared_ext.lower() == ".txt" and b"\x00" not in data[:4096]:
        return ("txt", "text/plain; charset=utf-8")
    return None


def parse_multipart_form(content_type: str, body: bytes) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Parse multipart/form-data cleanly using Python's email parser."""
    fields: dict[str, str] = {}
    files: dict[str, dict[str, Any]] = {}
    if not content_type or "multipart/form-data" not in content_type.lower():
        return fields, files
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_policy).parsebytes(header + body)
    if not msg.is_multipart():
        return fields, files
    for part in msg.iter_parts():
        disp = part.get("Content-Disposition", "")
        if not disp:
            continue
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename is not None:
            if filename:
                files[name] = {
                    "filename": os.path.basename(filename),
                    "content_type": part.get_content_type(),
                    "data": payload,
                }
        else:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def generate_reference_code(prefix: str, length: int = 8) -> str:
    """Generate an unpredictable uppercase alphanumeric reference code."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    token = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{prefix}-{token}"

