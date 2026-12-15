"""Database schema and seed data for Project 1: Lost ID Card & Belongings Management."""

from __future__ import annotations

import sqlite3
from shared.db_core import utc_now, write_audit_log


def init_lost_id_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS id_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_number TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('Active', 'Blocked', 'Replaced')),
            issued_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS lost_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_id INTEGER NOT NULL REFERENCES id_cards(id) ON DELETE CASCADE,
            reporter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lost_at TEXT NOT NULL,
            location TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK (status IN ('Open', 'Matched', 'Claimed', 'Closed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS found_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_number TEXT NOT NULL,
            finder_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            location TEXT NOT NULL,
            hand_in_point TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            photo_key TEXT,
            status TEXT NOT NULL CHECK (status IN ('Unmatched', 'Matched', 'HandedOver', 'Closed')),
            matched_lost_report_id INTEGER REFERENCES lost_reports(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS replacements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_id INTEGER NOT NULL REFERENCES id_cards(id) ON DELETE CASCADE,
            requester_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reason TEXT NOT NULL DEFAULT 'Lost ID card',
            stage TEXT NOT NULL CHECK (stage IN ('Requested', 'Approved', 'Printed', 'Collected')),
            fee_paid INTEGER NOT NULL DEFAULT 0 CHECK (fee_paid IN (0, 1)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS belongings_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_type TEXT NOT NULL CHECK (report_type IN ('lost', 'found')),
            reporter_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            item_title TEXT NOT NULL,
            category TEXT NOT NULL,
            event_date TEXT NOT NULL,
            location TEXT NOT NULL,
            hand_in_point TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            photo_key TEXT,
            status TEXT NOT NULL CHECK (status IN ('Open', 'Claimed', 'Verified', 'Closed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS belongings_claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            belonging_id INTEGER NOT NULL REFERENCES belongings_reports(id) ON DELETE CASCADE,
            claimant_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            proof_notes TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Rejected')),
            admin_notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_id_cards_number ON id_cards(card_number);
        CREATE INDEX IF NOT EXISTS idx_lost_reports_status ON lost_reports(status);
        CREATE INDEX IF NOT EXISTS idx_found_reports_card ON found_reports(card_number, status);
        CREATE INDEX IF NOT EXISTS idx_belongings_type_status ON belongings_reports(report_type, status);
        """
    )


def seed_lost_id_data(conn: sqlite3.Connection, user_map: dict[str, int]) -> None:
    existing_cards = conn.execute("SELECT COUNT(*) AS cnt FROM id_cards").fetchone()["cnt"]
    if existing_cards > 0:
        return

    now = utc_now()
    rows = conn.execute("SELECT id, college_user_id, email FROM users").fetchall()
    for row in rows:
        card_status = "Blocked" if row["email"] == "rohan.student@college.edu" else "Active"
        conn.execute(
            "INSERT INTO id_cards (card_number, user_id, status, issued_at) VALUES (?, ?, ?, ?)",
            (row["college_user_id"], row["id"], card_status, now),
        )

    rohan_id = user_map["rohan.student@college.edu"]
    rohan_card = conn.execute("SELECT id FROM id_cards WHERE user_id = ?", (rohan_id,)).fetchone()["id"]
    lr_cur = conn.execute(
        """
        INSERT INTO lost_reports (card_id, reporter_id, lost_at, location, notes, status, created_at, updated_at)
        VALUES (?, ?, '2026-12-14', 'Main Library 2nd Floor', 'Blue lanyard attached to card holder', 'Open', ?, ?)
        """,
        (rohan_card, rohan_id, now, now),
    )
    write_audit_log(conn, "lost_id", rohan_id, "LOST_REPORT_CREATED", "LostReport", lr_cur.lastrowid, "Seeded blocked card STU-2026-103")
    conn.execute(
        "INSERT INTO notifications (user_id, module, message, read, created_at) VALUES (?, 'lost_id', ?, 0, ?)",
        (rohan_id, "Lost report filed for ID card STU-2026-103. Card status is now Blocked.", now),
    )

    # Seed realistic fictional belongings (lost & found)
    aarav_id = user_map["aarav.student@college.edu"]
    meera_id = user_map["meera.student@college.edu"]
    conn.execute(
        """
        INSERT INTO belongings_reports (report_type, reporter_id, item_title, category, event_date, location, hand_in_point, description, status, created_at, updated_at)
        VALUES
        ('found', ?, 'Casio fx-991EX Scientific Calculator', 'Electronics', '2026-12-14', 'Lecture Hall Complex B-204', 'Academic Block Reception Desk', 'Black cover with faint sticker mark on back', 'Open', ?, ?),
        ('found', ?, 'Silver Insulated Water Bottle', 'Accessories', '2026-12-14', 'Central Canteen', 'Security Gate 1 Desk', '750ml stainless steel bottle', 'Open', ?, ?),
        ('lost', ?, 'Data Structures Lab Notebook', 'Books & Notes', '2026-12-13', 'CS Lab 3', '', 'Spiral bound blue notebook with name inside cover', 'Open', ?, ?)
        """,
        (meera_id, now, now, aarav_id, now, now, aarav_id, now, now),
    )
