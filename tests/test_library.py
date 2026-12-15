"""Comprehensive tests for Project 3: Smart Library Seat Management (100% software-based)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ["SMART_CAMPUS_QUIET"] = "1"

from modules.library.service import expire_overdue_bookings
from server import AppContext, make_handler
from shared.db_core import db_session
from shared.test_client import InProcessClient


class TestSmartLibrary(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_library.db")
        self.storage_dir = os.path.join(self.tmp.name, "storage")
        self.ctx = AppContext(db_path=self.db_path, storage_dir=self.storage_dir, secret_key="lib-test-secret")
        self.ctx.load_available_modules()
        self.handler_cls = make_handler(self.ctx)
        self.tomorrow = (date.today() + timedelta(days=1)).isoformat()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _client_as(self, email: str, password: str) -> InProcessClient:
        c = InProcessClient(self.handler_cls)
        st, _ = c.login(email, password)
        self.assertEqual(st, 200)
        return c

    def test_booking_cancellation_checkin_privacy_and_maintenance(self) -> None:
        aarav = self._client_as("aarav.student@college.edu", "Student123!")
        meera = self._client_as("meera.student@college.edu", "Student123!")
        librarian = self._client_as("librarian.vikram@college.edu", "Library123!")

        # 1. Seat map privacy: Meera's seeded booking on G-A-02 must NOT expose her name/email
        st, _, raw = aarav.request("GET", f"/api/library/seats?date={self.tomorrow}&slotId=2")
        self.assertEqual(st, 200)
        raw_txt = raw.decode("utf-8")
        self.assertNotIn("Meera", raw_txt)
        self.assertNotIn("meera.student", raw_txt)
        seats = json.loads(raw_txt)["seats"]
        ga01 = [s for s in seats if s["seat_label"] == "G-A-01"][0]
        ga06 = [s for s in seats if s["seat_label"] == "G-A-06"][0]
        self.assertEqual(ga01["state"], "available")
        self.assertEqual(ga06["state"], "out_of_service")

        # 2. Out-of-service seat cannot be booked
        st_oos, _, _ = aarav.request(
            "POST",
            "/api/library/bookings",
            json_body={"seat_id": ga06["id"], "booking_date": self.tomorrow, "time_slot_id": 1},
        )
        self.assertEqual(st_oos, 400)

        # 3. Aarav books G-A-01 -> Meera cannot book same seat/slot -> Aarav cancels -> Meera books it!
        st_bk, _, bk_raw = aarav.request(
            "POST",
            "/api/library/bookings",
            json_body={"seat_id": ga01["id"], "booking_date": self.tomorrow, "time_slot_id": 1},
        )
        self.assertEqual(st_bk, 201)
        booking = json.loads(bk_raw.decode("utf-8"))["booking"]

        st_dup, _, _ = meera.request(
            "POST",
            "/api/library/bookings",
            json_body={"seat_id": ga01["id"], "booking_date": self.tomorrow, "time_slot_id": 1},
        )
        self.assertEqual(st_dup, 400)

        st_can, _, _ = aarav.request("POST", f"/api/library/bookings/{booking['id']}/cancel")
        self.assertEqual(st_can, 200)

        st_meera_bk, _, mb_raw = meera.request(
            "POST",
            "/api/library/bookings",
            json_body={"seat_id": ga01["id"], "booking_date": self.tomorrow, "time_slot_id": 1},
        )
        self.assertEqual(st_meera_bk, 201)
        mb = json.loads(mb_raw.decode("utf-8"))["booking"]

        # 4. Software check-in with booking_reference + checkin_code
        st_ci, _, ci_raw = meera.request(
            "POST",
            "/api/library/checkin",
            json_body={"booking_reference": mb["booking_reference"], "checkin_code": mb["checkin_code"]},
        )
        self.assertEqual(st_ci, 200)
        self.assertEqual(json.loads(ci_raw.decode("utf-8"))["status"], "checked_in")

        # 5. Student forbidden from librarian dashboard & CSV export; Librarian allowed
        st_forb, _, _ = aarav.request("GET", "/api/library/librarian/dashboard")
        self.assertEqual(st_forb, 403)
        st_csv_forb, _, _ = aarav.request("GET", "/api/library/librarian/report.csv")
        self.assertEqual(st_csv_forb, 403)

        st_lib, _, _ = librarian.request("GET", "/api/library/librarian/dashboard")
        self.assertEqual(st_lib, 200)
        st_csv, _, csv_raw = librarian.request("GET", "/api/library/librarian/report.csv")
        self.assertEqual(st_csv, 200)
        self.assertIn("booking_reference,booking_date", csv_raw.decode("utf-8"))

    def test_concurrent_booking_race_and_no_show_expiry(self) -> None:
        # Prepare 6 distinct student clients racing for the exact same seat & slot
        accounts = [
            ("aarav.student@college.edu", "Student123!"),
            ("meera.student@college.edu", "Student123!"),
            ("rohan.student@college.edu", "Student123!"),
            ("priya.staff@college.edu", "Staff123!"),
            ("office.admin@college.edu", "Admin123!"),
            ("gate.security@college.edu", "Security123!"),
        ]
        clients = [self._client_as(e, p) for e, p in accounts]
        _, _, raw = clients[0].request("GET", f"/api/library/seats?date={self.tomorrow}&slotId=3")
        ga03 = [s for s in json.loads(raw.decode("utf-8"))["seats"] if s["seat_label"] == "G-A-03"][0]

        results: list[int] = []
        lock = threading.Lock()
        barrier = threading.Barrier(len(clients))

        def try_book(cl: InProcessClient) -> None:
            barrier.wait()
            st, _, _ = cl.request(
                "POST",
                "/api/library/bookings",
                json_body={"seat_id": ga03["id"], "booking_date": self.tomorrow, "time_slot_id": 3},
            )
            with lock:
                results.append(st)

        threads = [threading.Thread(target=try_book, args=(c,)) for c in clients]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(results.count(201), 1, f"Expected exactly 1 winner, got {results}")
        self.assertEqual(results.count(400), len(clients) - 1)

        # Verify no-show expiry releases overdue reserved bookings
        with db_session(self.db_path) as conn:
            future_after_grace = datetime.strptime(f"{self.tomorrow} 14:30", "%Y-%m-%d %H:%M")
            expired = expire_overdue_bookings(conn, now_dt=future_after_grace)
            self.assertGreaterEqual(expired, 1)

    def test_librarian_floors_sections_slots_and_rates(self) -> None:
        librarian = self._client_as("librarian.vikram@college.edu", "Library123!")
        aarav = self._client_as("aarav.student@college.edu", "Student123!")

        # Student forbidden from creating floors/sections/slots
        st_forb, _, _ = aarav.request("POST", "/api/library/librarian/floors", json_body={"floor_name": "Hack Floor"})
        self.assertEqual(st_forb, 403)

        # Librarian adds floor, section, seat, and time slot
        st_f, _, raw_f = librarian.request("POST", "/api/library/librarian/floors", json_body={"floor_name": "Second Floor", "display_order": 3})
        self.assertEqual(st_f, 201)
        floor_id = json.loads(raw_f.decode("utf-8"))["floor"]["id"]

        st_s, _, raw_s = librarian.request("POST", "/api/library/librarian/sections", json_body={"floor_id": floor_id, "section_name": "Research Pods"})
        self.assertEqual(st_s, 201)
        sec_id = json.loads(raw_s.decode("utf-8"))["section"]["id"]

        st_seat, _, _ = librarian.request("POST", "/api/library/librarian/seats", json_body={"section_id": sec_id, "seat_label": "2F-R-01", "seat_type": "Quiet Desk"})
        self.assertEqual(st_seat, 201)

        st_sl, _, raw_sl = librarian.request("POST", "/api/library/librarian/slots", json_body={"slot_name": "Late Evening", "start_time": "20:00", "end_time": "22:00"})
        self.assertEqual(st_sl, 201)
        slot_id = json.loads(raw_sl.decode("utf-8"))["slot"]["id"]

        st_tog, _, raw_tog = librarian.request("PATCH", f"/api/library/librarian/slots/{slot_id}/toggle")
        self.assertEqual(st_tog, 200)
        self.assertEqual(json.loads(raw_tog.decode("utf-8"))["slot"]["active"], 0)

        st_dash, _, dash_raw = librarian.request("GET", "/api/library/librarian/dashboard")
        self.assertEqual(st_dash, 200)
        metrics = json.loads(dash_raw.decode("utf-8"))["metrics"]
        self.assertIn("checkin_rate_pct", metrics)
        self.assertIn("no_show_rate_pct", metrics)


if __name__ == "__main__":
    unittest.main()
