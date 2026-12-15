/* Frontend logic for Project 2: SafeCampus */
document.addEventListener("DOMContentLoaded", () => {
  const { esc, showToast, api, badgeClass } = window.SmartCampus;
  const tabsWrap = document.getElementById("scTabs");
  if (!tabsWrap) return;

  tabsWrap.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      tabsWrap.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.dataset.tab;
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      const panel = document.getElementById("tab-" + target);
      if (panel) panel.classList.remove("hidden");
      if (target === "help") loadContacts();
      if (target === "staff") loadStaffDashboard();
    });
  });

  async function loadMyReports() {
    const el = document.getElementById("scMyReports");
    if (!el) return;
    try {
      const data = await api("/api/safecampus/my-reports");
      const list = data.reports || [];
      if (!list.length) {
        el.innerHTML = '<div class="muted">No identified or confidential reports linked to your account.</div>';
        return;
      }
      el.innerHTML = `
        <div class="table-wrap"><table>
          <thead><tr><th>Reference</th><th>Category</th><th>Mode</th><th>Status</th></tr></thead>
          <tbody>
            ${list
              .map(
                (r) => `
              <tr>
                <td><code>${esc(r.reference_code)}</code></td>
                <td>${esc(r.category)}</td>
                <td>${esc(r.identity_mode)}</td>
                <td><span class="badge ${badgeClass(r.status)}">${esc(r.status)}</span></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table></div>`;
    } catch {
      // Unauthenticated user — leave default sign-in prompt
    }
  }

  document.getElementById("scReportForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const fd = new FormData();
      fd.append("category", document.getElementById("scCategory").value);
      fd.append("reporter_type", document.getElementById("scReporterType").value);
      fd.append("incident_date", document.getElementById("scDate").value);
      fd.append("location_description", document.getElementById("scLocation").value);
      fd.append("incident_description", document.getElementById("scDescription").value);
      fd.append("identity_mode", document.getElementById("scIdentityMode").value);
      fd.append("safe_contact_method", document.getElementById("scSafeContact").value);
      fd.append("involves_staff", document.getElementById("scInvolvesStaff").checked ? "true" : "false");
      const evInput = document.getElementById("scEvidence");
      if (evInput && evInput.files[0]) {
        fd.append("evidence", evInput.files[0]);
      }

      const res = await api("/api/safecampus/reports", { method: "POST", body: fd });
      const rec = res.receipt;
      document.getElementById("scReceiptBox").innerHTML = `
        <div class="alert alert-success">
          <strong>Report Submitted Successfully</strong>
          <div class="mt-1">Reference Code: <code style="font-size:1.05rem;">${esc(rec.reference_code)}</code></div>
          <div class="mt-1">Access Passcode (save now): <code style="font-size:1.05rem;">${esc(rec.access_pin)}</code></div>
          <div class="muted mt-1">Use both in the <strong>Track Status</strong> tab to view committee updates.</div>
        </div>`;
      showToast(`Report submitted: ${rec.reference_code}`, "success");
      e.target.reset();
      loadMyReports();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("scTrackForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = document.getElementById("scTrackResult");
    try {
      const res = await api("/api/safecampus/track", {
        method: "POST",
        body: {
          reference_code: document.getElementById("trackRef").value,
          access_pin: document.getElementById("trackPin").value,
        },
      });
      const rep = res.report;
      out.innerHTML = `
        <div class="card" style="background:var(--surface-muted);">
          <div class="flex-between">
            <strong><code>${esc(rep.reference_code)}</code> &mdash; ${esc(rep.category)}</strong>
            <span class="badge ${badgeClass(rep.status)}">${esc(rep.status)}</span>
          </div>
          <div class="muted mt-1">Identity Mode: ${esc(rep.identity_mode)} &middot; Last updated: ${esc(rep.updated_at)}</div>
          <h4 class="mt-2" style="margin-bottom:0.4rem;">Case Updates</h4>
          ${
            rep.updates.length
              ? `<ul>${rep.updates
                  .map(
                    (u) =>
                      `<li><strong>[${esc(u.status)}]</strong> ${esc(u.update_note)} <span class="muted">(${esc(u.created_at)})</span></li>`
                  )
                  .join("")}</ul>`
              : '<div class="muted">No updates yet.</div>'
          }
        </div>`;
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  });

  async function loadContacts() {
    const el = document.getElementById("scContactsList");
    try {
      const data = await api("/api/safecampus/contacts");
      el.innerHTML = `<div class="table-wrap"><table>
        <thead><tr><th>Support Body</th><th>Type</th><th>Phone</th><th>Email</th><th>Availability</th></tr></thead>
        <tbody>
          ${data.contacts
            .map(
              (c) => `
            <tr>
              <td><strong>${esc(c.title)}</strong><br><span class="muted">${esc(c.verified_note)}</span></td>
              <td><span class="badge ${c.is_external ? "badge-warning" : "badge-safe"}">${esc(c.body_type)}</span></td>
              <td><strong>${esc(c.phone)}</strong></td>
              <td>${esc(c.email)}</td>
              <td>${esc(c.availability)}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table></div>`;
    } catch (err) {
      el.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  async function loadStaffDashboard() {
    try {
      const d = await api("/api/safecampus/staff/dashboard");
      const st = d.stats;
      document.getElementById("scStaffStats").innerHTML = `
        <div class="stat-card"><div class="stat-label">Total Reports (Campus)</div><div class="stat-value">${st.total_reports}</div></div>
        <div class="stat-card"><div class="stat-label">Visible to My Role</div><div class="stat-value">${d.cases.length}</div></div>
        <div class="stat-card"><div class="stat-label">New / Unreviewed</div><div class="stat-value">${st.by_status["New"] || 0}</div></div>
        <div class="stat-card"><div class="stat-label">Resolved / Closed</div><div class="stat-value">${(st.by_status["Resolved"] || 0) + (st.by_status["Closed"] || 0)}</div></div>
      `;

      document.getElementById("scCategoryStats").innerHTML = !st.by_category.length
        ? '<div class="muted">No statistics yet.</div>'
        : `<ul>${st.by_category.map((c) => `<li><strong>${esc(c.category)}:</strong> ${esc(c.count)}</li>`).join("")}</ul>`;

      const casesEl = document.getElementById("scStaffCases");
      if (!d.cases.length) {
        casesEl.innerHTML = '<div class="muted">No cases currently assigned or visible to your role.</div>';
      } else {
        casesEl.innerHTML = d.cases
          .map(
            (c) => `
          <div class="card mb-2" style="background:var(--surface-muted);">
            <div class="flex-between">
              <div>
                <code>${esc(c.reference_code)}</code> &middot; <strong>${esc(c.category)}</strong>
                ${c.involves_staff ? '<span class="badge badge-danger">Involves Staff — Escalated</span>' : ""}
              </div>
              <span class="badge ${badgeClass(c.status)}">${esc(c.status)}</span>
            </div>
            <div class="muted mt-1">
              Reporter: <strong>${esc(c.reporter_display)}</strong> (${esc(c.reporter_type)}) &middot;
              Location: ${esc(c.location_description)} &middot;
              Date: ${esc(c.incident_date || "Not specified")}
            </div>
            <p style="margin:0.6rem 0;">${esc(c.incident_description)}</p>
            <div class="muted">Safe Contact: ${esc(c.safe_contact_method || "None provided")}</div>
            ${
              c.evidence.length
                ? `<div class="mt-1"><strong>Evidence:</strong> ${c.evidence
                    .map(
                      (ev) =>
                        `<a class="btn btn-secondary btn-sm" target="_blank" href="/api/safecampus/staff/cases/${c.id}/evidence/${ev.id}">${esc(ev.original_filename)}</a>`
                    )
                    .join(" ")}</div>`
                : ""
            }
            <div class="mt-1 muted">
              Assigned Officers: ${
                c.assignments.length
                  ? c.assignments.map((a) => esc(a.officer_name)).join(", ")
                  : "Unassigned"
              }
            </div>
            <div class="mt-2" style="display:flex; gap:0.5rem; flex-wrap:wrap; align-items:center;">
              ${
                d.officers.length
                  ? `<select class="sc-assign-select" data-id="${c.id}" style="width:auto;">
                      <option value="">Assign Support Officer...</option>
                      ${d.officers.map((o) => `<option value="${o.id}">${esc(o.name)}</option>`).join("")}
                    </select>
                    <button class="btn btn-secondary btn-sm sc-assign-btn" data-id="${c.id}">Assign</button>`
                  : ""
              }
              <select class="sc-status-select" data-id="${c.id}" style="width:auto;">
                ${["New", "Acknowledged", "Under Review", "Referred", "Resolved", "Closed"]
                  .map((s) => `<option value="${s}" ${c.status === s ? "selected" : ""}>${s}</option>`)
                  .join("")}
              </select>
              <input class="sc-note-input" data-id="${c.id}" type="text" placeholder="Action / follow-up note..." style="flex:1; min-width:200px;" />
              <label style="display:flex; align-items:center; gap:0.25rem; font-size:0.8rem; width:auto;">
                <input type="checkbox" class="sc-vis-check" data-id="${c.id}" checked style="width:auto;" /> Visible to reporter
              </label>
              <button class="btn btn-safe btn-sm sc-update-btn" data-id="${c.id}">Post Update</button>
            </div>
            ${
              c.updates.length
                ? `<ul class="mt-1 muted" style="font-size:0.82rem;">${c.updates
                    .map(
                      (u) =>
                        `<li>[${esc(u.status)}] ${esc(u.update_note)} &mdash; <em>${esc(u.author_name)}</em> (${u.is_visible_to_reporter ? "Reporter-visible" : "Internal only"})</li>`
                    )
                    .join("")}</ul>`
                : ""
            }
          </div>`
          )
          .join("");

        casesEl.querySelectorAll(".sc-assign-btn").forEach((btn) => {
          btn.addEventListener("click", async () => {
            const cid = btn.dataset.id;
            const sel = casesEl.querySelector(`.sc-assign-select[data-id="${cid}"]`);
            if (!sel || !sel.value) return;
            try {
              await api(`/api/safecampus/staff/cases/${cid}/assign`, {
                method: "POST",
                body: { officer_id: Number(sel.value) },
              });
              showToast("Support officer assigned.", "success");
              loadStaffDashboard();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });

        casesEl.querySelectorAll(".sc-update-btn").forEach((btn) => {
          btn.addEventListener("click", async () => {
            const cid = btn.dataset.id;
            const stSel = casesEl.querySelector(`.sc-status-select[data-id="${cid}"]`);
            const noteEl = casesEl.querySelector(`.sc-note-input[data-id="${cid}"]`);
            const visEl = casesEl.querySelector(`.sc-vis-check[data-id="${cid}"]`);
            try {
              await api(`/api/safecampus/staff/cases/${cid}/updates`, {
                method: "POST",
                body: {
                  status: stSel.value,
                  update_note: noteEl.value,
                  is_visible_to_reporter: visEl.checked,
                },
              });
              showToast("Case update recorded.", "success");
              loadStaffDashboard();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      }

      const auditEl = document.getElementById("scAuditLogs");
      if (d.audit_logs.length) {
        auditEl.innerHTML = `<div class="table-wrap"><table>
          <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Metadata</th></tr></thead>
          <tbody>
            ${d.audit_logs
              .map(
                (a) => `
              <tr>
                <td class="muted">${esc(a.created_at)}</td>
                <td>${esc(a.actor_name)}</td>
                <td><code>${esc(a.action)}</code></td>
                <td>${esc(a.details)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table></div>`;
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  loadMyReports();
});
