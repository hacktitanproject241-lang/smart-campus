"""Vercel Python Serverless Function entrypoint for SMART CAMPUS."""

from __future__ import annotations

import os
import sys
import tempfile

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("VERCEL", "1")

from server import AppContext, make_handler

ctx = AppContext(
    db_path=os.path.join(tempfile.gettempdir(), "campus.db"),
    storage_dir=os.path.join(tempfile.gettempdir(), "smart_campus_private"),
)
ctx.load_available_modules()

_BaseHandler = make_handler(ctx)


class handler(_BaseHandler):
    """Explicit BaseHTTPRequestHandler subclass for Vercel Python AST detection."""
    pass
