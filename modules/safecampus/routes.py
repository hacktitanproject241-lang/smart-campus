"""HTTP routes and page renderer for Project 2: SafeCampus."""

from __future__ import annotations

import os
import re
from http.server import BaseHTTPRequestHandler
from typing import Any

from shared.db_core import db_session, write_audit_log
from shared.http_utils import read_json_body, read_request_body, send_bytes, send_json
from shared.security import parse_multipart_form
from templates.layout import render_page

from modules.safecampus.service import (
    SC_CATEGORIES,
    add_case_update,
    assign_case_to_officer,
    get_staff_dashboard,
    list_my_reports,
    save_private_evidence,
    submit_report,
    track_report,
    _can_access_report,
)


def render_safecampus_page(user: dict[str, Any] | None) -> str:
    is_case_staff = bool(user and user["role"] in ("support_officer", "committee_admin"))
    is_sysadmin = bool(user and user["role"] == "system_admin")

    staff_tab = '<button class="tab-btn" data-tab="staff">Committee &amp; Officer Dashboard</button>' if is_case_staff else ""
    sysadmin_notice = (
        '<div class="alert alert-info"><strong>Least-Privilege Notice:</strong> You are signed in as <code>system_admin</code>. '
        "Per SafeCampus safeguarding policy, technical administrators cannot access incident report contents or evidence.</div>"
        if is_sysadmin
        else ""
    )

    cat_options = "".join(f'<option value="{c}">{c}</option>' for c in SC_CATEGORIES)

    content = f"""
    <section class="flex-between mb-2">
      <div>
        <h1 style="margin:0;">SafeCampus — Ragging &amp; Harassment Reporting &amp; Support</h1>
        <p class="muted" style="margin:0.2rem 0 0;">Speak up. Find support. Build a safer campus. Supports identified, confidential, and anonymous reporting.</p>
      </div>
      <span class="badge badge-safe">Confidential &amp; Role-Isolated</span>
    </section>

    <div class="alert alert-danger">
      <strong>Not an Emergency Response Service:</strong> If you or someone else is in immediate physical danger,
      call local emergency services (<strong>112</strong>) or Campus Security immediately. SafeCampus complements—and never replaces—urgent emergency or statutory reporting.
    </div>

    {sysadmin_notice}

    <div class="tabs" id="scTabs">
      <button class="tab-btn active" data-tab="report">Submit a Report</button>
      <button class="tab-btn" data-tab="track">Track Status</button>
      <button class="tab-btn" data-tab="help">Help &amp; Emergency Contacts</button>
      <button class="tab-btn" data-tab="awareness">Awareness &amp; Prevention</button>
      {staff_tab}
    </div>

    <!-- Tab: Submit Report -->
    <div id="tab-report" class="tab-panel">
      <div class="grid-2">
        <div class="card">
          <h2 style="margin-top:0;">Submit Confidential / Anonymous Report</h2>
          <div class="alert alert-info">
            <strong>Before You Submit (Privacy &amp; Limits of Anonymity):</strong>
            <ul style="margin:0.35rem 0 0; padding-left:1.15rem;">
              <li>Only authorised <strong>Committee Administrators</strong> and assigned <strong>Support Officers</strong> can view case details. IT System Administrators are blocked from reading reports.</li>
              <li><strong>Limits of anonymity:</strong> Specific dates, locations, or descriptions may indirectly identify someone, and urgent safety risks or statutory investigations may require formal follow-up.</li>
            </ul>
          </div>

          <form id="scReportForm" enctype="multipart/form-data">
            <div class="form-grid">
              <div class="form-group">
                <label for="scCategory">Incident Category</label>
                <select id="scCategory" required>{cat_options}</select>
              </div>
              <div class="form-group">
                <label for="scReporterType">You Are Reporting As</label>
                <select id="scReporterType" required>
                  <option value="Affected Person">Affected Person</option>
                  <option value="Witness">Witness (Reporting for someone else)</option>
                </select>
              </div>
              <div class="form-group">
                <label for="scDate">Incident Date (optional / approximate)</label>
                <input id="scDate" type="date" />
              </div>
              <div class="form-group">
                <label for="scLocation">Approximate Location</label>
                <input id="scLocation" type="text" required placeholder="e.g., Hostel Block B / Main Canteen" />
              </div>
              <div class="form-group">
                <label for="scIdentityMode">Identity &amp; Privacy Mode</label>
                <select id="scIdentityMode" required>
                  <option value="confidential">Confidential (hidden from ordinary officer view)</option>
                  <option value="anonymous">Anonymous (do not link my account)</option>
                  <option value="identified">Identified (share my name with assigned officer)</option>
                </select>
              </div>
              <div class="form-group">
                <label for="scSafeContact">Safe Contact Method / Callback Request (optional)</label>
                <input id="scSafeContact" type="text" placeholder="e.g., Callback after 5 PM / Portal updates only" />
              </div>
              <div class="form-group full">
                <label for="scDescription">Incident Description</label>
                <textarea id="scDescription" rows="4" required placeholder="Describe what happened, frequency, and any immediate safety concerns..."></textarea>
              </div>
              <div class="form-group full">
                <label for="scEvidence">Supporting Evidence (optional — private storage, max 10MB: PNG/JPG/PDF/MP4/MP3/TXT)</label>
                <input id="scEvidence" type="file" />
              </div>
              <div class="form-group full">
                <label style="display:flex; align-items:center; gap:0.5rem; font-weight:500;">
                  <input id="scInvolvesStaff" type="checkbox" style="width:auto;" />
                  Report involves a staff/faculty member (flags for Committee Chair escalation)
                </label>
              </div>
            </div>
            <button type="submit" class="btn btn-safe">Submit SafeCampus Report</button>
          </form>
        </div>

        <div class="card">
          <h2 style="margin-top:0;">Submission Receipt &amp; Reference Code</h2>
          <div id="scReceiptBox" class="muted">
            After submitting a report, your unique <strong>Reference Code</strong> and one-time <strong>Access Passcode</strong> will appear here.
            Save both to track status updates privately without exposing your identity.
          </div>
          <hr style="border:none; border-top:1px solid var(--border); margin:1.25rem 0;" />
          <h3 style="margin-top:0;">My Submitted Reports (Identified / Confidential)</h3>
          <div id="scMyReports" class="muted">{"Sign in to view identified/confidential reports linked to your account." if not user else "Loading..."}</div>
        </div>
      </div>
    </div>

    <!-- Tab: Track Status -->
    <div id="tab-track" class="tab-panel hidden">
      <div class="card" style="max-width:680px;">
        <h2 style="margin-top:0;">Track Complaint Status</h2>
        <p class="muted">Enter your Reference Code and Access Passcode (for demo testing, try <code>SC-DEMO1001</code> with passcode <code>DEMO26</code>).</p>
        <form id="scTrackForm" class="form-grid">
          <div class="form-group">
            <label for="trackRef">Reference Code</label>
            <input id="trackRef" type="text" required placeholder="SC-XXXXXXXX" />
          </div>
          <div class="form-group">
            <label for="trackPin">Access Passcode</label>
            <input id="trackPin" type="text" required placeholder="6-character passcode" />
          </div>
          <div class="form-group full">
            <button type="submit" class="btn btn-safe">Check Status</button>
          </div>
        </form>
        <div id="scTrackResult" class="mt-2"></div>
      </div>
    </div>

    <!-- Tab: Help & Emergency -->
    <div id="tab-help" class="tab-panel hidden">
      <div class="card">
        <h2 style="margin-top:0;">Verified College &amp; External Support Contacts</h2>
        <p class="muted">Prototype directory — colleges should verify official phone numbers and emails prior to live deployment.</p>
        <div id="scContactsList" class="muted">Loading contacts...</div>
      </div>
    </div>

    <!-- Tab: Awareness -->
    <div id="tab-awareness" class="tab-panel hidden">
      <div class="grid-2">
        <div class="card">
          <h2 style="margin-top:0;">What Constitutes Ragging &amp; Harassment?</h2>
          <p class="muted">Ragging includes any disorderly conduct—verbal, physical, psychological, or digital—that causes embarrassment, fear, intimidation, or harm to a student, especially newcomers.</p>
          <ul class="feature-list">
            <li>Forced errands, humiliation, threats, or hostel intimidation</li>
            <li>Bullying, cyber-harassment, or non-consensual sharing of images</li>
            <li>Sexual harassment, unwelcome advances, or discriminatory remarks</li>
          </ul>
          <h3>How to Preserve Evidence Safely</h3>
          <ul class="feature-list">
            <li>Take timestamped screenshots of messages or call logs; back them up safely.</li>
            <li>Write down dates, times, locations, and any witnesses while details are fresh.</li>
            <li>Seek medical attention and keep documentation if physical harm occurred.</li>
          </ul>
        </div>
        <div class="card">
          <h2 style="margin-top:0;">Seeking Help &amp; FAQs</h2>
          <p><strong>Can a friend or witness report an incident?</strong><br>
          <span class="muted">Yes. Choose "Witness" in the report form to alert support staff on someone's behalf.</span></p>
          <p><strong>Will an alleged offender be notified automatically?</strong><br>
          <span class="muted">No. SafeCampus never sends automated alerts to alleged offenders or students, and never uses AI to judge truth or guilt.</span></p>
          <p><strong>What happens after I submit?</strong><br>
          <span class="muted">An authorised Committee Administrator acknowledges the report and assigns a trained Support Officer or Committee member following college procedure.</span></p>
        </div>
      </div>
    </div>

    <!-- Tab: Staff Dashboard -->
    <div id="tab-staff" class="tab-panel hidden">
      <div id="scStaffStats" class="grid-4 mb-2"></div>
      <div class="card mb-2">
        <h3 style="margin-top:0;">Assigned / Permitted Case Queue</h3>
        <p class="muted">Reports are scoped by strict role permissions. Small-group category stats (&lt;5) are suppressed to prevent indirect identification.</p>
        <div id="scStaffCases" class="muted">Loading...</div>
      </div>
      <div class="card mb-2" id="scCategoryStatsCard">
        <h3 style="margin-top:0;">Aggregated Category Summary (Privacy-Preserving)</h3>
        <div id="scCategoryStats" class="muted">Loading...</div>
      </div>
      <div class="card" id="scAuditCard">
        <h3 style="margin-top:0;">Metadata-Only Access &amp; Case Audit Log</h3>
        <div id="scAuditLogs" class="muted">Committee Administrators only.</div>
      </div>
    </div>
    """

    return render_page(
        title="SafeCampus",
        active_nav="safecampus",
        content_html=content,
        user=user,
        page_scripts=["/static/js/safecampus.js"],
        show_back_nav=True,
        section_title="SafeCampus — Ragging & Harassment Support",
    )


def handle_safecampus_api(
    method: str,
    path: str,
    query: dict[str, list[str]],
    handler: BaseHTTPRequestHandler,
    user: dict[str, Any] | None,
    ctx: Any,
) -> bool:
    try:
        if method == "GET" and path == "/api/safecampus/contacts":
            with db_session(ctx.db_path) as conn:
                rows = [dict(r) for r in conn.execute("SELECT * FROM sc_emergency_contacts ORDER BY is_external ASC, id ASC").fetchall()]
            send_json(handler, 200, {"contacts": rows})
            return True

        if method == "POST" and path == "/api/safecampus/reports":
            if not ctx.rate_limiter.allow(f"sc_submit:{handler.client_ip()}", max_requests=20, window_seconds=60):
                send_json(handler, 429, {"error": "Rate limit exceeded. Please wait before submitting another report."})
                return True
            ctype = handler.headers.get("Content-Type", "")
            if "multipart/form-data" in ctype.lower():
                raw = read_request_body(handler, max_bytes=11 * 1024 * 1024)
                fields, files = parse_multipart_form(ctype, raw)
                evidence = save_private_evidence(ctx.storage_dir, files.get("evidence"))
                category = fields.get("category", "")
                reporter_type = fields.get("reporter_type", "")
                incident_date = fields.get("incident_date", "")
                location_description = fields.get("location_description", "")
                incident_description = fields.get("incident_description", "")
                identity_mode = fields.get("identity_mode", "confidential")
                safe_contact_method = fields.get("safe_contact_method", "")
                involves_staff = fields.get("involves_staff", "").lower() in ("true", "1", "yes", "on")
            else:
                body = read_json_body(handler)
                evidence = None
                category = str(body.get("category", ""))
                reporter_type = str(body.get("reporter_type", ""))
                incident_date = str(body.get("incident_date", ""))
                location_description = str(body.get("location_description", ""))
                incident_description = str(body.get("incident_description", ""))
                identity_mode = str(body.get("identity_mode", "confidential"))
                safe_contact_method = str(body.get("safe_contact_method", ""))
                involves_staff = bool(body.get("involves_staff", False))

            with db_session(ctx.db_path) as conn:
                receipt = submit_report(
                    conn,
                    user,
                    category,
                    reporter_type,
                    incident_date,
                    location_description,
                    incident_description,
                    identity_mode,
                    safe_contact_method,
                    involves_staff,
                    evidence=evidence,
                )
            send_json(handler, 201, {"receipt": receipt})
            return True

        if method == "POST" and path == "/api/safecampus/track":
            if not ctx.rate_limiter.allow(f"sc_track:{handler.client_ip()}", max_requests=15, window_seconds=60):
                send_json(handler, 429, {"error": "Too many status lookup attempts. Please wait a minute."})
                return True
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                result = track_report(conn, str(body.get("reference_code", "")), str(body.get("access_pin", "")))
            send_json(handler, 200, {"report": result})
            return True

        if method == "GET" and path == "/api/safecampus/my-reports":
            if not user:
                send_json(handler, 401, {"error": "Authentication required"})
                return True
            with db_session(ctx.db_path) as conn:
                items = list_my_reports(conn, user)
            send_json(handler, 200, {"reports": items})
            return True

        if method == "GET" and path == "/api/safecampus/staff/dashboard":
            with db_session(ctx.db_path) as conn:
                dash = get_staff_dashboard(conn, user)
            send_json(handler, 200, dash)
            return True

        m_assign = re.fullmatch(r"/api/safecampus/staff/cases/(\d+)/assign", path)
        if method == "POST" and m_assign:
            rid = int(m_assign.group(1))
            body = read_json_body(handler)
            officer_id = int(body.get("officer_id", 0))
            with db_session(ctx.db_path) as conn:
                res = assign_case_to_officer(conn, user, rid, officer_id)
            send_json(handler, 200, res)
            return True

        m_update = re.fullmatch(r"/api/safecampus/staff/cases/(\d+)/updates", path)
        if method == "POST" and m_update:
            rid = int(m_update.group(1))
            body = read_json_body(handler)
            with db_session(ctx.db_path) as conn:
                upd = add_case_update(
                    conn,
                    user,
                    rid,
                    str(body.get("status", "")),
                    str(body.get("update_note", "")),
                    bool(body.get("is_visible_to_reporter", True)),
                )
            send_json(handler, 201, {"update": upd})
            return True

        m_ev = re.fullmatch(r"/api/safecampus/staff/cases/(\d+)/evidence/(\d+)", path)
        if method == "GET" and m_ev:
            rid = int(m_ev.group(1))
            eid = int(m_ev.group(2))
            with db_session(ctx.db_path) as conn:
                rep = _can_access_report(conn, user, rid)
                ev = conn.execute(
                    "SELECT * FROM sc_evidence_metadata WHERE id = ? AND report_id = ?",
                    (eid, rid),
                ).fetchone()
                if not ev:
                    send_json(handler, 404, {"error": "Evidence file not found"})
                    return True
                write_audit_log(
                    conn,
                    "safecampus",
                    user["id"],
                    "SC_EVIDENCE_ACCESSED",
                    "Evidence",
                    eid,
                    f"ref={rep['reference_code']}",
                )
            safe_key = os.path.basename(ev["private_storage_key"])
            file_path = os.path.join(ctx.storage_dir, "safecampus", safe_key)
            if not os.path.isfile(file_path):
                send_json(handler, 404, {"error": "Evidence file missing on disk"})
                return True
            with open(file_path, "rb") as f:
                data = f.read()
            send_bytes(handler, 200, data, ev["file_type"], download_filename=ev["original_filename"])
            return True

    except PermissionError as exc:
        send_json(handler, 403, {"error": str(exc)})
        return True
    except ValueError as exc:
        send_json(handler, 400, {"error": str(exc)})
        return True

    return False
