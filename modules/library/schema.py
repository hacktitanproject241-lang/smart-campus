"""Database schema and fictional seed data for Project 3: Smart Library Seat Management (100% software-based)."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from shared.db_core import utc_now, write_audit_log


def init_library_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS lib_floors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            floor_name TEXT NOT NULL UNIQUE,
            display_order INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS lib_sections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            floor_id INTEGER NOT NULL REFERENCES lib_floors(id) ON DELETE CASCADE,
            section_name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            UNIQUE(floor_id, section_name)
        );

        CREATE TABLE IF NOT EXISTS lib_seats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            section_id INTEGER NOT NULL REFERENCES lib_sections(id) ON DELETE CASCADE,
            seat_label TEXT NOT NULL UNIQUE,
            seat_type TEXT NOT NULL DEFAULT 'Standard',
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'out_of_service'))
        );

        CREATE TABLE IF NOT EXISTS lib_time_slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_name TEXT NOT NULL UNIQUE,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
        );

        CREATE TABLE IF NOT EXISTS lib_policy (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            opening_hours TEXT NOT NULL DEFAULT '08:00 - 20:00',
            grace_period_minutes INTEGER NOT NULL DEFAULT 15,
            cancel_deadline_minutes INTEGER NOT NULL DEFAULT 30,
            max_active_bookings INTEGER NOT NULL DEFAULT 2
        );

        CREATE TABLE IF NOT EXISTS lib_bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            seat_id INTEGER NOT NULL REFERENCES lib_seats(id) ON DELETE CASCADE,
            booking_date TEXT NOT NULL,
            time_slot_id INTEGER NOT NULL REFERENCES lib_time_slots(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('reserved', 'checked_in', 'cancelled', 'expired')),
            booking_reference TEXT NOT NULL UNIQUE,
            checkin_code TEXT NOT NULL,
            created_at TEXT NOT NULL,
            checked_in_at TEXT
        );

        CREATE TABLE IF NOT EXISTS lib_occupancy_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seat_id INTEGER NOT NULL REFERENCES lib_seats(id) ON DELETE CASCADE,
            occupancy_state TEXT NOT NULL CHECK (occupancy_state IN ('occupied', 'vacant')),
            recorded_at TEXT NOT NULL,
            source TEXT NOT NULL CHECK (source IN ('staff', 'desk_checkin'))
        );

        CREATE INDEX IF NOT EXISTS idx_lib_bookings_lookup ON lib_bookings(seat_id, booking_date, status);
        CREATE INDEX IF NOT EXISTS idx_lib_bookings_user ON lib_bookings(user_id, booking_date, status);
        """
    )


def seed_library_data(conn: sqlite3.Connection, user_map: dict[str, int]) -> None:
    if conn.execute("SELECT COUNT(*) AS cnt FROM lib_policy").fetchone()["cnt"] == 0:
        conn.execute(
            """
            INSERT INTO lib_policy (id, opening_hours, grace_period_minutes, cancel_deadline_minutes, max_active_bookings)
            VALUES (1, '08:00 - 20:00 (Mon-Sat)', 15, 30, 2)
            """
        )

    if conn.execute("SELECT COUNT(*) AS cnt FROM lib_floors").fetchone()["cnt"] > 0:
        return

    f_ground = conn.execute("INSERT INTO lib_floors (floor_name, display_order) VALUES ('Ground Floor', 1)").lastrowid
    f_first = conn.execute("INSERT INTO lib_floors (floor_name, display_order) VALUES ('First Floor', 2)").lastrowid

    s_ga = conn.execute(
        "INSERT INTO lib_sections (floor_id, section_name, description) VALUES (?, 'Section A (General Reading)', 'Open reading tables near entrance')",
        (f_ground,),
    ).lastrowid
    s_gb = conn.execute(
        "INSERT INTO lib_sections (floor_id, section_name, description) VALUES (?, 'Section B (Power & Laptop Zone)', 'Desks equipped with power outlets')",
        (f_ground,),
    ).lastrowid
    s_1q = conn.execute(
        "INSERT INTO lib_sections (floor_id, section_name, description) VALUES (?, 'Quiet Study Zone', 'Silent individual study carrels')",
        (f_first,),
    ).lastrowid

    seats = [
        (s_ga, "G-A-01", "Standard", "active"),
        (s_ga, "G-A-02", "Standard", "active"),
        (s_ga, "G-A-03", "Standard", "active"),
        (s_ga, "G-A-04", "Accessible", "active"),
        (s_ga, "G-A-05", "Standard", "active"),
        (s_ga, "G-A-06", "Standard", "out_of_service"),
        (s_gb, "G-B-01", "Power Outlet", "active"),
        (s_gb, "G-B-02", "Power Outlet", "active"),
        (s_gb, "G-B-03", "Power Outlet", "active"),
        (s_gb, "G-B-04", "Power Outlet", "active"),
        (s_1q, "1F-Q-01", "Quiet Desk", "active"),
        (s_1q, "1F-Q-02", "Quiet Desk", "active"),
        (s_1q, "1F-Q-03", "Quiet Desk", "active"),
        (s_1q, "1F-Q-04", "Quiet Desk", "active"),
    ]
    conn.executemany(
        "INSERT INTO lib_seats (section_id, seat_label, seat_type, status) VALUES (?, ?, ?, ?)",
        seats,
    )

    slots = [
        ("Morning (08:00 - 11:00)", "08:00", "11:00", 1),
        ("Midday (11:00 - 14:00)", "11:00", "14:00", 1),
        ("Afternoon (14:00 - 17:00)", "14:00", "17:00", 1),
        ("Evening (17:00 - 20:00)", "17:00", "20:00", 1),
    ]
    conn.executemany(
        "INSERT INTO lib_time_slots (slot_name, start_time, end_time, active) VALUES (?, ?, ?, ?)",
        slots,
    )

    # Seed one fictional future booking for tomorrow so demo users see existing occupancy right away
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    meera_id = user_map["meera.student@college.edu"]
    seat_ga02 = conn.execute("SELECT id FROM lib_seats WHERE seat_label = 'G-A-02'").fetchone()["id"]
    slot_2 = conn.execute("SELECT id FROM lib_time_slots WHERE start_time = '11:00'").fetchone()["id"]
    conn.execute(
        """
        INSERT INTO lib_bookings (user_id, seat_id, booking_date, time_slot_id, status, booking_reference, checkin_code, created_at)
        VALUES (?, ?, ?, ?, 'reserved', 'LIB-DEMO0001', '482910', ?)
        """,
        (meera_id, seat_ga02, tomorrow, slot_2, utc_now()),
    )
    librarian_id = user_map["librarian.vikram@college.edu"]
    write_audit_log(conn, "library", librarian_id, "LIB_SEED_INITIALIZED", "Library", None, "Seeded floors, sections, seats, and time slots")
