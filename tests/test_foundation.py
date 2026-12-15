"""Tests for Phase 1: Unified Smart Campus foundation, landing page, auth, and navigation."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ["SMART_CAMPUS_QUIET"] = "1"

from server import AppContext, make_handler
from shared.test_client import InProcessClient


class TestUnifiedFoundation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_campus.db")
        self.storage_dir = os.path.join(self.tmp.name, "storage")
        self.ctx = AppContext(
            db_path=self.db_path,
            storage_dir=self.storage_dir,
            secret_key="test-secret-key",
        )
        self.ctx.load_available_modules()
        self.client = InProcessClient(make_handler(self.ctx))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_landing_page_and_module_navigation(self) -> None:
        status, _, raw = self.client.request("GET", "/")
        html = raw.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("SMART CAMPUS", html)
        self.assertIn("Lost ID Card &amp; Belongings", html)
        self.assertIn("SafeCampus", html)
        self.assertIn("Smart Library Seat Management", html)
        self.assertIn('href="/lost-id"', html)
        self.assertIn('href="/safecampus"', html)
        self.assertIn('href="/library"', html)

        for route in ("/lost-id", "/safecampus", "/library", "/login"):
            r_status, _, r_raw = self.client.request("GET", route)
            self.assertEqual(r_status, 200, f"Route {route} failed")
            self.assertIn("SMART CAMPUS", r_raw.decode("utf-8"))

    def test_static_assets_and_auth_flow(self) -> None:
        css_status, _, css_raw = self.client.request("GET", "/static/css/campus.css")
        self.assertEqual(css_status, 200)
        self.assertIn(".project-card", css_raw.decode("utf-8"))

        # Unauthenticated /api/auth/me returns 401
        me_status, _, _ = self.client.request("GET", "/api/auth/me")
        self.assertEqual(me_status, 401)

        # Login with seeded student account
        login_status, data = self.client.login("aarav.student@college.edu", "Student123!")
        self.assertEqual(login_status, 200)
        self.assertEqual(data["user"]["role"], "student")

        # Authenticated /api/auth/me succeeds
        me_status2, _, me_raw = self.client.request("GET", "/api/auth/me")
        self.assertEqual(me_status2, 200)
        self.assertEqual(json.loads(me_raw.decode("utf-8"))["user"]["email"], "aarav.student@college.edu")


if __name__ == "__main__":
    unittest.main()
