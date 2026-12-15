"""In-process HTTP test client for BaseHTTPRequestHandler without opening TCP sockets."""

from __future__ import annotations

import io
import json
import uuid
from email.message import Message
from http.server import BaseHTTPRequestHandler
from typing import Any


class _DummySocket:
    def __init__(self, request_bytes: bytes) -> None:
        self._rfile = io.BytesIO(request_bytes)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args: Any, **kwargs: Any) -> Any:
        if "r" in mode:
            return self._rfile
        return self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        pass


class InProcessClient:
    """Dispatches raw HTTP requests through a BaseHTTPRequestHandler subclass."""

    def __init__(self, handler_cls: type[BaseHTTPRequestHandler]) -> None:
        self.handler_cls = handler_cls
        self.cookies: dict[str, str] = {}

    def request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
        use_session_cookies: bool = True,
    ) -> tuple[int, dict[str, str], bytes]:
        req_headers = dict(headers or {})
        body_bytes = raw_body or b""
        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        if body_bytes:
            req_headers["Content-Length"] = str(len(body_bytes))
        if use_session_cookies and self.cookies and "Cookie" not in req_headers:
            req_headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        req_headers.setdefault("Host", "127.0.0.1")

        header_lines = "".join(f"{k}: {v}\r\n" for k, v in req_headers.items())
        raw_request = f"{method} {path} HTTP/1.1\r\n{header_lines}\r\n".encode("utf-8") + body_bytes

        sock = _DummySocket(raw_request)
        # BaseHTTPRequestHandler.__init__ parses and handles the single request immediately
        self.handler_cls(sock, ("127.0.0.1", 50000), None)

        raw_resp = sock._wfile.getvalue()
        head, _, resp_body = raw_resp.partition(b"\r\n\r\n")
        head_lines = head.decode("iso-8859-1").split("\r\n")
        status_line = head_lines[0]
        status_code = int(status_line.split(" ", 2)[1])

        resp_headers: dict[str, str] = {}
        for line in head_lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                lk = k.strip().lower()
                val = v.strip()
                resp_headers[lk] = val
                if lk == "set-cookie" and use_session_cookies:
                    nv = val.split(";", 1)[0]
                    if "=" in nv:
                        ck, cv = nv.split("=", 1)
                        if cv == "" or "max-age=0" in val.lower():
                            self.cookies.pop(ck.strip(), None)
                        else:
                            self.cookies[ck.strip()] = cv.strip()
        return status_code, resp_headers, resp_body

    def post_multipart(
        self,
        path: str,
        fields: dict[str, str],
        files: dict[str, tuple[str, str, bytes]] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        boundary = f"----SmartCampusBoundary{uuid.uuid4().hex}"
        chunks: list[bytes] = []
        for k, v in fields.items():
            chunks.append(f"--{boundary}\r\n".encode("utf-8"))
            chunks.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
            chunks.append(v.encode("utf-8") + b"\r\n")
        for field_name, (filename, ctype, data) in (files or {}).items():
            chunks.append(f"--{boundary}\r\n".encode("utf-8"))
            chunks.append(
                f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
            )
            chunks.append(data + b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(chunks)
        return self.request(
            "POST",
            path,
            raw_body=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def login(self, email: str, password: str) -> tuple[int, dict[str, Any]]:
        status, _, raw = self.request("POST", "/api/auth/login", json_body={"email": email, "password": password})
        return status, json.loads(raw.decode("utf-8"))

    def logout(self) -> None:
        self.request("POST", "/api/auth/logout")
        self.cookies.clear()
