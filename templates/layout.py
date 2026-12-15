"""Shared HTML layout shell with consistent navbar, Home button, Back navigation, and footer."""

from __future__ import annotations

import html
from typing import Any


ICONS = {
    "campus": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>',
    "home": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>',
    "back": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m12 19-7-7 7-7"/><path d="M19 12H5"/></svg>',
    "id_card": '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="14" x="2" y="5" rx="2"/><circle cx="8" cy="12" r="2"/><path d="M14 10h4"/><path d="M14 14h4"/></svg>',
    "shield": '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "library": '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>',
    "bell": '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>',
    "menu": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="4" x2="20" y1="12" y2="12"/><line x1="4" x2="20" y1="6" y2="6"/><line x1="4" x2="20" y1="18" y2="18"/></svg>',
}


def render_page(
    title: str,
    active_nav: str,
    content_html: str,
    user: dict[str, Any] | None = None,
    page_scripts: list[str] | None = None,
    show_back_nav: bool = False,
    section_title: str = "",
) -> str:
    safe_title = html.escape(title)
    scripts = page_scripts or []
    script_tags = "\n".join(f'<script src="{html.escape(src)}" defer></script>' for src in scripts)

    if user:
        user_name = html.escape(str(user["name"]))
        user_role = html.escape(str(user["role"]))
        auth_html = f"""
        <div class="notif-wrapper">
          <button id="notifToggleBtn" class="btn btn-secondary btn-sm" type="button" aria-label="Notifications">
            {ICONS["bell"]}
            <span id="notifCount" class="badge badge-info hidden">0</span>
          </button>
          <div id="notifDropdown" class="notif-dropdown hidden">
            <div class="flex-between mb-2">
              <strong>Notifications</strong>
              <button id="markReadBtn" class="btn btn-secondary btn-sm" type="button">Mark all read</button>
            </div>
            <div id="notifList" class="muted">Loading...</div>
          </div>
        </div>
        <span class="badge badge-neutral" title="{user_name}">{user_name} ({user_role})</span>
        <button id="logoutBtn" class="btn btn-secondary btn-sm" type="button">Sign Out</button>
        """
    else:
        auth_html = '<a class="btn btn-primary btn-sm" href="/login">College Sign In</a>'

    back_bar = ""
    if show_back_nav:
        safe_section = html.escape(section_title)
        back_bar = f"""
        <div class="subnav-bar">
          <div class="breadcrumb-group">
            <a href="/" class="btn btn-secondary btn-sm">{ICONS["back"]} Back to Smart Campus</a>
            <a href="/" class="btn btn-secondary btn-sm">{ICONS["home"]} Home</a>
            <span class="muted">/ <strong>{safe_section}</strong></span>
          </div>
        </div>
        """

    def nav_cls(key: str) -> str:
        return "nav-link active" if active_nav == key else "nav-link"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title} — SMART CAMPUS</title>
  <link rel="stylesheet" href="/static/css/campus.css" />
  <script src="/static/js/app.js" defer></script>
  {script_tags}
</head>
<body>
  <header class="navbar">
    <div class="navbar-inner">
      <a href="/" class="brand">
        <span class="brand-mark">{ICONS["campus"]}</span>
        <span>
          SMART CAMPUS
          <span class="brand-sub">College Digital Services</span>
        </span>
      </a>

      <button id="navToggleBtn" class="nav-toggle" type="button" aria-label="Toggle menu">
        {ICONS["menu"]}
      </button>

      <nav id="mainNavLinks" class="nav-links" aria-label="Main navigation">
        <a href="/" class="{nav_cls('home')}">{ICONS["home"]} Home</a>
        <a href="/lost-id" class="{nav_cls('lost-id')}">Lost &amp; Found</a>
        <a href="/safecampus" class="{nav_cls('safecampus')}">SafeCampus</a>
        <a href="/library" class="{nav_cls('library')}">Smart Library</a>
      </nav>

      <div class="nav-actions">
        {auth_html}
      </div>
    </div>
  </header>

  <main class="container">
    {back_bar}
    {content_html}
  </main>

  <footer class="container" style="padding-top:0; color:var(--text-muted); font-size:0.82rem; border-top:1px solid var(--border);">
    <div class="flex-between" style="padding-top:1rem;">
      <span>SMART CAMPUS — College Digital Services (100% Software Prototype with Fictional Demo Data)</span>
      <span><a href="/" style="text-decoration:underline;">Portal Home</a> &middot; <a href="/login" style="text-decoration:underline;">Account Switcher</a></span>
    </div>
  </footer>

  <div id="toast" class="toast hidden" role="status" aria-live="polite"></div>
</body>
</html>
"""
