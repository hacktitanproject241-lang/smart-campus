"""Unified SMART CAMPUS HTTP Server & Application Factory."""

from __future__ import annotations

import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from shared.db_core import (
    DEFAULT_DB_PATH,
    PRIVATE_STORAGE_DIR,
    db_session,
    init_core_schema,
    seed_core_users,
    write_audit_log,
)
from shared.http_utils import (
    SimpleRateLimiter,
    read_json_body,
    send_html,
    send_json,
    serve_static_file,
)
from shared.security import (
    create_session_token,
    parse_cookies,
    verify_password,
    verify_session_token,
)
from templates.pages import render_landing_page, render_login_page, render_module_placeholder


SESSION_COOKIE_NAME = "smart_campus_session"


class AppContext:
    """Shared runtime configuration and module registry."""

    def __init__(
        self,
        db_path: str = DEFAULT_DB_PATH,
        storage_dir: str = PRIVATE_STORAGE_DIR,
        secret_key: str | None = None,
    ) -> None:
        self.db_path = db_path
        self.storage_dir = storage_dir
        self.secret_key = secret_key or os.environ.get("SMART_CAMPUS_SECRET") or "dev-smart-campus-secret-change-in-prod"
        self.rate_limiter = SimpleRateLimiter()
        self.module_statuses: dict[str, str] = {
            "lost_id": "under_development",
            "safecampus": "under_development",
            "library": "under_development",
        }
        self.module_page_renderers: dict[str, Callable[[dict[str, Any] | None], str]] = {}
        self.module_api_routers: list[tuple[str, Callable[..., bool]]] = []

    def load_available_modules(self) -> None:
        """Initialize core DB and any implemented modules cleanly."""
        os.makedirs(self.storage_dir, exist_ok=True)
        with db_session(self.db_path) as conn:
            init_core_schema(conn)
            user_map = seed_core_users(conn)

            # Module 1: Lost ID Card & Belongings
            try:
                from modules.lost_id import init_module as init_lost_id

                init_lost_id(conn, user_map, self)
                self.module_statuses["lost_id"] = "ready"
            except ImportError:
                pass

            # Module 2: SafeCampus
            try:
                from modules.safecampus import init_module as init_safecampus

                init_safecampus(conn, user_map, self)
                self.module_statuses["safecampus"] = "ready"
            except ImportError:
                pass

            # Module 3: Smart Library
            try:
                from modules.library import init_module as init_library

                init_library(conn, user_map, self)
                self.module_statuses["library"] = "ready"
            except ImportError:
                pass


def make_handler(ctx: AppContext) -> type[BaseHTTPRequestHandler]:
    static_dir = os.path.join(ROOT_DIR, "static")

    class SmartCampusHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep server logs quiet during normal test runs unless verbose
            if os.environ.get("SMART_CAMPUS_QUIET") == "1":
                return
            super().log_message(format, *args)

        def get_current_user(self) -> dict[str, Any] | None:
            cookies = parse_cookies(self.headers.get("Cookie"))
            token = cookies.get(SESSION_COOKIE_NAME)
            if not token:
                return None
            payload = verify_session_token(token, ctx.secret_key)
            if not payload or "uid" not in payload:
                return None
            with db_session(ctx.db_path) as conn:
                row = conn.execute(
                    "SELECT id, college_user_id, name, email, role, department FROM users WHERE id = ?",
                    (int(payload["uid"]),),
                ).fetchone()
                return dict(row) if row else None

        def client_ip(self) -> str:
            return self.client_address[0] if self.client_address else "unknown"

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            user = self.get_current_user()

            try:
                if path.startswith("/static/"):
                    rel = path[len("/static/"):]
                    if serve_static_file(self, static_dir, rel):
                        return
                    send_json(self, 404, {"error": "Static asset not found"})
                    return

                if path == "/":
                    send_html(self, 200, render_landing_page(user, ctx.module_statuses))
                    return

                if path == "/login":
                    next_url = query.get("next", ["/"])[0]
                    send_html(self, 200, render_login_page(user, next_url))
                    return

                if path == "/lost-id":
                    if "lost_id" in ctx.module_page_renderers:
                        send_html(self, 200, ctx.module_page_renderers["lost_id"](user))
                    else:
                        send_html(
                            self,
                            200,
                            render_module_placeholder(
                                "Lost ID Card & Belongings",
                                "lost-id",
                                "Lost ID Card & Belongings Management",
                                "Report lost/found ID cards and belongings, auto-match cards, request replacements, and verify card validity.",
                                user,
                            ),
                        )
                    return

                if path == "/safecampus":
                    if "safecampus" in ctx.module_page_renderers:
                        send_html(self, 200, ctx.module_page_renderers["safecampus"](user))
                    else:
                        send_html(
                            self,
                            200,
                            render_module_placeholder(
                                "SafeCampus",
                                "safecampus",
                                "SafeCampus — Ragging & Harassment Reporting",
                                "Confidential/anonymous reporting, status tracking, awareness resources, and verified emergency support.",
                                user,
                            ),
                        )
                    return

                if path == "/library":
                    if "library" in ctx.module_page_renderers:
                        send_html(self, 200, ctx.module_page_renderers["library"](user))
                    else:
                        send_html(
                            self,
                            200,
                            render_module_placeholder(
                                "Smart Library",
                                "library",
                                "Smart Library — Seat Booking & Occupancy Management",
                                "Interactive floor and section seat map, slot booking, cancellation, software check-in, and librarian management.",
                                user,
                            ),
                        )
                    return

                if path == "/api/health":
                    send_json(self, 200, {"status": "ok", "modules": ctx.module_statuses})
                    return

                if path == "/api/auth/me":
                    if not user:
                        send_json(self, 401, {"error": "Authentication required"})
                        return
                    send_json(self, 200, {"user": user})
                    return

                if path == "/api/notifications":
                    if not user:
                        send_json(self, 401, {"error": "Authentication required"})
                        return
                    with db_session(ctx.db_path) as conn:
                        rows = conn.execute(
                            """
                            SELECT id, module, message, read, created_at
                            FROM notifications
                            WHERE user_id = ?
                            ORDER BY id DESC
                            LIMIT 30
                            """,
                            (user["id"],),
                        ).fetchall()
                    send_json(self, 200, {"notifications": [dict(r) for r in rows]})
                    return

                for prefix, router in ctx.module_api_routers:
                    if path.startswith(prefix):
                        if router("GET", path, query, self, user, ctx):
                            return

                send_json(self, 404, {"error": "Endpoint not found"})
            except ValueError as exc:
                send_json(self, 400, {"error": str(exc)})
            except Exception as exc:
                print(f"[SERVER ERROR] GET {path}: {exc}")
                send_json(self, 500, {"error": "Internal server error"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            user = self.get_current_user()

            try:
                if path == "/api/auth/login":
                    if not ctx.rate_limiter.allow(f"login:{self.client_ip()}", max_requests=40, window_seconds=60):
                        send_json(self, 429, {"error": "Too many login attempts. Please wait a minute."})
                        return
                    body = read_json_body(self)
                    email = str(body.get("email", "")).strip().lower()
                    password = str(body.get("password", ""))
                    if not email or not password:
                        send_json(self, 400, {"error": "Email and password are required"})
                        return
                    with db_session(ctx.db_path) as conn:
                        row = conn.execute(
                            "SELECT id, college_user_id, name, email, password_hash, role, department FROM users WHERE lower(email) = ?",
                            (email,),
                        ).fetchone()
                        if not row or not verify_password(password, row["password_hash"]):
                            send_json(self, 401, {"error": "Invalid college email or password"})
                            return
                        write_audit_log(conn, "auth", row["id"], "USER_LOGIN", "User", row["id"], f"Role={row['role']}")
                    token = create_session_token({"uid": row["id"], "role": row["role"]}, ctx.secret_key)
                    cookie = f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400"
                    user_safe = {
                        "id": row["id"],
                        "college_user_id": row["college_user_id"],
                        "name": row["name"],
                        "email": row["email"],
                        "role": row["role"],
                        "department": row["department"],
                    }
                    send_json(self, 200, {"user": user_safe}, extra_headers=[("Set-Cookie", cookie)])
                    return

                if path == "/api/auth/logout":
                    cookie = f"{SESSION_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
                    send_json(self, 200, {"ok": True}, extra_headers=[("Set-Cookie", cookie)])
                    return

                if path == "/api/notifications/read-all":
                    if not user:
                        send_json(self, 401, {"error": "Authentication required"})
                        return
                    with db_session(ctx.db_path) as conn:
                        conn.execute("UPDATE notifications SET read = 1 WHERE user_id = ?", (user["id"],))
                    send_json(self, 200, {"ok": True})
                    return

                for prefix, router in ctx.module_api_routers:
                    if path.startswith(prefix):
                        if router("POST", path, query, self, user, ctx):
                            return

                send_json(self, 404, {"error": "Endpoint not found"})
            except ValueError as exc:
                send_json(self, 400, {"error": str(exc)})
            except Exception as exc:
                print(f"[SERVER ERROR] POST {path}: {exc}")
                send_json(self, 500, {"error": "Internal server error"})

        def do_PATCH(self) -> None:
            self._dispatch_method("PATCH")

        def do_DELETE(self) -> None:
            self._dispatch_method("DELETE")

        def _dispatch_method(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            user = self.get_current_user()
            try:
                for prefix, router in ctx.module_api_routers:
                    if path.startswith(prefix):
                        if router(method, path, query, self, user, ctx):
                            return
                send_json(self, 404, {"error": "Endpoint not found"})
            except ValueError as exc:
                send_json(self, 400, {"error": str(exc)})
            except Exception as exc:
                print(f"[SERVER ERROR] {method} {path}: {exc}")
                send_json(self, 500, {"error": "Internal server error"})

    return SmartCampusHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: str = DEFAULT_DB_PATH,
    storage_dir: str = PRIVATE_STORAGE_DIR,
    secret_key: str | None = None,
) -> tuple[ThreadingHTTPServer, AppContext]:
    ctx = AppContext(db_path=db_path, storage_dir=storage_dir, secret_key=secret_key)
    ctx.load_available_modules()
    httpd = ThreadingHTTPServer((host, port), make_handler(ctx))
    return httpd, ctx


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    httpd, ctx = create_server(host=host, port=port)
    print(f"SMART CAMPUS server running at http://{host}:{port}")
    print(f"Module statuses: {ctx.module_statuses}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down SMART CAMPUS server.")
        httpd.server_close()
