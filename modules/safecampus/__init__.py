"""Module initializer for Project 2: SafeCampus."""

from __future__ import annotations

import sqlite3
from typing import Any

from modules.safecampus.routes import handle_safecampus_api, render_safecampus_page
from modules.safecampus.schema import init_safecampus_schema, seed_safecampus_data


def init_module(conn: sqlite3.Connection, user_map: dict[str, int], ctx: Any) -> None:
    init_safecampus_schema(conn)
    seed_safecampus_data(conn, user_map)
    ctx.module_page_renderers["safecampus"] = render_safecampus_page
    ctx.module_api_routers.append(("/api/safecampus/", handle_safecampus_api))
