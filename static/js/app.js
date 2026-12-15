/* Shared Smart Campus frontend utilities */
window.SmartCampus = (() => {
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  let toastTimer = null;
  function showToast(msg, type = "info") {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.className = "toast " + (type === "error" ? "error" : type === "success" ? "success" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 4200);
  }

  async function api(url, options = {}) {
    const opts = { credentials: "same-origin", ...options };
    if (opts.body && typeof opts.body === "object" && !(opts.body instanceof FormData)) {
      opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(url, opts);
    let data = {};
    const ct = res.headers.get("Content-Type") || "";
    if (ct.includes("application/json")) {
      data = await res.json();
    } else {
      data = { message: await res.text() };
    }
    if (!res.ok) {
      const err = new Error(data.error || data.message || `Request failed (${res.status})`);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function badgeClass(status) {
    const s = String(status || "").toLowerCase();
    if (["active", "valid", "available", "closed", "collected", "resolved", "checked_in"].includes(s)) return "badge-success";
    if (["blocked", "out_of_service", "expired", "cancelled", "rejected"].includes(s)) return "badge-danger";
    if (["open", "unmatched", "requested", "new", "reserved", "pending"].includes(s)) return "badge-warning";
    if (["matched", "approved", "printed", "claimed", "acknowledged", "under_review", "referred", "handedover"].includes(s)) return "badge-info";
    return "badge-neutral";
  }

  async function loadNotifications() {
    const toggleBtn = document.getElementById("notifToggleBtn");
    const countEl = document.getElementById("notifCount");
    const listEl = document.getElementById("notifList");
    if (!toggleBtn || !countEl || !listEl) return;

    try {
      const data = await api("/api/notifications");
      const items = data.notifications || [];
      const unread = items.filter((n) => !n.read).length;
      if (unread > 0) {
        countEl.textContent = String(unread);
        countEl.classList.remove("hidden");
      } else {
        countEl.classList.add("hidden");
      }
      if (items.length === 0) {
        listEl.innerHTML = '<div class="muted">No notifications yet.</div>';
      } else {
        listEl.innerHTML = items
          .map(
            (n) => `
          <div style="padding:0.5rem 0; border-bottom:1px solid var(--border); ${n.read ? "opacity:0.7;" : "font-weight:600;"}">
            <div style="font-size:0.75rem; color:var(--primary); text-transform:uppercase;">${esc(n.module)}</div>
            <div style="font-size:0.86rem;">${esc(n.message)}</div>
            <div class="muted" style="font-size:0.72rem;">${esc(n.created_at)}</div>
          </div>`
          )
          .join("");
      }
    } catch {
      // Ignore when unauthenticated
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const navToggle = document.getElementById("navToggleBtn");
    const navLinks = document.getElementById("mainNavLinks");
    if (navToggle && navLinks) {
      navToggle.addEventListener("click", () => navLinks.classList.toggle("open"));
    }

    const logoutBtn = document.getElementById("logoutBtn");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", async () => {
        try {
          await api("/api/auth/logout", { method: "POST" });
          window.location.href = "/";
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    }

    const notifToggle = document.getElementById("notifToggleBtn");
    const notifDropdown = document.getElementById("notifDropdown");
    if (notifToggle && notifDropdown) {
      notifToggle.addEventListener("click", (e) => {
        e.stopPropagation();
        notifDropdown.classList.toggle("hidden");
        loadNotifications();
      });
      document.addEventListener("click", (e) => {
        if (!notifDropdown.contains(e.target) && e.target !== notifToggle) {
          notifDropdown.classList.add("hidden");
        }
      });
      loadNotifications();
    }

    const markReadBtn = document.getElementById("markReadBtn");
    if (markReadBtn) {
      markReadBtn.addEventListener("click", async () => {
        try {
          await api("/api/notifications/read-all", { method: "POST" });
          loadNotifications();
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    }

    const loginForm = document.getElementById("loginForm");
    if (loginForm) {
      loginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const errBox = document.getElementById("loginError");
        errBox.classList.add("hidden");
        const email = document.getElementById("loginEmail").value.trim();
        const password = document.getElementById("loginPassword").value;
        try {
          await api("/api/auth/login", { method: "POST", body: { email, password } });
          const next = loginForm.dataset.next || "/";
          window.location.href = next.startsWith("/") ? next : "/";
        } catch (err) {
          errBox.textContent = err.message;
          errBox.classList.remove("hidden");
        }
      });

      document.querySelectorAll(".demo-fill-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          document.getElementById("loginEmail").value = btn.dataset.email;
          document.getElementById("loginPassword").value = btn.dataset.password;
          loginForm.requestSubmit();
        });
      });
    }
  });

  return { esc, showToast, api, badgeClass, loadNotifications };
})();
