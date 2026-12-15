"""Business logic for Project 3: Smart Library Seat Management (100% software-based)."""

from __future__ import annotations

import csv
import io
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from shared.db_core import create_notification, utc_now, write_audit_log
from shared.security import generate_reference_code


def _require_librarian(user: dict[str, Any] | None) -> dict[str, Any]:
    if not user:
        raise PermissionError("Authentication required")
    if user["role"] not in ("librarian", "admin"):
        raise PermissionError("Librarian or Admin role required")
    return user


def _parse_local_dt(date_str: str, time_str: str) -> datetime:
    return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")


def get_policy(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM lib_policy WHERE id = 1").fetchone()
    return dict(row)


def expire_overdue_bookings(conn: sqlite3.Connection, now_dt: datetime | None = None) -> int:
    """Transition reserved bookings past start_time + grace_period_minutes to 'expired'."""
    policy = get_policy(conn)
    grace = int(policy["grace_period_minutes"])
    now = now_dt or datetime.now()

    rows = conn.execute(
        """
        SELECT b.id, b.booking_date, ts.start_time, b.seat_id, b.user_id, b.booking_reference
        FROM lib_bookings b
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        WHERE b.status = 'reserved'
        """
    ).fetchall()

    expired_count = 0
    for r in rows:
        try:
            cutoff = _parse_local_dt(r["booking_date"], r["start_time"]) + timedelta(minutes=grace)
        except ValueError:
            continue
        if now > cutoff:
            conn.execute("UPDATE lib_bookings SET status = 'expired' WHERE id = ?", (r["id"],))
            expired_count += 1
    return expired_count


def get_seat_map(
    conn: sqlite3.Connection,
    booking_date: str,
    time_slot_id: int,
    floor_id: int | None = None,
    section_id: int | None = None,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """Return seat availability WITHOUT exposing any student personal details."""
    expire_overdue_bookings(conn, now_dt=now_dt)
    slot = conn.execute("SELECT * FROM lib_time_slots WHERE id = ?", (time_slot_id,)).fetchone()
    if not slot:
        raise ValueError("Selected time slot does not exist")

    sql = """
        SELECT s.id, s.seat_label, s.seat_type, s.status AS seat_status,
               sec.id AS section_id, sec.section_name, sec.description AS section_description,
               f.id AS floor_id, f.floor_name
        FROM lib_seats s
        JOIN lib_sections sec ON sec.id = s.section_id
        JOIN lib_floors f ON f.id = sec.floor_id
        WHERE 1=1
    """
    params: list[Any] = []
    if floor_id:
        sql += " AND f.id = ?"
        params.append(floor_id)
    if section_id:
        sql += " AND sec.id = ?"
        params.append(section_id)
    sql += " ORDER BY f.display_order ASC, sec.section_name ASC, s.seat_label ASC"

    seat_rows = conn.execute(sql, params).fetchall()

    # Fetch overlapping active bookings for this date (status only, zero student PII)
    active_bookings = conn.execute(
        """
        SELECT b.seat_id, b.status
        FROM lib_bookings b
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        WHERE b.booking_date = ?
          AND b.status IN ('reserved', 'checked_in')
          AND ts.start_time < ?
          AND ts.end_time > ?
        """,
        (booking_date, slot["end_time"], slot["start_time"]),
    ).fetchall()
    booking_state_by_seat: dict[int, str] = {}
    for b in active_bookings:
        # checked_in takes precedence over reserved if multiple
        if booking_state_by_seat.get(b["seat_id"]) != "checked_in":
            booking_state_by_seat[b["seat_id"]] = b["status"]

    # Latest software desk occupancy state (recorded by staff or software desk check-in)
    latest_occ: dict[int, str] = {}
    for o in conn.execute(
        """
        SELECT oe.seat_id, oe.occupancy_state
        FROM lib_occupancy_events oe
        INNER JOIN (
            SELECT seat_id, MAX(id) AS max_id FROM lib_occupancy_events GROUP BY seat_id
        ) latest ON latest.max_id = oe.id
        """
    ).fetchall():
        latest_occ[o["seat_id"]] = o["occupancy_state"]

    seats_out = []
    for s in seat_rows:
        if s["seat_status"] == "out_of_service":
            state = "out_of_service"
        elif s["id"] in booking_state_by_seat:
            state = booking_state_by_seat[s["id"]]  # 'reserved' or 'checked_in'
        else:
            state = "available"
        seats_out.append(
            {
                "id": s["id"],
                "seat_label": s["seat_label"],
                "seat_type": s["seat_type"],
                "state": state,
                "software_occupancy": latest_occ.get(s["id"], "vacant"),
                "section_id": s["section_id"],
                "section_name": s["section_name"],
                "floor_id": s["floor_id"],
                "floor_name": s["floor_name"],
            }
        )

    return {"date": booking_date, "time_slot": dict(slot), "seats": seats_out}


def create_booking(
    conn: sqlite3.Connection,
    user: dict[str, Any],
    seat_id: int,
    booking_date: str,
    time_slot_id: int,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """Create a seat booking inside an IMMEDIATE transaction preventing double-bookings."""
    now = now_dt or datetime.now()
    expire_overdue_bookings(conn, now_dt=now)

    try:
        parsed_date = datetime.strptime(booking_date.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Invalid booking date format (expected YYYY-MM-DD)") from exc
    if parsed_date < now.date():
        raise ValueError("Cannot book a seat for a past date")

    seat = conn.execute("SELECT * FROM lib_seats WHERE id = ?", (seat_id,)).fetchone()
    if not seat:
        raise ValueError("Seat not found")
    if seat["status"] != "active":
        raise ValueError("This seat is currently out of service")

    slot = conn.execute("SELECT * FROM lib_time_slots WHERE id = ?", (time_slot_id,)).fetchone()
    if not slot or not slot["active"]:
        raise ValueError("Selected time slot is unavailable")

    slot_end_dt = _parse_local_dt(booking_date, slot["end_time"])
    if slot_end_dt <= now:
        raise ValueError("Cannot book a time slot that has already ended")

    # 1. Check overlapping active booking on the same seat
    conflict = conn.execute(
        """
        SELECT b.id FROM lib_bookings b
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        WHERE b.seat_id = ?
          AND b.booking_date = ?
          AND b.status IN ('reserved', 'checked_in')
          AND ts.start_time < ?
          AND ts.end_time > ?
        LIMIT 1
        """,
        (seat_id, booking_date, slot["end_time"], slot["start_time"]),
    ).fetchone()
    if conflict:
        raise ValueError("Seat is already reserved for an overlapping time slot")

    # 2. Check student's own overlapping booking & max active policy
    policy = get_policy(conn)
    user_overlap = conn.execute(
        """
        SELECT b.id FROM lib_bookings b
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        WHERE b.user_id = ?
          AND b.booking_date = ?
          AND b.status IN ('reserved', 'checked_in')
          AND ts.start_time < ?
          AND ts.end_time > ?
        LIMIT 1
        """,
        (user["id"], booking_date, slot["end_time"], slot["start_time"]),
    ).fetchone()
    if user_overlap:
        raise ValueError("You already have an overlapping booking during this time")

    active_cnt = conn.execute(
        "SELECT COUNT(*) AS c FROM lib_bookings WHERE user_id = ? AND status IN ('reserved', 'checked_in')",
        (user["id"],),
    ).fetchone()["c"]
    if active_cnt >= int(policy["max_active_bookings"]):
        raise ValueError(f"Maximum {policy['max_active_bookings']} active bookings allowed per student")

    ref = generate_reference_code("LIB", 8)
    while conn.execute("SELECT id FROM lib_bookings WHERE booking_reference = ?", (ref,)).fetchone():
        ref = generate_reference_code("LIB", 8)
    checkin_code = "".join(secrets.choice("0123456789") for _ in range(6))

    cur = conn.execute(
        """
        INSERT INTO lib_bookings (user_id, seat_id, booking_date, time_slot_id, status, booking_reference, checkin_code, created_at)
        VALUES (?, ?, ?, ?, 'reserved', ?, ?, ?)
        """,
        (user["id"], seat_id, booking_date, time_slot_id, ref, checkin_code, utc_now()),
    )
    bid = cur.lastrowid
    write_audit_log(conn, "library", user["id"], "LIB_BOOKING_CREATED", "Booking", bid, f"seat={seat['seat_label']} date={booking_date}")
    create_notification(
        conn,
        user["id"],
        "library",
        f"Seat {seat['seat_label']} reserved for {booking_date} ({slot['slot_name']}). Ref: {ref}, Check-in code: {checkin_code}.",
    )
    return dict(
        conn.execute(
            """
            SELECT b.*, s.seat_label, ts.slot_name, ts.start_time, ts.end_time
            FROM lib_bookings b
            JOIN lib_seats s ON s.id = b.seat_id
            JOIN lib_time_slots ts ON ts.id = b.time_slot_id
            WHERE b.id = ?
            """,
            (bid,),
        ).fetchone()
    )


def cancel_booking(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    booking_id: int,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    booking = conn.execute(
        """
        SELECT b.*, ts.start_time, s.seat_label
        FROM lib_bookings b
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        JOIN lib_seats s ON s.id = b.seat_id
        WHERE b.id = ?
        """,
        (booking_id,),
    ).fetchone()
    if not booking:
        raise ValueError("Booking not found")

    is_librarian = actor["role"] in ("librarian", "admin")
    if not is_librarian and booking["user_id"] != actor["id"]:
        raise PermissionError("You can only cancel your own bookings")
    if booking["status"] not in ("reserved", "checked_in"):
        raise ValueError(f"Booking is already {booking['status']}")

    if not is_librarian:
        policy = get_policy(conn)
        deadline = _parse_local_dt(booking["booking_date"], booking["start_time"]) - timedelta(
            minutes=int(policy["cancel_deadline_minutes"])
        )
        now = now_dt or datetime.now()
        if now > deadline:
            raise ValueError(
                f"Self-cancellation closes {policy['cancel_deadline_minutes']} minutes before the slot starts. Contact the librarian desk."
            )

    conn.execute("UPDATE lib_bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
    conn.execute(
        "INSERT INTO lib_occupancy_events (seat_id, occupancy_state, recorded_at, source) VALUES (?, 'vacant', ?, 'staff')",
        (booking["seat_id"], utc_now()),
    )
    write_audit_log(conn, "library", actor["id"], "LIB_BOOKING_CANCELLED", "Booking", booking_id, f"ref={booking['booking_reference']}")
    return {"id": booking_id, "status": "cancelled"}


def software_checkin(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    booking_id: int | None = None,
    booking_reference: str | None = None,
    checkin_code: str | None = None,
) -> dict[str, Any]:
    """100% software check-in via student digital pass/code OR librarian desk verification."""
    is_librarian = actor["role"] in ("librarian", "admin")
    if booking_id is not None:
        booking = conn.execute("SELECT * FROM lib_bookings WHERE id = ?", (booking_id,)).fetchone()
    elif booking_reference:
        booking = conn.execute(
            "SELECT * FROM lib_bookings WHERE booking_reference = ?",
            (booking_reference.strip().upper(),),
        ).fetchone()
    else:
        raise ValueError("Booking ID or reference is required")

    if not booking:
        raise ValueError("Booking not found")
    if not is_librarian:
        if booking["user_id"] != actor["id"]:
            raise PermissionError("You can only check into your own booking")
        if not checkin_code or checkin_code.strip() != booking["checkin_code"]:
            raise ValueError("Invalid software check-in code")
    if booking["status"] != "reserved":
        raise ValueError(f"Cannot check in: booking status is '{booking['status']}'")

    now = utc_now()
    conn.execute("UPDATE lib_bookings SET status = 'checked_in', checked_in_at = ? WHERE id = ?", (now, booking["id"]))
    conn.execute(
        "INSERT INTO lib_occupancy_events (seat_id, occupancy_state, recorded_at, source) VALUES (?, 'occupied', ?, ?)",
        (booking["seat_id"], now, "staff" if is_librarian else "desk_checkin"),
    )
    write_audit_log(
        conn,
        "library",
        actor["id"],
        "LIB_CHECKIN",
        "Booking",
        booking["id"],
        f"ref={booking['booking_reference']} mode={'librarian_desk' if is_librarian else 'software_code'}",
    )
    return {"id": booking["id"], "status": "checked_in", "checked_in_at": now}


def get_my_bookings(conn: sqlite3.Connection, user: dict[str, Any]) -> list[dict[str, Any]]:
    expire_overdue_bookings(conn)
    rows = conn.execute(
        """
        SELECT b.*, s.seat_label, s.seat_type, sec.section_name, f.floor_name,
               ts.slot_name, ts.start_time, ts.end_time
        FROM lib_bookings b
        JOIN lib_seats s ON s.id = b.seat_id
        JOIN lib_sections sec ON sec.id = s.section_id
        JOIN lib_floors f ON f.id = sec.floor_id
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        WHERE b.user_id = ?
        ORDER BY b.booking_date DESC, ts.start_time DESC, b.id DESC
        """,
        (user["id"],),
    ).fetchall()
    return [dict(r) for r in rows]


def librarian_dashboard_data(conn: sqlite3.Connection, actor: dict[str, Any]) -> dict[str, Any]:
    _require_librarian(actor)
    expired_now = expire_overdue_bookings(conn)

    total_seats = conn.execute("SELECT COUNT(*) AS c FROM lib_seats").fetchone()["c"]
    out_of_service = conn.execute("SELECT COUNT(*) AS c FROM lib_seats WHERE status = 'out_of_service'").fetchone()["c"]
    total_bookings = conn.execute("SELECT COUNT(*) AS c FROM lib_bookings").fetchone()["c"]
    checked_in_cnt = conn.execute("SELECT COUNT(*) AS c FROM lib_bookings WHERE status = 'checked_in'").fetchone()["c"]
    expired_cnt = conn.execute("SELECT COUNT(*) AS c FROM lib_bookings WHERE status = 'expired'").fetchone()["c"]
    reserved_cnt = conn.execute("SELECT COUNT(*) AS c FROM lib_bookings WHERE status = 'reserved'").fetchone()["c"]

    seats_by_section = [
        dict(r)
        for r in conn.execute(
            """
            SELECT f.floor_name, sec.section_name, COUNT(s.id) AS total_seats,
                   SUM(CASE WHEN s.status = 'out_of_service' THEN 1 ELSE 0 END) AS maintenance_seats
            FROM lib_sections sec
            JOIN lib_floors f ON f.id = sec.floor_id
            LEFT JOIN lib_seats s ON s.section_id = sec.id
            GROUP BY sec.id
            ORDER BY f.display_order ASC, sec.section_name ASC
            """
        ).fetchall()
    ]

    peak_slots = [
        dict(r)
        for r in conn.execute(
            """
            SELECT ts.slot_name, COUNT(b.id) AS bookings_count
            FROM lib_time_slots ts
            LEFT JOIN lib_bookings b ON b.time_slot_id = ts.id AND b.status IN ('reserved', 'checked_in')
            GROUP BY ts.id
            ORDER BY bookings_count DESC
            """
        ).fetchall()
    ]

    bookings = [
        dict(r)
        for r in conn.execute(
            """
            SELECT b.id, b.booking_reference, b.booking_date, b.status, b.checked_in_at,
                   s.seat_label, ts.slot_name, u.name AS student_name, u.college_user_id
            FROM lib_bookings b
            JOIN lib_seats s ON s.id = b.seat_id
            JOIN lib_time_slots ts ON ts.id = b.time_slot_id
            JOIN users u ON u.id = b.user_id
            ORDER BY b.id DESC
            LIMIT 50
            """
        ).fetchall()
    ]

    seats = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.id, s.seat_label, s.seat_type, s.status, sec.section_name, f.floor_name
            FROM lib_seats s
            JOIN lib_sections sec ON sec.id = s.section_id
            JOIN lib_floors f ON f.id = sec.floor_id
            ORDER BY f.display_order ASC, s.seat_label ASC
            """
        ).fetchall()
    ]

    slots = [dict(r) for r in conn.execute("SELECT * FROM lib_time_slots ORDER BY start_time ASC").fetchall()]
    floors = [dict(r) for r in conn.execute("SELECT * FROM lib_floors ORDER BY display_order ASC").fetchall()]
    sections = [
        dict(r)
        for r in conn.execute(
            "SELECT sec.*, f.floor_name FROM lib_sections sec JOIN lib_floors f ON f.id = sec.floor_id ORDER BY f.display_order ASC"
        ).fetchall()
    ]
    audit_logs = [
        dict(r)
        for r in conn.execute(
            """
            SELECT a.id, COALESCE(u.name, 'System') AS actor_name, a.action, a.details, a.created_at
            FROM audit_logs a LEFT JOIN users u ON u.id = a.actor_id
            WHERE a.module = 'library'
            ORDER BY a.id DESC LIMIT 30
            """
        ).fetchall()
    ]

    bookings_by_date = [
        dict(r)
        for r in conn.execute(
            """
            SELECT booking_date, COUNT(*) AS total,
                   SUM(CASE WHEN status = 'checked_in' THEN 1 ELSE 0 END) AS checked_in,
                   SUM(CASE WHEN status = 'expired' THEN 1 ELSE 0 END) AS expired
            FROM lib_bookings
            GROUP BY booking_date
            ORDER BY booking_date DESC
            LIMIT 10
            """
        ).fetchall()
    ]
    non_cancelled = conn.execute("SELECT COUNT(*) AS c FROM lib_bookings WHERE status != 'cancelled'").fetchone()["c"]
    checkin_rate = round((checked_in_cnt / non_cancelled) * 100, 1) if non_cancelled > 0 else 0.0
    no_show_rate = round((expired_cnt / non_cancelled) * 100, 1) if non_cancelled > 0 else 0.0

    return {
        "policy": get_policy(conn),
        "expired_swept": expired_now,
        "metrics": {
            "total_seats": total_seats,
            "out_of_service": out_of_service,
            "active_reserved": reserved_cnt,
            "checked_in": checked_in_cnt,
            "no_show_expired": expired_cnt,
            "total_bookings": total_bookings,
            "checkin_rate_pct": checkin_rate,
            "no_show_rate_pct": no_show_rate,
        },
        "seats_by_section": seats_by_section,
        "peak_slots": peak_slots,
        "bookings_by_date": bookings_by_date,
        "bookings": bookings,
        "seats": seats,
        "slots": slots,
        "floors": floors,
        "sections": sections,
        "audit_logs": audit_logs,
    }


def librarian_add_floor(conn: sqlite3.Connection, actor: dict[str, Any], floor_name: str, display_order: int = 1) -> dict[str, Any]:
    _require_librarian(actor)
    name = floor_name.strip()
    if not name:
        raise ValueError("Floor name is required")
    if conn.execute("SELECT id FROM lib_floors WHERE lower(floor_name) = lower(?)", (name,)).fetchone():
        raise ValueError("A floor with that name already exists")
    cur = conn.execute("INSERT INTO lib_floors (floor_name, display_order) VALUES (?, ?)", (name, display_order))
    fid = cur.lastrowid
    write_audit_log(conn, "library", actor["id"], "LIB_FLOOR_ADDED", "Floor", fid, name)
    return dict(conn.execute("SELECT * FROM lib_floors WHERE id = ?", (fid,)).fetchone())


def librarian_add_section(conn: sqlite3.Connection, actor: dict[str, Any], floor_id: int, section_name: str, description: str = "") -> dict[str, Any]:
    _require_librarian(actor)
    name = section_name.strip()
    if not name:
        raise ValueError("Section name is required")
    if not conn.execute("SELECT id FROM lib_floors WHERE id = ?", (floor_id,)).fetchone():
        raise ValueError("Floor not found")
    cur = conn.execute(
        "INSERT INTO lib_sections (floor_id, section_name, description) VALUES (?, ?, ?)",
        (floor_id, name, description.strip()),
    )
    sid = cur.lastrowid
    write_audit_log(conn, "library", actor["id"], "LIB_SECTION_ADDED", "Section", sid, f"{name} on floor#{floor_id}")
    return dict(conn.execute("SELECT * FROM lib_sections WHERE id = ?", (sid,)).fetchone())


def librarian_add_time_slot(conn: sqlite3.Connection, actor: dict[str, Any], slot_name: str, start_time: str, end_time: str) -> dict[str, Any]:
    _require_librarian(actor)
    name = slot_name.strip()
    start_time = start_time.strip()
    end_time = end_time.strip()
    if not name or not start_time or not end_time:
        raise ValueError("Slot name, start time, and end time are required")
    try:
        t_start = datetime.strptime(start_time, "%H:%M")
        t_end = datetime.strptime(end_time, "%H:%M")
    except ValueError as exc:
        raise ValueError("Times must be in HH:MM format") from exc
    if t_end <= t_start:
        raise ValueError("End time must be after start time")
    cur = conn.execute(
        "INSERT INTO lib_time_slots (slot_name, start_time, end_time, active) VALUES (?, ?, ?, 1)",
        (name, start_time, end_time),
    )
    tid = cur.lastrowid
    write_audit_log(conn, "library", actor["id"], "LIB_SLOT_ADDED", "TimeSlot", tid, f"{name} ({start_time}-{end_time})")
    return dict(conn.execute("SELECT * FROM lib_time_slots WHERE id = ?", (tid,)).fetchone())


def librarian_toggle_time_slot(conn: sqlite3.Connection, actor: dict[str, Any], slot_id: int) -> dict[str, Any]:
    _require_librarian(actor)
    slot = conn.execute("SELECT * FROM lib_time_slots WHERE id = ?", (slot_id,)).fetchone()
    if not slot:
        raise ValueError("Time slot not found")
    next_active = 0 if slot["active"] else 1
    conn.execute("UPDATE lib_time_slots SET active = ? WHERE id = ?", (next_active, slot_id))
    write_audit_log(conn, "library", actor["id"], "LIB_SLOT_TOGGLED", "TimeSlot", slot_id, f"{slot['slot_name']} active={bool(next_active)}")
    return dict(conn.execute("SELECT * FROM lib_time_slots WHERE id = ?", (slot_id,)).fetchone())


def librarian_set_seat_status(conn: sqlite3.Connection, actor: dict[str, Any], seat_id: int, status: str) -> dict[str, Any]:
    _require_librarian(actor)
    if status not in ("active", "out_of_service"):
        raise ValueError("Invalid seat status")
    seat = conn.execute("SELECT * FROM lib_seats WHERE id = ?", (seat_id,)).fetchone()
    if not seat:
        raise ValueError("Seat not found")
    conn.execute("UPDATE lib_seats SET status = ? WHERE id = ?", (status, seat_id))
    write_audit_log(conn, "library", actor["id"], "LIB_SEAT_STATUS_CHANGED", "Seat", seat_id, f"{seat['seat_label']} -> {status}")
    return dict(conn.execute("SELECT * FROM lib_seats WHERE id = ?", (seat_id,)).fetchone())


def librarian_add_seat(conn: sqlite3.Connection, actor: dict[str, Any], section_id: int, seat_label: str, seat_type: str) -> dict[str, Any]:
    _require_librarian(actor)
    label = seat_label.strip().upper()
    if not label:
        raise ValueError("Seat label is required")
    if not conn.execute("SELECT id FROM lib_sections WHERE id = ?", (section_id,)).fetchone():
        raise ValueError("Section not found")
    cur = conn.execute(
        "INSERT INTO lib_seats (section_id, seat_label, seat_type, status) VALUES (?, ?, ?, 'active')",
        (section_id, label, seat_type.strip() or "Standard"),
    )
    sid = cur.lastrowid
    write_audit_log(conn, "library", actor["id"], "LIB_SEAT_ADDED", "Seat", sid, f"Added seat {label}")
    return dict(conn.execute("SELECT * FROM lib_seats WHERE id = ?", (sid,)).fetchone())


def librarian_update_policy(
    conn: sqlite3.Connection,
    actor: dict[str, Any],
    opening_hours: str,
    grace_period_minutes: int,
    cancel_deadline_minutes: int,
    max_active_bookings: int,
) -> dict[str, Any]:
    _require_librarian(actor)
    if grace_period_minutes < 0 or cancel_deadline_minutes < 0 or max_active_bookings < 1:
        raise ValueError("Invalid policy numeric values")
    conn.execute(
        """
        UPDATE lib_policy
        SET opening_hours = ?, grace_period_minutes = ?, cancel_deadline_minutes = ?, max_active_bookings = ?
        WHERE id = 1
        """,
        (opening_hours.strip(), grace_period_minutes, cancel_deadline_minutes, max_active_bookings),
    )
    write_audit_log(conn, "library", actor["id"], "LIB_POLICY_UPDATED", "Policy", 1, f"grace={grace_period_minutes}m cancel={cancel_deadline_minutes}m")
    return get_policy(conn)


def export_usage_csv(conn: sqlite3.Connection, actor: dict[str, Any]) -> str:
    _require_librarian(actor)
    rows = conn.execute(
        """
        SELECT b.booking_reference, b.booking_date, ts.slot_name, f.floor_name, sec.section_name, s.seat_label, b.status, b.created_at, b.checked_in_at
        FROM lib_bookings b
        JOIN lib_seats s ON s.id = b.seat_id
        JOIN lib_sections sec ON sec.id = s.section_id
        JOIN lib_floors f ON f.id = sec.floor_id
        JOIN lib_time_slots ts ON ts.id = b.time_slot_id
        ORDER BY b.booking_date DESC, b.id DESC
        """
    ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["booking_reference", "booking_date", "time_slot", "floor", "section", "seat_label", "status", "created_at", "checked_in_at"])
    for r in rows:
        writer.writerow([r["booking_reference"], r["booking_date"], r["slot_name"], r["floor_name"], r["section_name"], r["seat_label"], r["status"], r["created_at"], r["checked_in_at"] or ""])
    return buf.getvalue()
