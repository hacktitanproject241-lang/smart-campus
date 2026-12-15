"""Comprehensive tests for Project 2: SafeCampus safeguarding, isolation, and workflows."""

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
from shared.db_core import db_session
from shared.test_client import InProcessClient

VALID_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"


class TestSafeCampus(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_safecampus.db")
        self.storage_dir = os.path.join(self.tmp.name, "storage")
        self.ctx = AppContext(db_path=self.db_path, storage_dir=self.storage_dir, secret_key="sc-test-secret")
        self.ctx.load_available_modules()
        self.handler_cls = make_handler(self.ctx)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _client_as(self, email: str, password: str) -> InProcessClient:
        c = InProcessClient(self.handler_cls)
        st, _ = c.login(email, password)
        self.assertEqual(st, 200)
        return c

    def test_anonymous_submission_tracking_and_internal_note_isolation(self) -> None:
        anon = InProcessClient(self.handler_cls)
        chair = self._client_as("committee.chair@college.edu", "Committee123!")
        officer = self._client_as("officer.ananya@college.edu", "Officer123!")

        secret_desc = "UNIQUE_CONFIDENTIAL_DETAIL_HOSTEL_302_MIDNIGHT"
        st, _, raw = anon.post_multipart(
            "/api/safecampus/reports",
            fields={
                "category": "Ragging",
                "reporter_type": "Witness",
                "incident_date": "2026-12-14",
                "location_description": "Hostel Wing C",
                "incident_description": secret_desc,
                "identity_mode": "anonymous",
                "safe_contact_method": "Portal only",
                "involves_staff": "false",
            },
            files={"evidence": ("statement.pdf", "application/pdf", VALID_PDF)},
        )
        self.assertEqual(st, 201)
        receipt = json.loads(raw.decode("utf-8"))["receipt"]
        ref_code = receipt["reference_code"]
        pin = receipt["access_pin"]
        report_id = receipt["id"]

        # Wrong PIN fails
        st_bad, _, _ = anon.request("POST", "/api/safecampus/track", json_body={"reference_code": ref_code, "access_pin": "WRONG1"})
        self.assertEqual(st_bad, 400)

        # Officer cannot view unassigned report yet
        st_off, _, off_raw = officer.request("GET", "/api/safecampus/staff/dashboard")
        self.assertEqual(st_off, 200)
        off_refs = [c["reference_code"] for c in json.loads(off_raw.decode("utf-8"))["cases"]]
        self.assertNotIn(ref_code, off_refs)

        # Committee admin assigns to officer
        st_chair, _, chair_raw = chair.request("GET", "/api/safecampus/staff/dashboard")
        self.assertEqual(st_chair, 200)
        chair_data = json.loads(chair_raw.decode("utf-8"))
        officer_id = chair_data["officers"][0]["id"]
        st_assign, _, _ = chair.request(
            "POST",
            f"/api/safecampus/staff/cases/{report_id}/assign",
            json_body={"officer_id": officer_id},
        )
        self.assertEqual(st_assign, 200)

        # Officer can now download private evidence & add internal + visible updates
        st_off2, _, off_raw2 = officer.request("GET", "/api/safecampus/staff/dashboard")
        self.assertEqual(st_off2, 200)
        assigned_case = [c for c in json.loads(off_raw2.decode("utf-8"))["cases"] if c["reference_code"] == ref_code][0]
        ev_id = assigned_case["evidence"][0]["id"]
        st_ev, _, ev_bytes = officer.request("GET", f"/api/safecampus/staff/cases/{report_id}/evidence/{ev_id}")
        self.assertEqual(st_ev, 200)
        self.assertEqual(ev_bytes, VALID_PDF)

        # Internal note (should NOT show up in reporter status tracker)
        officer.request(
            "POST",
            f"/api/safecampus/staff/cases/{report_id}/updates",
            json_body={"status": "Under Review", "update_note": "INTERNAL_WARDEN_NOTE", "is_visible_to_reporter": False},
        )
        # Reporter-visible note
        officer.request(
            "POST",
            f"/api/safecampus/staff/cases/{report_id}/updates",
            json_body={"status": "Under Review", "update_note": "Committee has initiated protective check-in.", "is_visible_to_reporter": True},
        )

        st_tr, _, tr_raw = anon.request("POST", "/api/safecampus/track", json_body={"reference_code": ref_code, "access_pin": pin})
        self.assertEqual(st_tr, 200)
        tr_text = tr_raw.decode("utf-8")
        self.assertIn("Committee has initiated protective check-in.", tr_text)
        self.assertNotIn("INTERNAL_WARDEN_NOTE", tr_text)

        # Verify audit log does NOT leak incident description text
        with db_session(self.db_path) as conn:
            logs = conn.execute("SELECT details FROM audit_logs WHERE module = 'safecampus'").fetchall()
            for row in logs:
                self.assertNotIn(secret_desc, row["details"])

    def test_system_admin_and_other_roles_blocked_from_cases(self) -> None:
        sysadmin = self._client_as("tech.sysadmin@college.edu", "SysAdmin123!")
        office_admin = self._client_as("office.admin@college.edu", "Admin123!")
        student = self._client_as("aarav.student@college.edu", "Student123!")
        security = self._client_as("gate.security@college.edu", "Security123!")

        for cl in (sysadmin, office_admin, student, security):
            st, _, _ = cl.request("GET", "/api/safecampus/staff/dashboard")
            self.assertEqual(st, 403)
            st2, _, _ = cl.request("POST", "/api/safecampus/staff/cases/1/updates", json_body={"status": "Closed", "update_note": "x"})
            self.assertEqual(st2, 403)


if __name__ == "__main__":
    unittest.main()
