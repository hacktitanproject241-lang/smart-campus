"""Core SQLite database connection, shared tables (users, notifications, audit_logs), and unified seeding."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from shared.security import hash_password

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
IS_VERCEL = os.environ.get("VERCEL") == "1"
DEFAULT_DB_PATH = os.path.join(tempfile.gettempdir(), "campus.db") if IS_VERCEL else os.path.join(ROOT_DIR, "campus.db")
PRIVATE_STORAGE_DIR = os.path.join(tempfile.gettempdir(), "smart_campus_private") if IS_VERCEL else os.path.join(ROOT_DIR, "storage", "private")

VALID_ROLES = (
    "student",
    "staff",
    "admin",
    "security",
    "librarian",
    "support_officer",
    "committee_admin",
    "system_admin",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def db_session(db_path: str = DEFAULT_DB_PATH, immediate: bool = False) -> Iterator[sqlite3.Connection]:
    """Context manager that opens, optionally BEGIN IMMEDIATE locks, commits/rolls back, and closes SQLite conn."""
    conn = get_connection(db_path)
    try:
        if immediate:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_core_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_user_id TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (
                role IN (
                    'student', 'staff', 'admin', 'security',
                    'librarian', 'support_officer', 'committee_admin', 'system_admin'
                )
            ),
            department TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            module TEXT NOT NULL DEFAULT 'system',
            message TEXT NOT NULL,
            read INTEGER NOT NULL DEFAULT 0 CHECK (read IN (0, 1)),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module TEXT NOT NULL,
            actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL DEFAULT '',
            entity_id INTEGER,
            details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
        CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, read);
        CREATE INDEX IF NOT EXISTS idx_audit_module ON audit_logs(module, created_at);
        """
    )


def seed_core_users(conn: sqlite3.Connection) -> dict[str, int]:
    now = utc_now()
    existing = conn.execute("SELECT id, email FROM users").fetchall()
    if existing:
        return {row["email"]: row["id"] for row in existing}

    demo_accounts = [
        ("STU-2026-101", "Aarav Nair", "aarav.student@college.edu", "Student123!", "student", "Computer Science"),
        ("STU-2026-102", "Meera Menon", "meera.student@college.edu", "Student123!", "student", "Electronics & Comm"),
        ("STU-2026-103", "Rohan Das", "rohan.student@college.edu", "Student123!", "student", "Mechanical Engg"),
        ("STF-2026-201", "Dr. Priya Iyer", "priya.staff@college.edu", "Staff123!", "staff", "Mathematics"),
        ("ADM-2026-001", "Campus Office Admin", "office.admin@college.edu", "Admin123!", "admin", "Student Affairs Office"),
        ("SEC-2026-001", "Gate Security Officer", "gate.security@college.edu", "Security123!", "security", "Campus Security"),
        ("SUP-2026-301", "Ananya Rao (Support Officer)", "officer.ananya@college.edu", "Officer123!", "support_officer", "Student Support & Counselling"),
        ("COM-2026-302", "Dr. Kavita Nair (Committee Chair)", "committee.chair@college.edu", "Committee123!", "committee_admin", "Anti-Ragging & ICC Committee"),
        ("LIB-2026-401", "Vikram Shenoy (Librarian)", "librarian.vikram@college.edu", "Library123!", "librarian", "Central Library"),
        ("SYS-2026-901", "IT System Administrator", "tech.sysadmin@college.edu", "SysAdmin123!", "system_admin", "Campus IT Systems"),
    ]
    user_map: dict[str, int] = {}
    for cid, name, email, pw, role, dept in demo_accounts:
        cur = conn.execute(
            """
            INSERT INTO users (college_user_id, name, email, password_hash, role, department, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (cid, name, email, hash_password(pw), role, dept, now),
        )
        user_map[email] = cur.lastrowid
    return user_map


def write_audit_log(
    conn: sqlite3.Connection,
    module: str,
    actor_id: int | None,
    action: str,
    entity_type: str = "",
    entity_id: int | None = None,
    details: str = "",
) -> None:
    """Insert an audit log record. SafeCampus callers MUST pass sanitized metadata only."""
    conn.execute(
        """
        INSERT INTO audit_logs (module, actor_id, action, entity_type, entity_id, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (module, actor_id, action, entity_type, entity_id, details, utc_now()),
    )


def create_notification(
    conn: sqlite3.Connection,
    user_id: int,
    module: str,
    message: str,
    email_to: str | None = None,
    email_subject: str | None = None,
) -> None:
    """Create an in-app notification and log simulated email in development console."""
    conn.execute(
        """
        INSERT INTO notifications (user_id, module, message, read, created_at)
        VALUES (?, ?, ?, 0, ?)
        """,
        (user_id, module, message, utc_now()),
    )
    if email_to:
        subj = email_subject or f"[Smart Campus - {module}] Notification"
        print(f"[EMAIL DEV LOG] To: {email_to} | Subject: {subj} | Body: {message}")
