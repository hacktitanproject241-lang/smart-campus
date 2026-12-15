"""Module initializer for Project 1: Lost ID Card & Belongings Management."""

from __future__ import annotations

import sqlite3
from typing import Any

from modules.lost_id.routes import handle_lost_id_api, render_lost_id_page
from modules.lost_id.schema import init_lost_id_schema, seed_lost_id_data


def init_module(conn: sqlite3.Connection, user_map: dict[str, int], ctx: Any) -> None:
    init_lost_id_schema(conn)
    seed_lost_id_data(conn, user_map)
    ctx.module_page_renderers["lost_id"] = render_lost_id_page
    ctx.module_api_routers.append(("/api/lost-id/", handle_lost_id_api))
