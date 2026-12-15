"""HTTP routes and page renderer for Project 3: Smart Library Seat Management."""

from __future__ import annotations

import re
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler
from typing import Any

from shared.db_core import db_session, write_audit_log
from shared.http_utils import read_json_body, send_bytes, send_json
from templates.layout import render_page

from modules.library.service import (
    cancel_booking,
    create_booking,
    export_usage_csv,
    get_my_bookings,
    get_policy,
    get_seat_map,
    librarian_add_floor,
    librarian_add_seat,
    librarian_add_section,
    librarian_add_time_slot,
    librarian_dashboard_data,
    librarian_set_seat_status,
    librarian_toggle_time_slot,
    librarian_update_policy,
    software_checkin,
)


def render_library_page(user: dict[str, Any] | None) -> str:
    if not user:
        content = """
        <section class="card">
          <h1 style="margin-top:0;">Smart Library — Seat Booking &amp; Occupancy Management</h1>
          <p class="muted">
            Sign in with your college account to view live library seat availability across floors and sections,
            reserve study seats, check in with your software booking code, or manage library operations.
          </p>
          <a href="/login?next=/library" class="btn btn-lib">Sign In to Smart Library</a>
        </section>
        """
        return render_page(
            title="Smart Library",
            active_nav="library",
            content_html=content,
            user=None,
            show_back_nav=True,
            section_title="Smart Library Seat Management",
        )

    is_librarian = user["role"] in ("librarian", "admin")
    lib_tab = '<button class="tab-btn" data-tab="librarian">Librarian Dashboard</button>' if is_librarian else ""
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    content = f"""
    <section class="flex-between mb-2">
      <div>
        <h1 style="margin:0;">Smart Library — Seat Booking &amp; Occupancy</h1>
        <p class="muted" style="margin:0.2rem 0 0;">100% software-based seat reservation, conflict prevention, cancellation, and desk/code check-in.</p>
      </div>
      <span class="badge badge-lib">Live Shared Database</span>
    </section>

    <div class="tabs" id="libTabs">
      <button class="tab-btn active" data-tab="map">Interactive Seat Map &amp; Booking</button>
      <button class="tab-btn" data-tab="bookings">My Bookings &amp; Check-In</button>
      {lib_tab}
    </div>

    <!-- Tab: Seat Map -->
    <div id="tab-map" class="tab-panel">
      <div id="libRulesBanner" class="alert alert-info">Loading library booking, check-in, and cancellation rules...</div>

      <div class="card mb-2">
        <div class="form-grid" style="grid-template-columns: repeat(4, minmax(0, 1fr));">
          <div class="form-group" style="margin-bottom:0;">
            <label for="libDate">Date</label>
            <input id="libDate" type="date" value="{tomorrow}" />
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label for="libSlot">Time Slot</label>
            <select id="libSlot"></select>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label for="libFloor">Floor</label>
            <select id="libFloor"><option value="">All Floors</option></select>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label for="libSection">Section</label>
            <select id="libSection"><option value="">All Sections</option></select>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="flex-between mb-2">
          <div>
            <h2 style="margin:0;">Seat Layout</h2>
            <p class="muted" style="margin:0.2rem 0 0;">Other students' names and IDs are hidden for privacy. Click an Available seat to select.</p>
          </div>
          <div id="libConfirmBar" class="hidden" style="display:flex; align-items:center; gap:0.65rem;">
            <span id="libSelectedLabel" class="badge badge-info"></span>
            <button id="libConfirmBtn" class="btn btn-lib" type="button">Confirm Seat Reservation</button>
          </div>
        </div>

        <div class="seat-legend" aria-label="Seat state legend">
          <span><span class="badge badge-success">Available</span></span>
          <span><span class="badge badge-info">Selected</span></span>
          <span><span class="badge badge-warning">Reserved</span></span>
          <span><span class="badge badge-danger">Checked In / Occupied</span></span>
          <span><span class="badge badge-neutral">Out of Service</span></span>
        </div>

        <div id="libSeatGrid" class="seat-grid" role="grid" aria-label="Library seats">Loading seat map...</div>
      </div>
    </div>

    <!-- Tab: My Bookings -->
    <div id="tab-bookings" class="tab-panel hidden">
      <div class="card mb-2" style="max-width:620px;">
        <h2 style="margin-top:0;">Software Desk / Self Check-In</h2>
        <p class="muted">Enter your booking reference and 6-digit software check-in code upon arriving at your reserved library desk.</p>
        <form id="libCheckinForm" class="form-grid">
          <div class="form-group">
            <label for="checkinRef">Booking Reference</label>
            <input id="checkinRef" type="text" required placeholder="LIB-XXXXXXXX" />
          </div>
          <div class="form-group">
            <label for="checkinCode">Check-In Code</label>
            <input id="checkinCode" type="text" required placeholder="6-digit code" />
          </div>
          <div class="form-group full" style="margin-bottom:0;">
            <button type="submit" class="btn btn-lib">Check In Now</button>
          </div>
        </form>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">My Reservation History</h2>
        <div id="libMyBookings" class="muted">Loading...</div>
      </div>
    </div>

    <!-- Tab: Librarian Dashboard -->
    <div id="tab-librarian" class="tab-panel hidden">
      <div class="flex-between mb-2">
        <h2 style="margin:0;">Librarian Operations &amp; Analytics</h2>
        <div style="display:flex; gap:0.5rem;">
          <button id="libSweepBtn" class="btn btn-secondary btn-sm" type="button">Run No-Show Expiry Sweep</button>
          <a href="/api/library/librarian/report.csv" class="btn btn-lib btn-sm">Export Usage CSV</a>
        </div>
      </div>

      <div id="libMetricsGrid" class="grid-4 mb-2"></div>

      <div class="grid-2 mb-2">
        <div class="card">
          <h3 style="margin-top:0;">Policy &amp; Operating Hours</h3>
          <form id="libPolicyForm">
            <div class="form-grid">
              <div class="form-group full">
                <label for="polHours">Opening Hours</label>
                <input id="polHours" type="text" required />
              </div>
              <div class="form-group">
                <label for="polGrace">No-Show Grace Period (mins)</label>
                <input id="polGrace" type="number" min="0" required />
              </div>
              <div class="form-group">
                <label for="polCancel">Cancel Deadline (mins before slot)</label>
                <input id="polCancel" type="number" min="0" required />
              </div>
              <div class="form-group">
                <label for="polMax">Max Active Bookings / Student</label>
                <input id="polMax" type="number" min="1" required />
              </div>
            </div>
            <button type="submit" class="btn btn-lib btn-sm">Save Policy</button>
          </form>
        </div>

        <div class="card">
          <h3 style="margin-top:0;">Add New Seat</h3>
          <form id="libAddSeatForm">
            <div class="form-grid">
              <div class="form-group">
                <label for="newSeatSection">Section</label>
                <select id="newSeatSection" required></select>
              </div>
              <div class="form-group">
                <label for="newSeatLabel">Seat Label (e.g. G-A-07)</label>
                <input id="newSeatLabel" type="text" required />
              </div>
              <div class="form-group full">
                <label for="newSeatType">Seat Type</label>
                <select id="newSeatType">
                  <option>Standard</option>
                  <option>Power Outlet</option>
                  <option>Quiet Desk</option>
                  <option>Accessible</option>
                </select>
              </div>
            </div>
            <button type="submit" class="btn btn-secondary btn-sm">Add Seat</button>
          </form>
          <hr style="border:none; border-top:1px solid var(--border); margin:1rem 0;" />
          <h4 style="margin:0 0 0.4rem;">Peak Usage &amp; Section Breakdown</h4>
          <div id="libAnalyticsBreakdown" class="muted">Loading...</div>
        </div>
      </div>

      <div class="grid-2 mb-2">
        <div class="card">
          <h3 style="margin-top:0;">Manage Floors &amp; Sections</h3>
          <form id="libAddFloorForm" class="flex-between mb-2">
            <input id="newFloorName" type="text" required placeholder="New floor (e.g. Second Floor)" style="flex:1;" />
            <input id="newFloorOrder" type="number" value="3" min="1" style="width:80px;" title="Display Order" />
            <button type="submit" class="btn btn-secondary btn-sm">Add Floor</button>
          </form>
          <form id="libAddSectionForm">
            <div class="form-grid">
              <div class="form-group">
                <label for="newSecFloor">Floor</label>
                <select id="newSecFloor" required></select>
              </div>
              <div class="form-group">
                <label for="newSecName">Section Name</label>
                <input id="newSecName" type="text" required placeholder="e.g. Group Study Pods" />
              </div>
              <div class="form-group full">
                <label for="newSecDesc">Description</label>
                <input id="newSecDesc" type="text" placeholder="Optional description" />
              </div>
            </div>
            <button type="submit" class="btn btn-secondary btn-sm">Add Section</button>
          </form>
        </div>

        <div class="card">
          <h3 style="margin-top:0;">Manage Time Slots</h3>
          <form id="libAddSlotForm" class="mb-2">
            <div class="form-grid">
              <div class="form-group full">
                <label for="newSlotName">Slot Name</label>
                <input id="newSlotName" type="text" required placeholder="e.g. Late Study (20:00 - 22:00)" />
              </div>
              <div class="form-group">
                <label for="newSlotStart">Start Time</label>
                <input id="newSlotStart" type="time" required />
              </div>
              <div class="form-group">
                <label for="newSlotEnd">End Time</label>
                <input id="newSlotEnd" type="time" required />
              </div>
            </div>
            <button type="submit" class="btn btn-secondary btn-sm">Add Time Slot</button>
          </form>
          <div id="libSlotsList" class="muted">Loading slots...</div>
        </div>
      </div>

      <div class="card mb-2">
        <h3 style="margin-top:0;">Seat Maintenance Control</h3>
        <div id="libSeatsTable" class="muted">Loading...</div>
      </div>

      <div class="card mb-2">
        <h3 style="margin-top:0;">Recent Reservations &amp; Desk Check-In</h3>
        <div id="libBookingsTable" class="muted">Loading...</div>
      </div>

      <div class="card">
        <h3 style="margin-top:0;">Library Audit Log</h3>
        <div id="libAuditLogs" class="muted">Loading...</div>
      </div>
    </div>
    """

    return render_page(
        title="Smart Library",
        active_nav="library",
        content_html=content,
        user=user,
        page_scripts=["/static/js/library.js"],
        show_back_nav=True,
        section_title="Smart Library Seat Management",
    )


def handle_library_api(
    method: str,
    path: str,
    query: dict[str, list[str]],
    handler: BaseHTTPRequestHandler,
    user: dict[str, Any] | None,
    ctx: Any,
) -> bool:
    if not user:
        send_json(handler, 401, {"error": "Authentication required"})
        return True

    try:
        if method == "GET" and path == "/api/library/meta":
            with db_session(ctx.db_path) as conn:
                floors = [dict(r) for r in conn.execute("SELECT * FROM lib_floors ORDER BY display_order ASC").fetchall()]
                sections = [dict(r) for r in conn.execute("SELECT * FROM lib_sections ORDER BY floor_id ASC, section_name ASC").fetchall()]
                slots = [dict(r) for r in conn.execute("SELECT * FROM lib_time_slots WHERE active = 1 ORDER BY start_time ASC").fetchall()]
                policy = get_policy(conn)
            send_json(handler, 200, {"floors": floors, "sections": sections, "slots": slots, "policy": policy})
            return True

        if method == "GET" and path == "/api/library/seats":
            bdate = query.get("date", [date.today().isoformat()])[0]
            slot_id = int(query.get("slotId", ["1"])[0])
            floor_id = int(query["floorId"][0]) if query.get("floorId") and query["floorId"][0] else None
            section_id = int(query["sectionId"][0]) if query.get("sectionId") and query["sectionId"][0] else None
            with db_session(ctx.db_path) as conn:
                data = get_seat_map(conn, bdate, slot_id, floor_id, section_id)
            send_json(handler, 200, data)
            return True

        if method == "GET" and path == "/api/library/bookings/me":
            with db_session(ctx.db_path) as conn:
                items = get_my_bookings(conn, user)
            send_json(handler, 200, {"bookings": items})
            return True

        if method == "POST" and path == "/api/library/bookings":
            if not ctx.rate_limiter.allow(f"lib_book:{user['id']}", max_requests=30, window_seconds=60):
                send_json(handler, 429, {"error": "Too many booking requests. Please wait."})
                return True
            body = read_json_body(handler)
            seat_id = int(body.get("seat_id", 0))
            slot_id = int(body.get("time_slot_id", 0))
            bdate = str(body.get("booking_date", ""))
            with db_session(ctx.db_path, immediate=True) as conn:
                booking = create_booking(conn, user, seat_id, bdate, slot_id)
            send_json(handler, 201, {"booking": booking})
            return True

        m_cancel = re.fullmatch(r"/api/library/bookings/(\d+)/cancel", path)
        if method == "POST" and m_cancel:
            bid = int(m_cancel.group(1))
            with db_session(ctx.db_path, immediate=True) as conn:
                res = cancel_booking(conn, user, bid)
            send_json(handler, 200, res)
            return True

        if method == "POST" and path == "/api/library/checkin":
            body = read_json_body(handler)
            with db_session(ctx.db_path, immediate=True) as conn:
                res = software_checkin(
                    conn,
                    user,
                    booking_id=body.get("booking_id"),
                    booking_reference=body.get("booking_reference"),
                    checkin_code=body.get("checkin_code"),
                )
            send_json(handler, 200, res)
            return True

        if method == "GET" and path == "/api/library/librarian/dashboard":
            with db_session(ctx.db_path) as conn:
                dash = librarian_dashboard_data(conn, user)
            send_json(handler, 200, dash)
            return True

        if method == "GET" and path == "/api/library/librarian/report.csv":
            with db_session(ctx.db_path) as conn:
                csv_text = export_usage_csv(conn, user)
            send_bytes(handler, 200, csv_text.encode("utf-8"), "text/csv; charset=utf-8", download_filename="library_usage_report.csv")
            return True

        m_seat_status = re.fullmatch(r"/api/library/librarian/seats/(\d+)/status", path)
        if method in ("PATCH", "POST") and m_seat_status:
            sid = int(m_seat_status.group(1))
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                seat = librarian_set_seat_status(conn, user, sid, str(body.get("status", "")))
            send_json(handler, 200, {"seat": seat})
            return True

        if method == "POST" and path == "/api/library/librarian/seats":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                seat = librarian_add_seat(
                    conn,
                    user,
                    int(body.get("section_id", 0)),
                    str(body.get("seat_label", "")),
                    str(body.get("seat_type", "Standard")),
                )
            send_json(handler, 201, {"seat": seat})
            return True

        if method == "POST" and path == "/api/library/librarian/floors":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                floor = librarian_add_floor(conn, user, str(body.get("floor_name", "")), int(body.get("display_order", 1)))
            send_json(handler, 201, {"floor": floor})
            return True

        if method == "POST" and path == "/api/library/librarian/sections":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                sec = librarian_add_section(
                    conn,
                    user,
                    int(body.get("floor_id", 0)),
                    str(body.get("section_name", "")),
                    str(body.get("description", "")),
                )
            send_json(handler, 201, {"section": sec})
            return True

        if method == "POST" and path == "/api/library/librarian/slots":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                slot = librarian_add_time_slot(
                    conn,
                    user,
                    str(body.get("slot_name", "")),
                    str(body.get("start_time", "")),
                    str(body.get("end_time", "")),
                )
            send_json(handler, 201, {"slot": slot})
            return True

        m_slot_tog = re.fullmatch(r"/api/library/librarian/slots/(\d+)/toggle", path)
        if method in ("PATCH", "POST") and m_slot_tog:
            tid = int(m_slot_tog.group(1))
            with db_session(ctx.db_path) as conn:
                slot = librarian_toggle_time_slot(conn, user, tid)
            send_json(handler, 200, {"slot": slot})
            return True

        if method == "POST" and path == "/api/library/librarian/policy":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                pol = librarian_update_policy(
                    conn,
                    user,
                    str(body.get("opening_hours", "")),
                    int(body.get("grace_period_minutes", 15)),
                    int(body.get("cancel_deadline_minutes", 30)),
                    int(body.get("max_active_bookings", 2)),
                )
            send_json(handler, 200, {"policy": pol})
            return True

        m_lib_checkin = re.fullmatch(r"/api/library/librarian/bookings/(\d+)/checkin", path)
        if method == "POST" and m_lib_checkin:
            bid = int(m_lib_checkin.group(1))
            with db_session(ctx.db_path, immediate=True) as conn:
                res = software_checkin(conn, user, booking_id=bid)
            send_json(handler, 200, res)
            return True

        m_occ = re.fullmatch(r"/api/library/librarian/seats/(\d+)/occupancy", path)
        if method == "POST" and m_occ:
            if user["role"] not in ("librarian", "admin"):
                send_json(handler, 403, {"error": "Librarian or Admin role required"})
                return True
            sid = int(m_occ.group(1))
            body = read_json_body(handler)
            state = str(body.get("occupancy_state", ""))
            if state not in ("occupied", "vacant"):
                raise ValueError("occupancy_state must be 'occupied' or 'vacant'")
            with db_session(ctx.db_path) as conn:
                conn.execute(
                    "INSERT INTO lib_occupancy_events (seat_id, occupancy_state, recorded_at, source) VALUES (?, ?, datetime('now'), 'staff')",
                    (sid, state),
                )
                write_audit_log(conn, "library", user["id"], "LIB_DESK_OCCUPANCY", "Seat", sid, f"state={state}")
            send_json(handler, 200, {"seat_id": sid, "occupancy_state": state})
            return True

    except PermissionError as exc:
        send_json(handler, 403, {"error": str(exc)})
        return True
    except ValueError as exc:
        send_json(handler, 400, {"error": str(exc)})
        return True

    return False
