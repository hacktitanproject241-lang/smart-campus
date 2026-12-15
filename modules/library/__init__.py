"""Module initializer for Project 3: Smart Library Seat Management."""

from __future__ import annotations

import sqlite3
from typing import Any

from modules.library.routes import handle_library_api, render_library_page
from modules.library.schema import init_library_schema, seed_library_data


def init_module(conn: sqlite3.Connection, user_map: dict[str, int], ctx: Any) -> None:
    init_library_schema(conn)
    seed_library_data(conn, user_map)
    ctx.module_page_renderers["library"] = render_library_page
    ctx.module_api_routers.append(("/api/library/", handle_library_api))
