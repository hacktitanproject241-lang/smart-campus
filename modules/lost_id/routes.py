"""HTTP routes and page renderer for Project 1: Lost ID Card & Belongings Management."""

from __future__ import annotations

import os
import re
from http.server import BaseHTTPRequestHandler
from typing import Any

from shared.db_core import db_session
from shared.http_utils import read_json_body, read_request_body, send_bytes, send_json
from shared.security import parse_multipart_form
from templates.layout import render_page

from modules.lost_id.service import (
    admin_resolve_belonging_claim,
    admin_update_replacement,
    admin_verify_handover,
    claim_lost_report,
    get_admin_dashboard,
    mark_belonging_found,
    mark_lost_id_found,
    remove_belonging_claim,
    remove_belonging_report,
    remove_lost_id_report,
    remove_replacement_request,
    request_replacement,
    save_private_photo,
    security_verify_card,
    submit_belonging_claim,
    submit_belonging_report,
    submit_found_report,
    submit_lost_report,
)


def render_lost_id_page(user: dict[str, Any] | None) -> str:
    if not user:
        content = """
        <section class="card">
          <h1 style="margin-top:0;">Lost ID Card &amp; Belongings Management</h1>
          <p class="muted">
            Sign in with your college account to report a lost ID card, log a found card or item,
            track replacement requests, or access Security / Office Admin workflows.
          </p>
          <a href="/login?next=/lost-id" class="btn btn-primary">Sign In to Access Lost &amp; Found</a>
        </section>
        """
        return render_page(
            title="Lost ID & Belongings",
            active_nav="lost-id",
            content_html=content,
            user=None,
            show_back_nav=True,
            section_title="Lost ID Card & Belongings",
        )

    role = user["role"]
    is_admin = role == "admin"
    is_security = role in ("security", "admin")

    sec_tab = '<button class="tab-btn" data-tab="security">Security Verification</button>' if is_security else ""
    adm_tab = '<button class="tab-btn" data-tab="admin">Office Admin Dashboard</button>' if is_admin else ""

    content = f"""
    <section class="flex-between mb-2">
      <div>
        <h1 style="margin:0;">Lost ID Card &amp; Belongings</h1>
        <p class="muted" style="margin:0.2rem 0 0;">Report lost/found ID cards, browse found campus belongings, and track claims or replacements.</p>
      </div>
      <div id="myCardBadge"></div>
    </section>

    <div class="tabs" id="lostIdTabs">
      <button class="tab-btn active" data-tab="overview">My ID Card &amp; Cases</button>
      <button class="tab-btn" data-tab="report-lost">Report Lost ID</button>
      <button class="tab-btn" data-tab="report-found">Report Found ID</button>
      <button class="tab-btn" data-tab="belongings">Belongings Lost &amp; Found</button>
      {sec_tab}
      {adm_tab}
    </div>

    <!-- Tab: Overview -->
    <div id="tab-overview" class="tab-panel">
      <div class="grid-2">
        <div class="card">
          <h2 style="margin-top:0;">My ID Card Status</h2>
          <div id="myCardSummary" class="muted">Loading card details...</div>
          <div id="replacementFormWrap" class="mt-2" style="border-top:1px solid var(--border); padding-top:1rem;">
            <h3 style="margin:0 0 0.5rem; font-size:1rem;">Request Replacement Card</h3>
            <form id="replacementForm">
              <div class="form-group">
                <label for="repReason">Reason</label>
                <input id="repReason" type="text" value="Lost ID card" required />
              </div>
              <button type="submit" class="btn btn-secondary btn-sm">Request Replacement</button>
            </form>
          </div>
        </div>

        <div class="card">
          <h2 style="margin-top:0;">My Replacement Requests</h2>
          <div id="myReplacements" class="muted">Loading...</div>
        </div>
      </div>

      <div class="card mt-2">
        <h2 style="margin-top:0;">My Lost ID Reports</h2>
        <div id="myLostReports" class="muted">Loading...</div>
      </div>

      <div class="card mt-2">
        <h2 style="margin-top:0;">ID Cards I Reported Found</h2>
        <p class="muted" style="margin-top:0;">Privacy notice: Owner details are never disclosed to finders.</p>
        <div id="myFoundReports" class="muted">Loading...</div>
      </div>
    </div>

    <!-- Tab: Report Lost ID -->
    <div id="tab-report-lost" class="tab-panel hidden">
      <div class="card" style="max-width:680px;">
        <h2 style="margin-top:0;">Report Lost ID Card</h2>
        <div class="alert alert-warning">
          Submitting a lost report will immediately <strong>Block</strong> your ID card to prevent misuse and check for matching found reports.
        </div>
        <form id="lostIdForm">
          <div class="form-grid">
            <div class="form-group">
              <label for="lostDate">Date Lost</label>
              <input id="lostDate" type="date" required />
            </div>
            <div class="form-group">
              <label for="lostLocation">Location Last Seen</label>
              <input id="lostLocation" type="text" required placeholder="e.g., Main Library 2nd Floor" />
            </div>
            <div class="form-group full">
              <label for="lostNotes">Notes (lanyard, pouch, belongings attached)</label>
              <textarea id="lostNotes" rows="3" placeholder="Any helpful details..."></textarea>
            </div>
          </div>
          <button type="submit" class="btn btn-danger">Submit Lost Report &amp; Block Card</button>
        </form>
      </div>
    </div>

    <!-- Tab: Report Found ID -->
    <div id="tab-report-found" class="tab-panel hidden">
      <div class="card" style="max-width:680px;">
        <h2 style="margin-top:0;">Report a Found ID Card</h2>
        <p class="muted">Any logged-in student or staff member can log a found ID card. Uploaded photos are strictly visible to Office Admins only.</p>
        <form id="foundIdForm" enctype="multipart/form-data">
          <div class="form-grid">
            <div class="form-group">
              <label for="foundCardNumber">ID Card Number</label>
              <input id="foundCardNumber" type="text" required placeholder="e.g., STU-2026-103" />
            </div>
            <div class="form-group">
              <label for="foundLocation">Where Found</label>
              <input id="foundLocation" type="text" required placeholder="e.g., Cafeteria Table 4" />
            </div>
            <div class="form-group">
              <label for="foundHandIn">Hand-In Point</label>
              <input id="foundHandIn" type="text" required placeholder="e.g., Security Gate 1 / Student Affairs Desk" />
            </div>
            <div class="form-group">
              <label for="foundPhoto">Optional Photo (Admin-only, PNG/JPEG/WEBP, max 5MB)</label>
              <input id="foundPhoto" type="file" accept="image/png,image/jpeg,image/webp" />
            </div>
            <div class="form-group full">
              <label for="foundNotes">Notes</label>
              <textarea id="foundNotes" rows="2" placeholder="Condition or attached holder..."></textarea>
            </div>
          </div>
          <button type="submit" class="btn btn-primary">Submit Found ID Report</button>
        </form>
      </div>
    </div>

    <!-- Tab: Belongings -->
    <div id="tab-belongings" class="tab-panel hidden">
      <div class="grid-2">
        <div class="card">
          <h2 style="margin-top:0;">Report Lost or Found Belonging</h2>
          <form id="belongingForm">
            <div class="form-grid">
              <div class="form-group">
                <label for="belType">Report Type</label>
                <select id="belType" required>
                  <option value="lost">Lost Item</option>
                  <option value="found">Found Item</option>
                </select>
              </div>
              <div class="form-group">
                <label for="belCategory">Category</label>
                <select id="belCategory">
                  <option>Electronics</option>
                  <option>Wallet &amp; Keys</option>
                  <option>Books &amp; Notes</option>
                  <option>Accessories</option>
                  <option>Bags &amp; Apparel</option>
                  <option>Other</option>
                </select>
              </div>
              <div class="form-group">
                <label for="belTitle">Item Name</label>
                <input id="belTitle" type="text" required placeholder="e.g., Casio Scientific Calculator" />
              </div>
              <div class="form-group">
                <label for="belDate">Date</label>
                <input id="belDate" type="date" required />
              </div>
              <div class="form-group">
                <label for="belLocation">Location</label>
                <input id="belLocation" type="text" required placeholder="e.g., Lecture Hall B-204" />
              </div>
              <div class="form-group">
                <label for="belHandIn">Hand-In Point (if found)</label>
                <input id="belHandIn" type="text" placeholder="e.g., Block B Reception" />
              </div>
              <div class="form-group full">
                <label for="belDesc">Description</label>
                <textarea id="belDesc" rows="2" placeholder="Color, brand, distinguishing marks..."></textarea>
              </div>
            </div>
            <button type="submit" class="btn btn-primary btn-sm">Submit Belonging Report</button>
          </form>
        </div>

        <div class="card">
          <h2 style="margin-top:0;">My Submitted Belonging Claims</h2>
          <div id="myBelongingClaims" class="muted">Loading...</div>
        </div>
      </div>

      <div class="card mt-2">
        <h2 style="margin-top:0;">Found Item Listings (Click Claim to Verify Ownership)</h2>
        <div id="foundBelongingsList" class="muted">Loading...</div>
      </div>

      <div class="card mt-2">
        <h2 style="margin-top:0;">Active Lost Belonging Reports</h2>
        <div id="lostBelongingsList" class="muted">Loading...</div>
      </div>
    </div>

    <!-- Tab: Security Verification -->
    <div id="tab-security" class="tab-panel hidden">
      <div class="card" style="max-width:560px;">
        <h2 style="margin-top:0;">Gate Security Card Verification</h2>
        <p class="muted">Enter an ID card number to check strictly whether it is <strong>Valid</strong> or <strong>Blocked</strong>. Owner details are hidden for privacy.</p>
        <form id="securityVerifyForm" class="flex-between">
          <input id="secCardInput" type="text" required placeholder="Enter card number (e.g. STU-2026-103)" style="flex:1;" />
          <button type="submit" class="btn btn-primary">Verify Card</button>
        </form>
        <div id="secVerifyResult" class="mt-2"></div>
      </div>
    </div>

    <!-- Tab: Admin Dashboard -->
    <div id="tab-admin" class="tab-panel hidden">
      <div id="adminMetricsGrid" class="grid-4 mb-2"></div>
      <div class="grid-2 mb-2">
        <div class="card">
          <h3 style="margin-top:0;">Common Loss Locations</h3>
          <div id="adminTopLocations" class="muted">Loading...</div>
        </div>
        <div class="card">
          <h3 style="margin-top:0;">Found ID Card Reports (Admin Photo Access)</h3>
          <div id="adminFoundCases" class="muted">Loading...</div>
        </div>
      </div>
      <div class="card mb-2">
        <h3 style="margin-top:0;">Lost ID Cases &amp; Handover Verification</h3>
        <div id="adminLostCases" class="muted">Loading...</div>
      </div>
      <div class="card mb-2">
        <h3 style="margin-top:0;">Replacement Requests Workflow</h3>
        <div id="adminReplacements" class="muted">Loading...</div>
      </div>
      <div class="card mb-2">
        <h3 style="margin-top:0;">Belongings Claim Verifications</h3>
        <div id="adminBelongingClaims" class="muted">Loading...</div>
      </div>
      <div class="card mb-2">
        <h3 style="margin-top:0;">Belongings Reports Management (Mark Found / Remove)</h3>
        <div id="adminBelongingReports" class="muted">Loading...</div>
      </div>
      <div class="card">
        <h3 style="margin-top:0;">Audit Log</h3>
        <div id="adminAuditLogs" class="muted">Loading...</div>
      </div>
    </div>
    """

    return render_page(
        title="Lost ID Card & Belongings",
        active_nav="lost-id",
        content_html=content,
        user=user,
        page_scripts=["/static/js/lost_id.js"],
        show_back_nav=True,
        section_title="Lost ID Card & Belongings",
    )


def handle_lost_id_api(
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
        if method == "GET" and path == "/api/lost-id/me":
            with db_session(ctx.db_path) as conn:
                card = conn.execute(
                    "SELECT id, card_number, status, issued_at FROM id_cards WHERE user_id = ?",
                    (user["id"],),
                ).fetchone()
                lost_reports = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT lr.id, c.card_number, lr.lost_at, lr.location, lr.notes, lr.status, lr.created_at
                        FROM lost_reports lr JOIN id_cards c ON c.id = lr.card_id
                        WHERE lr.reporter_id = ? ORDER BY lr.id DESC
                        """,
                        (user["id"],),
                    ).fetchall()
                ]
                # Finder view NEVER exposes owner personal fields
                found_reports = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT id, card_number, location, hand_in_point, status, created_at
                        FROM found_reports WHERE finder_id = ? ORDER BY id DESC
                        """,
                        (user["id"],),
                    ).fetchall()
                ]
                replacements = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT r.id, c.card_number, r.reason, r.stage, r.fee_paid, r.created_at, r.updated_at
                        FROM replacements r JOIN id_cards c ON c.id = r.card_id
                        WHERE r.requester_id = ? ORDER BY r.id DESC
                        """,
                        (user["id"],),
                    ).fetchall()
                ]
            send_json(
                handler,
                200,
                {
                    "card": dict(card) if card else None,
                    "lost_reports": lost_reports,
                    "found_reports": found_reports,
                    "replacements": replacements,
                },
            )
            return True

        if method == "POST" and path == "/api/lost-id/lost":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                report = submit_lost_report(
                    conn,
                    user,
                    str(body.get("lost_at", "")),
                    str(body.get("location", "")),
                    str(body.get("notes", "")),
                )
            send_json(handler, 201, {"report": report})
            return True

        if method == "POST" and path == "/api/lost-id/found":
            ctype = handler.headers.get("Content-Type", "")
            if "multipart/form-data" in ctype.lower():
                raw = read_request_body(handler, max_bytes=6 * 1024 * 1024)
                fields, files = parse_multipart_form(ctype, raw)
                photo_key = save_private_photo(ctx.storage_dir, files.get("photo"))
                card_number = fields.get("card_number", "")
                location = fields.get("location", "")
                hand_in_point = fields.get("hand_in_point", "")
                notes = fields.get("notes", "")
            else:
                body = read_json_body(handler)
                photo_key = None
                card_number = str(body.get("card_number", ""))
                location = str(body.get("location", ""))
                hand_in_point = str(body.get("hand_in_point", ""))
                notes = str(body.get("notes", ""))

            with db_session(ctx.db_path) as conn:
                report = submit_found_report(conn, user, card_number, location, hand_in_point, notes, photo_key)
            send_json(handler, 201, {"report": report})
            return True

        m_photo = re.fullmatch(r"/api/lost-id/found/(\d+)/photo", path)
        if method == "GET" and m_photo:
            if user["role"] != "admin":
                send_json(handler, 403, {"error": "Found-card photos are restricted to office admins"})
                return True
            fid = int(m_photo.group(1))
            with db_session(ctx.db_path) as conn:
                row = conn.execute("SELECT photo_key FROM found_reports WHERE id = ?", (fid,)).fetchone()
            if not row or not row["photo_key"]:
                send_json(handler, 404, {"error": "Photo not found"})
                return True
            safe_key = os.path.basename(row["photo_key"])
            file_path = os.path.join(ctx.storage_dir, "lost_id", safe_key)
            if not os.path.isfile(file_path):
                send_json(handler, 404, {"error": "Photo file missing"})
                return True
            ext = safe_key.rsplit(".", 1)[-1].lower()
            mime = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}.get(ext, "application/octet-stream")
            with open(file_path, "rb") as f:
                data = f.read()
            send_bytes(handler, 200, data, mime, download_filename=safe_key)
            return True

        m_claim = re.fullmatch(r"/api/lost-id/lost/(\d+)/claim", path)
        if method == "POST" and m_claim:
            rid = int(m_claim.group(1))
            with db_session(ctx.db_path) as conn:
                updated = claim_lost_report(conn, user, rid)
            send_json(handler, 200, {"report": updated})
            return True

        m_lost_found = re.fullmatch(r"/api/lost-id/lost/(\d+)/mark-found", path)
        if method == "POST" and m_lost_found:
            rid = int(m_lost_found.group(1))
            with db_session(ctx.db_path) as conn:
                res = mark_lost_id_found(conn, user, rid)
            send_json(handler, 200, res)
            return True

        m_lost_del = re.fullmatch(r"/api/lost-id/lost/(\d+)(?:/remove)?", path)
        if ((method == "DELETE" and not path.endswith("/remove")) or (method == "POST" and path.endswith("/remove"))) and m_lost_del:
            rid = int(m_lost_del.group(1))
            with db_session(ctx.db_path) as conn:
                res = remove_lost_id_report(conn, user, rid)
            send_json(handler, 200, res)
            return True

        m_verify_handover = re.fullmatch(r"/api/lost-id/admin/lost/(\d+)/verify-handover", path)
        if method == "POST" and m_verify_handover:
            rid = int(m_verify_handover.group(1))
            with db_session(ctx.db_path) as conn:
                res = admin_verify_handover(conn, user, rid)
            send_json(handler, 200, res)
            return True

        if method == "POST" and path == "/api/lost-id/replacements":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                rep = request_replacement(conn, user, str(body.get("reason", "Lost ID card")))
            send_json(handler, 201, {"replacement": rep})
            return True

        m_rep_del = re.fullmatch(r"/api/lost-id/replacements/(\d+)(?:/remove)?", path)
        if ((method == "DELETE" and not path.endswith("/remove")) or (method == "POST" and path.endswith("/remove"))) and m_rep_del:
            rep_id = int(m_rep_del.group(1))
            with db_session(ctx.db_path) as conn:
                res = remove_replacement_request(conn, user, rep_id)
            send_json(handler, 200, res)
            return True

        m_rep = re.fullmatch(r"/api/lost-id/admin/replacements/(\d+)", path)
        if method in ("PATCH", "POST") and m_rep:
            rep_id = int(m_rep.group(1))
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                rep = admin_update_replacement(
                    conn,
                    user,
                    rep_id,
                    new_stage=body.get("stage"),
                    fee_paid=body.get("fee_paid"),
                )
            send_json(handler, 200, {"replacement": rep})
            return True

        if method == "GET" and path == "/api/lost-id/security/verify":
            card_num = query.get("cardNumber", [""])[0]
            with db_session(ctx.db_path) as conn:
                res = security_verify_card(conn, user, card_num)
            send_json(handler, 200, res)
            return True

        if method == "GET" and path == "/api/lost-id/belongings":
            with db_session(ctx.db_path) as conn:
                # Public campus listing omits reporter identity for privacy, only returning boolean is_mine
                found_items = [
                    {
                        "id": r["id"],
                        "item_title": r["item_title"],
                        "category": r["category"],
                        "event_date": r["event_date"],
                        "location": r["location"],
                        "hand_in_point": r["hand_in_point"],
                        "description": r["description"],
                        "status": r["status"],
                        "created_at": r["created_at"],
                        "is_mine": r["reporter_id"] == user["id"],
                    }
                    for r in conn.execute(
                        """
                        SELECT id, reporter_id, item_title, category, event_date, location, hand_in_point, description, status, created_at
                        FROM belongings_reports WHERE report_type = 'found' ORDER BY id DESC
                        """
                    ).fetchall()
                ]
                lost_items = [
                    {
                        "id": r["id"],
                        "item_title": r["item_title"],
                        "category": r["category"],
                        "event_date": r["event_date"],
                        "location": r["location"],
                        "description": r["description"],
                        "status": r["status"],
                        "created_at": r["created_at"],
                        "is_mine": r["reporter_id"] == user["id"],
                    }
                    for r in conn.execute(
                        """
                        SELECT id, reporter_id, item_title, category, event_date, location, description, status, created_at
                        FROM belongings_reports WHERE report_type = 'lost' ORDER BY id DESC
                        """
                    ).fetchall()
                ]
                my_claims = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT bc.id, bc.belonging_id, br.item_title, bc.proof_notes, bc.status, bc.admin_notes, bc.created_at
                        FROM belongings_claims bc
                        JOIN belongings_reports br ON br.id = bc.belonging_id
                        WHERE bc.claimant_id = ? ORDER BY bc.id DESC
                        """,
                        (user["id"],),
                    ).fetchall()
                ]
            send_json(handler, 200, {"found_items": found_items, "lost_items": lost_items, "my_claims": my_claims})
            return True

        if method == "POST" and path == "/api/lost-id/belongings":
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                item = submit_belonging_report(
                    conn,
                    user,
                    str(body.get("report_type", "")),
                    str(body.get("item_title", "")),
                    str(body.get("category", "Other")),
                    str(body.get("event_date", "")),
                    str(body.get("location", "")),
                    str(body.get("hand_in_point", "")),
                    str(body.get("description", "")),
                )
            send_json(handler, 201, {"item": item})
            return True

        m_bel_claim = re.fullmatch(r"/api/lost-id/belongings/(\d+)/claim", path)
        if method == "POST" and m_bel_claim:
            bid = int(m_bel_claim.group(1))
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                claim = submit_belonging_claim(conn, user, bid, str(body.get("proof_notes", "")))
            send_json(handler, 201, {"claim": claim})
            return True

        m_bel_found = re.fullmatch(r"/api/lost-id/belongings/(\d+)/mark-found", path)
        if method == "POST" and m_bel_found:
            bid = int(m_bel_found.group(1))
            with db_session(ctx.db_path) as conn:
                item = mark_belonging_found(conn, user, bid)
            send_json(handler, 200, {"item": item})
            return True

        m_bel_del = re.fullmatch(r"/api/lost-id/belongings/(\d+)(?:/remove)?", path)
        if ((method == "DELETE" and not path.endswith("/remove")) or (method == "POST" and path.endswith("/remove"))) and m_bel_del:
            bid = int(m_bel_del.group(1))
            with db_session(ctx.db_path) as conn:
                res = remove_belonging_report(conn, user, bid)
            send_json(handler, 200, res)
            return True

        m_claim_del = re.fullmatch(r"/api/lost-id/belongings/claims/(\d+)(?:/remove)?", path)
        if ((method == "DELETE" and not path.endswith("/remove")) or (method == "POST" and path.endswith("/remove"))) and m_claim_del:
            cid = int(m_claim_del.group(1))
            with db_session(ctx.db_path) as conn:
                res = remove_belonging_claim(conn, user, cid)
            send_json(handler, 200, res)
            return True

        m_bel_resolve = re.fullmatch(r"/api/lost-id/admin/claims/(\d+)/resolve", path)
        if method == "POST" and m_bel_resolve:
            cid = int(m_bel_resolve.group(1))
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                claim = admin_resolve_belonging_claim(
                    conn, user, cid, str(body.get("decision", "")), str(body.get("admin_notes", ""))
                )
            send_json(handler, 200, {"claim": claim})
            return True

        if method == "GET" and path == "/api/lost-id/admin/dashboard":
            with db_session(ctx.db_path) as conn:
                dash = get_admin_dashboard(conn, user)
            send_json(handler, 200, dash)
            return True

    except PermissionError as exc:
        send_json(handler, 403, {"error": str(exc)})
        return True
    except ValueError as exc:
        send_json(handler, 400, {"error": str(exc)})
        return True

    return False
