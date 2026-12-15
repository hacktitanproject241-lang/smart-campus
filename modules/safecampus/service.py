"""Business logic and strict least-privilege safeguarding rules for Project 2: SafeCampus."""

from __future__ import annotations

import os
import secrets
import sqlite3
import uuid
from typing import Any

from shared.db_core import utc_now, write_audit_log
from shared.security import (
    generate_reference_code,
    hash_password,
    validate_evidence_magic_bytes,
    verify_password,
)

SC_CATEGORIES = (
    "Ragging",
    "Bullying",
    "Physical Intimidation",
    "Verbal Abuse",
    "Sexual Harassment",
    "Discrimination",
    "Threats",
    "Other",
)
SC_REPORTER_TYPES = ("Affected Person", "Witness")
SC_IDENTITY_MODES = ("identified", "confidential", "anonymous")
SC_STATUSES = ("New", "Acknowledged", "Under Review", "Referred", "Resolved", "Closed")
MAX_EVIDENCE_BYTES = 10 * 1024 * 1024  # 10 MB


def _require_case_staff(user: dict[str, Any] | None) -> dict[str, Any]:
    """Strictly restrict SafeCampus case access to Support Officers & Committee Admins.
    Explicitly denies System Administrators, Office Admins, Security, Librarians, etc.
    """
    if not user:
        raise PermissionError("Authentication required")
    if user["role"] not in ("support_officer", "committee_admin"):
        raise PermissionError(
            "Access denied: SafeCampus case contents are restricted to authorised Support Officers and Committee Administrators only."
        )
    return user


def save_private_evidence(storage_dir: str, file_info: dict[str, Any] | None) -> tuple[str, str, str, int] | None:
    if not file_info:
        return None
    data = file_info.get("data", b"")
    if len(data) == 0:
        return None
    if len(data) > MAX_EVIDENCE_BYTES:
        raise ValueError("Evidence file exceeds 10 MB limit")
    orig = os.path.basename(file_info.get("filename", "evidence"))
    _, declared_ext = os.path.splitext(orig)
    validated = validate_evidence_magic_bytes(data, declared_ext)
    if not validated:
        raise ValueError("Unsupported or unsafe evidence file type. Allowed: PNG, JPEG, WEBP, PDF, MP4, MP3, TXT")
    ext, mime = validated
    folder = os.path.join(storage_dir, "safecampus")
    os.makedirs(folder, exist_ok=True)
    key = f"{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(folder, key), "wb") as f:
        f.write(data)
    return key, orig, mime, len(data)


def submit_report(
    conn: sqlite3.Connection,
    user: dict[str, Any] | None,
    category: str,
    reporter_type: str,
    incident_date: str,
    location_description: str,
    incident_description: str,
    identity_mode: str,
    safe_contact_method: str,
    involves_staff: bool,
    evidence: tuple[str, str, str, int] | None = None,
) -> dict[str, Any]:
    if category not in SC_CATEGORIES:
        raise ValueError("Invalid incident category")
    if reporter_type not in SC_REPORTER_TYPES:
        raise ValueError("Invalid reporter type")
    if identity_mode not in SC_IDENTITY_MODES:
        raise ValueError("Invalid identity mode")

    location_description = location_description.strip()
    incident_description = incident_description.strip()
    incident_date = incident_date.strip()
    safe_contact_method = safe_contact_method.strip()

    if len(location_description) < 3:
        raise ValueError("Please provide an approximate location")
    if len(incident_description) < 15:
        raise ValueError("Please provide a clear description (at least 15 characters)")

    # Only store reporter_id if user is logged in and not submitting anonymously
    reporter_id = None
    if user and identity_mode in ("identified", "confidential"):
        reporter_id = user["id"]

    ref_code = generate_reference_code("SC", 8)
    while conn.execute("SELECT id FROM sc_reports WHERE reference_code = ?", (ref_code,)).fetchone():
        ref_code = generate_reference_code("SC", 8)

    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    access_pin = "".join(secrets.choice(alphabet) for _ in range(6))
    pin_hash = hash_password(access_pin)
    now = utc_now()

    cur = conn.execute(
        """
        INSERT INTO sc_reports (
            reference_code, access_pin_hash, reporter_id, category, reporter_type,
            incident_date, location_description, incident_description,
            identity_mode, safe_contact_method, involves_staff, status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'New', ?, ?)
        """,
        (
            ref_code,
            pin_hash,
            reporter_id,
            category,
            reporter_type,
            incident_date,
            location_description,
            incident_description,
            identity_mode,
            safe_contact_method,
            1 if involves_staff else 0,
            now,
            now,
        ),
    )
    report_id = cur.lastrowid

    if evidence:
        key, orig, mime, size_bytes = evidence
        conn.execute(
            """
            INSERT INTO sc_evidence_metadata (report_id, private_storage_key, original_filename, file_type, size_bytes, uploaded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (report_id, key, orig, mime, size_bytes, now),
        )

    conn.execute(
        """
        INSERT INTO sc_case_updates (report_id, authorised_user_id, status, update_note, is_visible_to_reporter, created_at)
        VALUES (?, NULL, 'New', 'Report received and queued for review by the authorised committee.', 1, ?)
        """,
        (report_id, now),
    )

    # IMPORTANT: Audit log records ONLY metadata (never incident_description or PII!)
    write_audit_log(
        conn,
        "safecampus",
        reporter_id,
        "SC_REPORT_SUBMITTED",
        "Report",
        report_id,
        f"ref={ref_code} mode={identity_mode} category={category}",
    )

    return {
        "id": report_id,
        "reference_code": ref_code,
        "access_pin": access_pin,
        "status": "New",
        "created_at": now,
    }


def track_report(conn: sqlite3.Connection, reference_code: str, access_pin: str) -> dict[str, Any]:
    ref = reference_code.strip().upper()
    pin = access_pin.strip().upper()
    if not ref or not pin:
        raise ValueError("Reference code and access passcode are required")
    row = conn.execute("SELECT * FROM sc_reports WHERE reference_code = ?", (ref,)).fetchone()
    if not row or not verify_password(pin, row["access_pin_hash"]):
        raise ValueError("Invalid reference code or access passcode")

    updates = [
        dict(u)
        for u in conn.execute(
            """
            SELECT status, update_note, created_at
            FROM sc_case_updates
            WHERE report_id = ? AND is_visible_to_reporter = 1
            ORDER BY id ASC
            """,
            (row["id"],),
        ).fetchall()
    ]
    return {
        "reference_code": row["reference_code"],
        "category": row["category"],
        "identity_mode": row["identity_mode"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "updates": updates,
    }


def list_my_reports(conn: sqlite3.Connection, user: dict[str, Any]) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, reference_code, category, identity_mode, status, created_at, updated_at
        FROM sc_reports
        WHERE reporter_id = ?
        ORDER BY id DESC
        """,
        (user["id"],),
    ).fetchall()
    return [dict(r) for r in rows]


def _can_access_report(conn: sqlite3.Connection, user: dict[str, Any], report_id: int) -> sqlite3.Row:
    _require_case_staff(user)
    rep = conn.execute("SELECT * FROM sc_reports WHERE id = ?", (report_id,)).fetchone()
    if not rep:
        raise ValueError("Report not found")
    if user["role"] == "committee_admin":
        return rep
    assigned = conn.execute(
        "SELECT id FROM sc_case_assignments WHERE report_id = ? AND officer_id = ?",
        (report_id, user["id"]),
    ).fetchone()
    if not assigned:
        raise PermissionError("Support Officers can only view reports assigned to them")
    return rep


def _sanitize_report_for_staff(conn: sqlite3.Connection, rep: sqlite3.Row, viewer: dict[str, Any]) -> dict[str, Any]:
    """Hide reporter identity for anonymous & confidential reports from ordinary support officers."""
    d = dict(rep)
    d.pop("access_pin_hash", None)

    reporter_display = "Anonymous"
    if rep["identity_mode"] == "identified" and rep["reporter_id"]:
        u = conn.execute("SELECT name, email, department FROM users WHERE id = ?", (rep["reporter_id"],)).fetchone()
        if u:
            reporter_display = f"{u['name']} ({u['email']}, {u['department']})"
    elif rep["identity_mode"] == "confidential":
        if viewer["role"] == "committee_admin" and rep["reporter_id"]:
            u = conn.execute("SELECT name, department FROM users WHERE id = ?", (rep["reporter_id"],)).fetchone()
            reporter_display = f"Confidential — Committee Restricted ({u['name']}, {u['department']})" if u else "Confidential"
        else:
            reporter_display = "Confidential (Identity masked from ordinary officer view)"
    d["reporter_display"] = reporter_display
    d.pop("reporter_id", None)

    assignments = [
        dict(a)
        for a in conn.execute(
            """
            SELECT ca.officer_id, u.name AS officer_name, ca.assigned_at
            FROM sc_case_assignments ca JOIN users u ON u.id = ca.officer_id
            WHERE ca.report_id = ?
            """,
            (rep["id"],),
        ).fetchall()
    ]
    updates = [
        dict(u)
        for u in conn.execute(
            """
            SELECT cu.id, cu.status, cu.update_note, cu.is_visible_to_reporter,
                   COALESCE(usr.name, 'System') AS author_name, cu.created_at
            FROM sc_case_updates cu LEFT JOIN users usr ON usr.id = cu.authorised_user_id
            WHERE cu.report_id = ?
            ORDER BY cu.id ASC
            """,
            (rep["id"],),
        ).fetchall()
    ]
    evidence = [
        dict(e)
        for e in conn.execute(
            "SELECT id, original_filename, file_type, size_bytes, uploaded_at FROM sc_evidence_metadata WHERE report_id = ?",
            (rep["id"],),
        ).fetchall()
    ]
    d["assignments"] = assignments
    d["updates"] = updates
    d["evidence"] = evidence
    return d


def get_staff_dashboard(conn: sqlite3.Connection, user: dict[str, Any]) -> dict[str, Any]:
    _require_case_staff(user)
    write_audit_log(conn, "safecampus", user["id"], "SC_DASHBOARD_VIEWED", "Dashboard", None, f"role={user['role']}")

    if user["role"] == "committee_admin":
        rows = conn.execute("SELECT * FROM sc_reports ORDER BY id DESC").fetchall()
    else:
        rows = conn.execute(
            """
            SELECT r.* FROM sc_reports r
            JOIN sc_case_assignments ca ON ca.report_id = r.id
            WHERE ca.officer_id = ?
            ORDER BY r.id DESC
            """,
            (user["id"],),
        ).fetchall()

    cases = [_sanitize_report_for_staff(conn, r, user) for r in rows]
    officers = [
        dict(o)
        for o in conn.execute(
            "SELECT id, name, email, department FROM users WHERE role = 'support_officer' ORDER BY name ASC"
        ).fetchall()
    ]

    # Aggregated non-identifying statistics (small-group suppression < 5 for categories)
    total_reports = conn.execute("SELECT COUNT(*) AS c FROM sc_reports").fetchone()["c"]
    status_counts = {
        r["status"]: r["cnt"]
        for r in conn.execute("SELECT status, COUNT(*) AS cnt FROM sc_reports GROUP BY status").fetchall()
    }
    raw_cat = conn.execute("SELECT category, COUNT(*) AS cnt FROM sc_reports GROUP BY category").fetchall()
    category_stats = [
        {"category": r["category"], "count": r["cnt"] if r["cnt"] >= 5 else "<5 (suppressed for privacy)"}
        for r in raw_cat
    ]

    audit_logs: list[dict[str, Any]] = []
    if user["role"] == "committee_admin":
        audit_logs = [
            dict(a)
            for a in conn.execute(
                """
                SELECT a.id, COALESCE(u.name, 'Anonymous/System') AS actor_name,
                       a.action, a.entity_type, a.entity_id, a.details, a.created_at
                FROM audit_logs a LEFT JOIN users u ON u.id = a.actor_id
                WHERE a.module = 'safecampus'
                ORDER BY a.id DESC LIMIT 30
                """
            ).fetchall()
        ]

    return {
        "cases": cases,
        "officers": officers,
        "stats": {
            "total_reports": total_reports,
            "by_status": status_counts,
            "by_category": category_stats,
        },
        "audit_logs": audit_logs,
    }


def assign_case_to_officer(
    conn: sqlite3.Connection,
    admin_user: dict[str, Any],
    report_id: int,
    officer_id: int,
) -> dict[str, Any]:
    if not admin_user or admin_user["role"] != "committee_admin":
        raise PermissionError("Only Committee Administrators can assign reports")
    rep = conn.execute("SELECT * FROM sc_reports WHERE id = ?", (report_id,)).fetchone()
    if not rep:
        raise ValueError("Report not found")
    officer = conn.execute(
        "SELECT id, name FROM users WHERE id = ? AND role = 'support_officer'",
        (officer_id,),
    ).fetchone()
    if not officer:
        raise ValueError("Selected user is not an authorised Support Officer")

    now = utc_now()
    conn.execute(
        """
        INSERT OR IGNORE INTO sc_case_assignments (report_id, officer_id, assigned_by_id, assigned_at)
        VALUES (?, ?, ?, ?)
        """,
        (report_id, officer_id, admin_user["id"], now),
    )
    if rep["status"] == "New":
        conn.execute("UPDATE sc_reports SET status = 'Acknowledged', updated_at = ? WHERE id = ?", (now, report_id))
        conn.execute(
            """
            INSERT INTO sc_case_updates (report_id, authorised_user_id, status, update_note, is_visible_to_reporter, created_at)
            VALUES (?, ?, 'Acknowledged', 'Case acknowledged and assigned to an authorised Support Officer.', 1, ?)
            """,
            (report_id, admin_user["id"], now),
        )
    write_audit_log(
        conn,
        "safecampus",
        admin_user["id"],
        "SC_CASE_ASSIGNED",
        "Report",
        report_id,
        f"ref={rep['reference_code']} assigned_officer_id={officer_id}",
    )
    return {"report_id": report_id, "officer_id": officer_id, "officer_name": officer["name"]}


def add_case_update(
    conn: sqlite3.Connection,
    user: dict[str, Any],
    report_id: int,
    new_status: str,
    update_note: str,
    visible_to_reporter: bool,
) -> dict[str, Any]:
    rep = _can_access_report(conn, user, report_id)
    if new_status not in SC_STATUSES:
        raise ValueError(f"Invalid status: {new_status}")
    update_note = update_note.strip()
    if not update_note:
        raise ValueError("Update note is required")
    if new_status == "Closed" and user["role"] not in ("committee_admin", "support_officer"):
        raise PermissionError("Only authorised staff can close a case")

    now = utc_now()
    conn.execute("UPDATE sc_reports SET status = ?, updated_at = ? WHERE id = ?", (new_status, now, report_id))
    cur = conn.execute(
        """
        INSERT INTO sc_case_updates (report_id, authorised_user_id, status, update_note, is_visible_to_reporter, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (report_id, user["id"], new_status, update_note, 1 if visible_to_reporter else 0, now),
    )
    write_audit_log(
        conn,
        "safecampus",
        user["id"],
        "SC_CASE_UPDATED",
        "Report",
        report_id,
        f"ref={rep['reference_code']} status={new_status} reporter_visible={visible_to_reporter}",
    )
    return dict(conn.execute("SELECT * FROM sc_case_updates WHERE id = ?", (cur.lastrowid,)).fetchone())
