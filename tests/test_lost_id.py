"""Comprehensive tests for Project 1: Lost ID Card & Belongings Management."""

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

VALID_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"


class TestLostIdSystem(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_lost_id.db")
        self.storage_dir = os.path.join(self.tmp.name, "storage")
        self.ctx = AppContext(db_path=self.db_path, storage_dir=self.storage_dir, secret_key="lost-id-secret")
        self.ctx.load_available_modules()
        self.handler_cls = make_handler(self.ctx)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _client_as(self, email: str, password: str) -> InProcessClient:
        c = InProcessClient(self.handler_cls)
        st, _ = c.login(email, password)
        self.assertEqual(st, 200)
        return c

    def test_lost_found_match_photo_privacy_and_handover_unblock(self) -> None:
        aarav = self._client_as("aarav.student@college.edu", "Student123!")
        meera = self._client_as("meera.student@college.edu", "Student123!")
        security = self._client_as("gate.security@college.edu", "Security123!")
        admin = self._client_as("office.admin@college.edu", "Admin123!")

        # 1. Security verifies Aarav's card is initially Valid (no PII exposed)
        st, _, raw = security.request("GET", "/api/lost-id/security/verify?cardNumber=STU-2026-101")
        self.assertEqual(st, 200)
        sec_data = json.loads(raw.decode("utf-8"))
        self.assertEqual(sec_data["status"], "Valid")
        self.assertNotIn("Aarav", raw.decode("utf-8"))
        self.assertNotIn("email", sec_data)

        # 2. Aarav reports card lost -> card becomes Blocked
        st, _, raw = aarav.request(
            "POST",
            "/api/lost-id/lost",
            json_body={"lost_at": "2026-12-15", "location": "Auditorium", "notes": "Dropped after seminar"},
        )
        self.assertEqual(st, 201)
        lost_id = json.loads(raw.decode("utf-8"))["report"]["id"]

        st, _, raw = security.request("GET", "/api/lost-id/security/verify?cardNumber=STU-2026-101")
        self.assertEqual(json.loads(raw.decode("utf-8"))["status"], "Blocked")

        # 3. Invalid photo upload rejected
        st, _, _ = meera.post_multipart(
            "/api/lost-id/found",
            fields={"card_number": "STU-2026-101", "location": "Auditorium", "hand_in_point": "Gate 1"},
            files={"photo": ("evil.png", "image/png", b"NOT_A_REAL_PNG_FILE_SCRIPT")},
        )
        self.assertEqual(st, 400)

        # 4. Meera reports found card with valid PNG -> auto-matches, zero owner PII returned to finder
        st, _, raw = meera.post_multipart(
            "/api/lost-id/found",
            fields={"card_number": "stu-2026-101", "location": "Auditorium Row C", "hand_in_point": "Gate 1"},
            files={"photo": ("card.png", "image/png", VALID_PNG)},
        )
        self.assertEqual(st, 201)
        found_resp = json.loads(raw.decode("utf-8"))["report"]
        self.assertEqual(found_resp["status"], "Matched")
        self.assertNotIn("Aarav", raw.decode("utf-8"))
        self.assertNotIn("aarav", raw.decode("utf-8"))
        found_id = found_resp["id"]

        # 5. Photo is admin-only
        st_meera_photo, _, _ = meera.request("GET", f"/api/lost-id/found/{found_id}/photo")
        self.assertEqual(st_meera_photo, 403)
        st_sec_photo, _, _ = security.request("GET", f"/api/lost-id/found/{found_id}/photo")
        self.assertEqual(st_sec_photo, 403)
        st_adm_photo, _, img_bytes = admin.request("GET", f"/api/lost-id/found/{found_id}/photo")
        self.assertEqual(st_adm_photo, 200)
        self.assertEqual(img_bytes, VALID_PNG)

        # 6. Aarav sees notification & claims card
        st, _, notif_raw = aarav.request("GET", "/api/notifications")
        self.assertEqual(st, 200)
        self.assertTrue(any("matched a found report" in n["message"] for n in json.loads(notif_raw.decode("utf-8"))["notifications"]))

        st, _, _ = aarav.request("POST", f"/api/lost-id/lost/{lost_id}/claim")
        self.assertEqual(st, 200)

        # 7. Admin verifies handover -> closes & unblocks card
        st, _, hv_raw = admin.request("POST", f"/api/lost-id/admin/lost/{lost_id}/verify-handover")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(hv_raw.decode("utf-8"))["card_unblocked"])

        st, _, raw = security.request("GET", "/api/lost-id/security/verify?cardNumber=STU-2026-101")
        self.assertEqual(json.loads(raw.decode("utf-8"))["status"], "Valid")

    def test_replacement_prevents_unblock_and_role_enforcement(self) -> None:
        rohan = self._client_as("rohan.student@college.edu", "Student123!")
        meera = self._client_as("meera.student@college.edu", "Student123!")
        admin = self._client_as("office.admin@college.edu", "Admin123!")
        security = self._client_as("gate.security@college.edu", "Security123!")

        # Student cannot access admin dashboard or security verification
        st, _, _ = rohan.request("GET", "/api/lost-id/admin/dashboard")
        self.assertEqual(st, 403)
        st, _, _ = rohan.request("GET", "/api/lost-id/security/verify?cardNumber=STU-2026-103")
        self.assertEqual(st, 403)

        # Rohan requests replacement -> Admin marks fee paid and advances to Printed
        st, _, raw = rohan.request("POST", "/api/lost-id/replacements", json_body={"reason": "Urgent exam entry"})
        self.assertEqual(st, 201)
        rep_id = json.loads(raw.decode("utf-8"))["replacement"]["id"]

        for stage, paid in [("Approved", True), ("Printed", True)]:
            st, _, _ = admin.request("PATCH", f"/api/lost-id/admin/replacements/{rep_id}", json_body={"stage": stage, "fee_paid": paid})
            self.assertEqual(st, 200)

        # Now Meera finds Rohan's old card -> matches seeded LostReport#1 -> Admin verifies handover
        st, _, _ = meera.request(
            "POST",
            "/api/lost-id/found",
            json_body={"card_number": "STU-2026-103", "location": "Library", "hand_in_point": "Desk"},
        )
        self.assertEqual(st, 201)

        st, _, hv_raw = admin.request("POST", "/api/lost-id/admin/lost/1/verify-handover")
        self.assertEqual(st, 200)
        # Old card MUST NOT be unblocked because replacement was already Printed!
        self.assertFalse(json.loads(hv_raw.decode("utf-8"))["card_unblocked"])

        st, _, sec_raw = security.request("GET", "/api/lost-id/security/verify?cardNumber=STU-2026-103")
        self.assertEqual(json.loads(sec_raw.decode("utf-8"))["status"], "Blocked")

    def test_belongings_and_admin_dashboard(self) -> None:
        aarav = self._client_as("aarav.student@college.edu", "Student123!")
        meera = self._client_as("meera.student@college.edu", "Student123!")
        admin = self._client_as("office.admin@college.edu", "Admin123!")

        st, _, raw = meera.request(
            "POST",
            "/api/lost-id/belongings",
            json_body={
                "report_type": "found",
                "item_title": "SanDisk 64GB USB Drive",
                "category": "Electronics",
                "event_date": "2026-12-15",
                "location": "Lab 1",
                "hand_in_point": "CS Department Office",
                "description": "Red slider cap",
            },
        )
        self.assertEqual(st, 201)
        bel_id = json.loads(raw.decode("utf-8"))["item"]["id"]

        st, _, raw = aarav.request(
            "POST",
            f"/api/lost-id/belongings/{bel_id}/claim",
            json_body={"proof_notes": "Has folder CS204_Project on it"},
        )
        self.assertEqual(st, 201)
        claim_id = json.loads(raw.decode("utf-8"))["claim"]["id"]

        st, _, raw = admin.request(
            "POST",
            f"/api/lost-id/admin/claims/{claim_id}/resolve",
            json_body={"decision": "Approved", "admin_notes": "Verified contents"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw.decode("utf-8"))["claim"]["status"], "Approved")

        st, _, dash_raw = admin.request("GET", "/api/lost-id/admin/dashboard")
        self.assertEqual(st, 200)
        dash = json.loads(dash_raw.decode("utf-8"))
        self.assertIn("recovery_rate", dash["metrics"])
        self.assertTrue(len(dash["audit_logs"]) > 0)

    def test_student_and_admin_remove_and_mark_found_flows(self) -> None:
        aarav = self._client_as("aarav.student@college.edu", "Student123!")
        meera = self._client_as("meera.student@college.edu", "Student123!")
        admin = self._client_as("office.admin@college.edu", "Admin123!")
        security = self._client_as("gate.security@college.edu", "Security123!")

        # 1. Student reports lost ID -> then removes Open lost ID request -> card becomes Valid again
        st, _, raw = aarav.request(
            "POST",
            "/api/lost-id/lost",
            json_body={"lost_at": "2026-12-15", "location": "Sports Ground", "notes": "Thought I lost it"},
        )
        self.assertEqual(st, 201)
        lr_id = json.loads(raw.decode("utf-8"))["report"]["id"]

        # Another student cannot remove Aarav's lost report
        st_forbidden, _, _ = meera.request("DELETE", f"/api/lost-id/lost/{lr_id}")
        self.assertEqual(st_forbidden, 403)

        st_del, _, raw_del = aarav.request("DELETE", f"/api/lost-id/lost/{lr_id}")
        self.assertEqual(st_del, 200)
        self.assertTrue(json.loads(raw_del.decode("utf-8"))["card_restored"])

        st, _, sec_raw = security.request("GET", "/api/lost-id/security/verify?cardNumber=STU-2026-101")
        self.assertEqual(json.loads(sec_raw.decode("utf-8"))["status"], "Valid")

        # 2. Student marks own lost ID as found -> closes report & restores card
        st, _, raw2 = aarav.request(
            "POST",
            "/api/lost-id/lost",
            json_body={"lost_at": "2026-12-15", "location": "Hostel Lobby", "notes": "Lost again"},
        )
        self.assertEqual(st, 201)
        lr2_id = json.loads(raw2.decode("utf-8"))["report"]["id"]
        st_mf, _, raw_mf = aarav.request("POST", f"/api/lost-id/lost/{lr2_id}/mark-found")
        self.assertEqual(st_mf, 200)
        self.assertTrue(json.loads(raw_mf.decode("utf-8"))["card_unblocked"])

        # 3. Student cancels pending replacement request; admin can remove belonging & mark lost belonging found
        st, _, rep_raw = meera.request("POST", "/api/lost-id/replacements", json_body={"reason": "Cracked card"})
        self.assertEqual(st, 201)
        rep_id = json.loads(rep_raw.decode("utf-8"))["replacement"]["id"]
        st_rep_del, _, _ = meera.request("DELETE", f"/api/lost-id/replacements/{rep_id}")
        self.assertEqual(st_rep_del, 200)

        st, _, bel_raw = meera.request(
            "POST",
            "/api/lost-id/belongings",
            json_body={
                "report_type": "lost",
                "item_title": "Black Umbrella",
                "category": "Accessories",
                "event_date": "2026-12-15",
                "location": "Bus Stop",
                "description": "Wooden handle",
            },
        )
        self.assertEqual(st, 201)
        bel_id = json.loads(bel_raw.decode("utf-8"))["item"]["id"]

        # Student marks own lost belonging as found
        st_bmf, _, bmf_raw = meera.request("POST", f"/api/lost-id/belongings/{bel_id}/mark-found")
        self.assertEqual(st_bmf, 200)
        self.assertEqual(json.loads(bmf_raw.decode("utf-8"))["item"]["status"], "Closed")

        # Admin removes belonging report
        st_bdel, _, _ = admin.request("DELETE", f"/api/lost-id/belongings/{bel_id}")
        self.assertEqual(st_bdel, 200)


if __name__ == "__main__":
    unittest.main()
