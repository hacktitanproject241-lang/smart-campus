"""Page templates for Smart Campus landing page, login, and module containers."""

from __future__ import annotations

import html
from typing import Any

from templates.layout import ICONS, render_page


def render_landing_page(user: dict[str, Any] | None, module_statuses: dict[str, str]) -> str:
    def status_badge(key: str) -> str:
        state = module_statuses.get(key, "under_development")
        if state == "ready":
            return '<span class="badge badge-success">Active &amp; Operational</span>'
        return '<span class="badge badge-warning">Under Development</span>'

    content = f"""
    <section class="hero">
      <div class="hero-eyebrow">Unified Campus Platform &middot; 100% Software Solution</div>
      <h1>SMART CAMPUS — College Digital Services</h1>
      <p>
        One unified college portal bringing together Lost ID Card &amp; Belongings recovery,
        confidential SafeCampus ragging &amp; harassment support, and real-time-style Smart Library
        seat reservations—built with strict role-based security and privacy boundaries.
      </p>
      <div class="hero-actions">
        <a href="#services" class="btn btn-primary">Explore Campus Services</a>
        <a href="/login" class="btn btn-ghost">Sign In / Switch Demo Role</a>
      </div>
    </section>

    <section id="services">
      <div class="flex-between mb-2">
        <div>
          <h2 style="margin:0;">Integrated Campus Services</h2>
          <p class="muted" style="margin:0.2rem 0 0;">Select a dedicated module below. Each service preserves strict role permissions and privacy.</p>
        </div>
      </div>

      <div class="grid-3">
        <!-- Project 1 -->
        <article class="card project-card">
          <div>
            <div class="flex-between">
              <span class="project-icon icon-lost">{ICONS["id_card"]}</span>
              {status_badge("lost_id")}
            </div>
            <h2>Lost ID Card &amp; Belongings</h2>
            <p>
              Report lost ID cards or campus belongings, log found items, trigger automatic card-number
              matching, manage replacements, and verify card validity at security gates.
            </p>
            <ul class="feature-list">
              <li>Instant ID card blocking on loss report</li>
              <li>Auto-match lost &amp; found cards + notifications</li>
              <li>Replacement workflow &amp; Security Valid/Blocked check</li>
              <li>Belongings listing &amp; admin-verified handover</li>
            </ul>
          </div>
          <a href="/lost-id" class="btn btn-primary">View Project &rarr;</a>
        </article>

        <!-- Project 2 -->
        <article class="card project-card">
          <div>
            <div class="flex-between">
              <span class="project-icon icon-safe">{ICONS["shield"]}</span>
              {status_badge("safecampus")}
            </div>
            <h2>SafeCampus</h2>
            <p>
              Confidential ragging, bullying, and harassment reporting portal with reference-code tracking,
              authorised committee routing, awareness guides, and verified emergency contacts.
            </p>
            <ul class="feature-list">
              <li>Identified, confidential, or anonymous reporting</li>
              <li>Unique complaint reference code &amp; status tracker</li>
              <li>Least-privilege committee &amp; support officer routing</li>
              <li>Verified Anti-Ragging, ICC &amp; counsellor contacts</li>
            </ul>
          </div>
          <a href="/safecampus" class="btn btn-safe">View Project &rarr;</a>
        </article>

        <!-- Project 3 -->
        <article class="card project-card">
          <div>
            <div class="flex-between">
              <span class="project-icon icon-lib">{ICONS["library"]}</span>
              {status_badge("library")}
            </div>
            <h2>Smart Library Seat Management</h2>
            <p>
              Interactive floor &amp; section seat map with slot-based reservations, conflict prevention,
              software desk/QR check-in, no-show expiry, and librarian operations dashboard.
            </p>
            <ul class="feature-list">
              <li>Live floor, section &amp; time-slot seat map</li>
              <li>Transactional double-booking prevention</li>
              <li>Software QR/desk check-in &amp; cancellation</li>
              <li>Librarian maintenance blocks &amp; usage analytics</li>
            </ul>
          </div>
          <a href="/library" class="btn btn-lib">View Project &rarr;</a>
        </article>
      </div>
    </section>
    """
    return render_page(
        title="Home",
        active_nav="home",
        content_html=content,
        user=user,
    )


def render_login_page(user: dict[str, Any] | None, next_url: str = "/") -> str:
    safe_next = html.escape(next_url or "/")
    demo_rows = [
        ("Student (Aarav Nair)", "aarav.student@college.edu", "Student123!", "student", "Card STU-2026-101"),
        ("Student (Meera Menon)", "meera.student@college.edu", "Student123!", "student", "Card STU-2026-102"),
        ("Student (Rohan Das)", "rohan.student@college.edu", "Student123!", "student", "Card STU-2026-103 (Blocked)"),
        ("Staff (Dr. Priya Iyer)", "priya.staff@college.edu", "Staff123!", "staff", "Card STF-2026-201"),
        ("Office Admin", "office.admin@college.edu", "Admin123!", "admin", "Lost & Found + Library Admin"),
        ("Gate Security", "gate.security@college.edu", "Security123!", "security", "Security Verification"),
        ("Support Officer", "officer.ananya@college.edu", "Officer123!", "support_officer", "SafeCampus Assigned Cases"),
        ("Committee Admin", "committee.chair@college.edu", "Committee123!", "committee_admin", "SafeCampus Committee"),
        ("Librarian", "librarian.vikram@college.edu", "Library123!", "librarian", "Smart Library Ops"),
        ("System Admin (IT)", "tech.sysadmin@college.edu", "SysAdmin123!", "system_admin", "IT only — blocked from SafeCampus cases"),
    ]
    demo_html = "".join(
        f"""
        <tr>
          <td><strong>{html.escape(label)}</strong><br><span class="muted">{html.escape(notes)}</span></td>
          <td><code>{html.escape(email)}</code></td>
          <td><span class="badge badge-neutral">{html.escape(role)}</span></td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm demo-fill-btn"
              data-email="{html.escape(email)}" data-password="{html.escape(pw)}">
              Use Account
            </button>
          </td>
        </tr>
        """
        for label, email, pw, role, notes in demo_rows
    )

    content = f"""
    <div class="grid-2">
      <section class="card">
        <h1 style="margin-top:0;">College Sign In</h1>
        <p class="muted">Sign in with your college email and password. Sessions are signed and role-enforced on the server.</p>
        <form id="loginForm" data-next="{safe_next}">
          <div class="form-group">
            <label for="loginEmail">College Email</label>
            <input id="loginEmail" name="email" type="email" required placeholder="name@college.edu" />
          </div>
          <div class="form-group">
            <label for="loginPassword">Password</label>
            <input id="loginPassword" name="password" type="password" required placeholder="Enter password" />
          </div>
          <div id="loginError" class="alert alert-danger hidden"></div>
          <button type="submit" class="btn btn-primary">Sign In</button>
        </form>
      </section>

      <section class="card">
        <h2 style="margin-top:0;">Seeded Demo Accounts (Fictional)</h2>
        <p class="muted">Click any account below to fill and sign in immediately for testing different roles.</p>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Account</th><th>Email</th><th>Role</th><th>Action</th></tr>
            </thead>
            <tbody>{demo_html}</tbody>
          </table>
        </div>
      </section>
    </div>
    """
    return render_page(
        title="Sign In",
        active_nav="",
        content_html=content,
        user=user,
        show_back_nav=True,
        section_title="College Sign In",
    )


def render_module_placeholder(
    title: str,
    active_nav: str,
    heading: str,
    description: str,
    user: dict[str, Any] | None,
) -> str:
    content = f"""
    <section class="card">
      <span class="badge badge-warning mb-2">Under Development</span>
      <h1 style="margin:0.5rem 0;">{html.escape(heading)}</h1>
      <p class="muted">{html.escape(description)}</p>
      <p class="muted">This module is scheduled in the sequential build order and will be activated once the preceding priority module is completed and verified.</p>
      <a href="/" class="btn btn-secondary mt-2">&larr; Return to Smart Campus Home</a>
    </section>
    """
    return render_page(
        title=title,
        active_nav=active_nav,
        content_html=content,
        user=user,
        show_back_nav=True,
        section_title=heading,
    )
