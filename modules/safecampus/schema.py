"""Database schema and fictional demo seed data for Project 2: SafeCampus."""

from __future__ import annotations

import sqlite3
from shared.db_core import utc_now, write_audit_log
from shared.security import hash_password


def init_safecampus_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sc_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reference_code TEXT NOT NULL UNIQUE,
            access_pin_hash TEXT NOT NULL,
            reporter_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            category TEXT NOT NULL CHECK (
                category IN (
                    'Ragging', 'Bullying', 'Physical Intimidation', 'Verbal Abuse',
                    'Sexual Harassment', 'Discrimination', 'Threats', 'Other'
                )
            ),
            reporter_type TEXT NOT NULL CHECK (reporter_type IN ('Affected Person', 'Witness')),
            incident_date TEXT NOT NULL DEFAULT '',
            location_description TEXT NOT NULL,
            incident_description TEXT NOT NULL,
            identity_mode TEXT NOT NULL CHECK (identity_mode IN ('identified', 'confidential', 'anonymous')),
            safe_contact_method TEXT NOT NULL DEFAULT '',
            involves_staff INTEGER NOT NULL DEFAULT 0 CHECK (involves_staff IN (0, 1)),
            status TEXT NOT NULL CHECK (
                status IN ('New', 'Acknowledged', 'Under Review', 'Referred', 'Resolved', 'Closed')
            ),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sc_case_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL REFERENCES sc_reports(id) ON DELETE CASCADE,
            officer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            assigned_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            assigned_at TEXT NOT NULL,
            UNIQUE(report_id, officer_id)
        );

        CREATE TABLE IF NOT EXISTS sc_case_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL REFERENCES sc_reports(id) ON DELETE CASCADE,
            authorised_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            status TEXT NOT NULL,
            update_note TEXT NOT NULL,
            is_visible_to_reporter INTEGER NOT NULL DEFAULT 0 CHECK (is_visible_to_reporter IN (0, 1)),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sc_evidence_metadata (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL REFERENCES sc_reports(id) ON DELETE CASCADE,
            private_storage_key TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            file_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sc_emergency_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body_type TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            availability TEXT NOT NULL,
            is_external INTEGER NOT NULL DEFAULT 0 CHECK (is_external IN (0, 1)),
            verified_note TEXT NOT NULL DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_sc_reports_ref ON sc_reports(reference_code);
        CREATE INDEX IF NOT EXISTS idx_sc_reports_status ON sc_reports(status);
        CREATE INDEX IF NOT EXISTS idx_sc_assign_officer ON sc_case_assignments(officer_id);
        """
    )


def seed_safecampus_data(conn: sqlite3.Connection, user_map: dict[str, int]) -> None:
    if conn.execute("SELECT COUNT(*) AS cnt FROM sc_emergency_contacts").fetchone()["cnt"] == 0:
        contacts = [
            ("Anti-Ragging Committee Chair", "Anti-Ragging Committee", "+91-0000-110-101 (Demo)", "antiragging@college.edu", "24x7 Escalation Desk", 0, "College-verified demo contact"),
            ("Anti-Ragging Squad (Hostel & Campus)", "Anti-Ragging Squad", "+91-0000-110-102 (Demo)", "arsquad@college.edu", "24x7 Rapid Campus Support", 0, "College-verified demo contact"),
            ("Internal Complaints Committee (ICC) / Women's Cell", "ICC", "+91-0000-110-103 (Demo)", "icc@college.edu", "Mon-Sat 09:00-18:00", 0, "College-verified demo contact"),
            ("Campus Student Counsellor", "Counselling Cell", "+91-0000-110-104 (Demo)", "counsellor@college.edu", "Mon-Fri 09:30-17:30", 0, "Confidential support"),
            ("Campus Security Emergency Desk", "Emergency", "+91-0000-110-999 (Demo)", "security@college.edu", "24x7 Gate & Patrol", 0, "Immediate physical danger"),
            ("National Emergency Services", "External Emergency", "112", "N/A", "24x7 National Emergency", 1, "Verify local number before deployment"),
            ("UGC National Anti-Ragging Helpline", "External Helpline", "1800-180-5522", "helpline@antiragging.in", "24x7 Toll-Free", 1, "Official national helpline"),
            ("Women's Helpline / Tele-MANAS Mental Health", "External Support", "181 / 14416", "N/A", "24x7 Toll-Free", 1, "External statutory support"),
        ]
        conn.executemany(
            """
            INSERT INTO sc_emergency_contacts (title, body_type, phone, email, availability, is_external, verified_note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            contacts,
        )

    if conn.execute("SELECT COUNT(*) AS cnt FROM sc_reports").fetchone()["cnt"] == 0:
        now = utc_now()
        aarav_id = user_map["aarav.student@college.edu"]
        officer_id = user_map["officer.ananya@college.edu"]
        chair_id = user_map["committee.chair@college.edu"]

        # Seed two fictional demo cases (tracking PIN for demo: DEMO26)
        r1 = conn.execute(
            """
            INSERT INTO sc_reports
              (reference_code, access_pin_hash, reporter_id, category, reporter_type, incident_date,
               location_description, incident_description, identity_mode, safe_contact_method, involves_staff, status, created_at, updated_at)
            VALUES
              ('SC-DEMO1001', ?, ?, 'Bullying', 'Witness', '2026-12-12',
               'Hostel Corridor Block B',
               'Fictional demo case: Senior students repeatedly blocking doorway and demanding personal errands from first-year residents.',
               'confidential', 'In-app safe updates only', 0, 'Under Review', ?, ?)
            """,
            (hash_password("DEMO26"), aarav_id, now, now),
        ).lastrowid

        conn.execute(
            "INSERT INTO sc_case_assignments (report_id, officer_id, assigned_by_id, assigned_at) VALUES (?, ?, ?, ?)",
            (r1, officer_id, chair_id, now),
        )
        conn.execute(
            """
            INSERT INTO sc_case_updates (report_id, authorised_user_id, status, update_note, is_visible_to_reporter, created_at)
            VALUES
              (?, ?, 'Acknowledged', 'Report acknowledged by Anti-Ragging Committee and assigned to a Support Officer.', 1, ?),
              (?, ?, 'Under Review', 'Support Officer reviewing witness statement and coordinating hostel warden check-in.', 1, ?)
            """,
            (r1, chair_id, now, r1, officer_id, now),
        )

        # Unassigned anonymous demo case
        conn.execute(
            """
            INSERT INTO sc_reports
              (reference_code, access_pin_hash, reporter_id, category, reporter_type, incident_date,
               location_description, incident_description, identity_mode, safe_contact_method, involves_staff, status, created_at, updated_at)
            VALUES
              ('SC-DEMO1002', ?, NULL, 'Verbal Abuse', 'Affected Person', '2026-12-14',
               'Main Canteen Seating Area',
               'Fictional demo case: Repeated verbal intimidation and mockery in group setting during lunch break.',
               'anonymous', 'Check portal via reference code', 0, 'New', ?, ?)
            """,
            (hash_password("DEMO26"), now, now),
        )
        write_audit_log(conn, "safecampus", chair_id, "SC_SEED_INITIALIZED", "Report", None, "Initialized 2 fictional demo cases")
