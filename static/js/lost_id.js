/* Frontend logic for Project 1: Lost ID Card & Belongings Management */
document.addEventListener("DOMContentLoaded", () => {
  const { esc, showToast, api, badgeClass, loadNotifications } = window.SmartCampus;
  const tabsWrap = document.getElementById("lostIdTabs");
  if (!tabsWrap) return;

  const today = new Date().toISOString().slice(0, 10);
  const lostDateInput = document.getElementById("lostDate");
  if (lostDateInput) lostDateInput.value = today;
  const belDateInput = document.getElementById("belDate");
  if (belDateInput) belDateInput.value = today;

  // Tab switching
  tabsWrap.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      tabsWrap.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.dataset.tab;
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      const panel = document.getElementById("tab-" + target);
      if (panel) panel.classList.remove("hidden");
      if (target === "admin") loadAdminDashboard();
      if (target === "belongings") loadBelongings();
    });
  });

  async function loadMyOverview() {
    try {
      const data = await api("/api/lost-id/me");
      const card = data.card;
      const badgeEl = document.getElementById("myCardBadge");
      const sumEl = document.getElementById("myCardSummary");
      if (card) {
        badgeEl.innerHTML = `<span class="badge ${badgeClass(card.status)}">Card ${esc(card.card_number)}: ${esc(card.status)}</span>`;
        sumEl.innerHTML = `
          <div><strong>Card Number:</strong> <code>${esc(card.card_number)}</code></div>
          <div class="mt-1"><strong>Status:</strong> <span class="badge ${badgeClass(card.status)}">${esc(card.status)}</span></div>
          <div class="muted mt-1">Issued: ${esc(card.issued_at)}</div>
        `;
      } else {
        sumEl.innerHTML = '<div class="muted">No ID card assigned to this account.</div>';
      }

      // My Lost Reports
      const lostEl = document.getElementById("myLostReports");
      if (!data.lost_reports.length) {
        lostEl.innerHTML = '<div class="muted">No lost ID card reports filed.</div>';
      } else {
        lostEl.innerHTML = `
          <div class="table-wrap"><table>
            <thead><tr><th>ID</th><th>Card</th><th>Date Lost</th><th>Location</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${data.lost_reports
                .map(
                  (r) => `
                <tr>
                  <td>#${r.id}</td>
                  <td><code>${esc(r.card_number)}</code></td>
                  <td>${esc(r.lost_at)}</td>
                  <td>${esc(r.location)}<br><span class="muted">${esc(r.notes)}</span></td>
                  <td><span class="badge ${badgeClass(r.status)}">${esc(r.status)}</span></td>
                  <td>
                    <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                      ${
                        r.status === "Matched"
                          ? `<button class="btn btn-primary btn-sm claim-lost-btn" data-id="${r.id}">Claim Card</button>`
                          : ""
                      }
                      ${
                        r.status !== "Closed"
                          ? `<button class="btn btn-secondary btn-sm mark-lost-found-btn" data-id="${r.id}">Mark as Found</button>`
                          : ""
                      }
                      ${
                        r.status === "Open"
                          ? `<button class="btn btn-danger btn-sm remove-lost-btn" data-id="${r.id}">Remove</button>`
                          : ""
                      }
                      ${r.status === "Closed" ? '<span class="muted">Closed</span>' : ""}
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
        lostEl.querySelectorAll(".claim-lost-btn").forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              await api(`/api/lost-id/lost/${b.dataset.id}/claim`, { method: "POST" });
              showToast("Card claim submitted. Please visit the office for handover verification.", "success");
              loadMyOverview();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
        lostEl.querySelectorAll(".mark-lost-found-btn").forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              const res = await api(`/api/lost-id/lost/${b.dataset.id}/mark-found`, { method: "POST" });
              showToast(res.detail, "success");
              loadMyOverview();
              loadNotifications();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
        lostEl.querySelectorAll(".remove-lost-btn").forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              await api(`/api/lost-id/lost/${b.dataset.id}`, { method: "DELETE" });
              showToast("Lost report removed.", "success");
              loadMyOverview();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      }

      // My Found Reports (privacy: never shows owner info)
      const foundEl = document.getElementById("myFoundReports");
      if (!data.found_reports.length) {
        foundEl.innerHTML = '<div class="muted">You have not reported any found ID cards.</div>';
      } else {
        foundEl.innerHTML = `
          <div class="table-wrap"><table>
            <thead><tr><th>ID</th><th>Card Number</th><th>Found Location</th><th>Hand-In Point</th><th>Status</th></tr></thead>
            <tbody>
              ${data.found_reports
                .map(
                  (f) => `
                <tr>
                  <td>#${f.id}</td>
                  <td><code>${esc(f.card_number)}</code></td>
                  <td>${esc(f.location)}</td>
                  <td>${esc(f.hand_in_point)}</td>
                  <td><span class="badge ${badgeClass(f.status)}">${esc(f.status)}</span></td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      }

      // My Replacements
      const repEl = document.getElementById("myReplacements");
      if (!data.replacements.length) {
        repEl.innerHTML = '<div class="muted">No replacement requests submitted.</div>';
      } else {
        repEl.innerHTML = `
          <div class="table-wrap"><table>
            <thead><tr><th>ID</th><th>Stage</th><th>Fee Paid</th><th>Reason</th><th>Action</th></tr></thead>
            <tbody>
              ${data.replacements
                .map(
                  (rp) => `
                <tr>
                  <td>#${rp.id}</td>
                  <td><span class="badge ${badgeClass(rp.stage)}">${esc(rp.stage)}</span></td>
                  <td>${rp.fee_paid ? '<span class="badge badge-success">Paid</span>' : '<span class="badge badge-warning">Pending</span>'}</td>
                  <td>${esc(rp.reason)}</td>
                  <td>
                    ${
                      rp.stage === "Requested"
                        ? `<button class="btn btn-danger btn-sm remove-rep-btn" data-id="${rp.id}">Cancel Request</button>`
                        : "—"
                    }
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
        repEl.querySelectorAll(".remove-rep-btn").forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              await api(`/api/lost-id/replacements/${b.dataset.id}`, { method: "DELETE" });
              showToast("Replacement request cancelled.", "success");
              loadMyOverview();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // Submit Lost ID Report
  document.getElementById("lostIdForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/lost-id/lost", {
        method: "POST",
        body: {
          lost_at: document.getElementById("lostDate").value,
          location: document.getElementById("lostLocation").value,
          notes: document.getElementById("lostNotes").value,
        },
      });
      const st = res.report.status;
      showToast(
        st === "Matched"
          ? "Lost report submitted & auto-matched with a found report! Card blocked."
          : "Lost report submitted. Your ID card is now Blocked.",
        "success"
      );
      e.target.reset();
      if (lostDateInput) lostDateInput.value = today;
      loadMyOverview();
      loadNotifications();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Submit Found ID Report (supports multipart optional photo)
  document.getElementById("foundIdForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const fd = new FormData();
      fd.append("card_number", document.getElementById("foundCardNumber").value);
      fd.append("location", document.getElementById("foundLocation").value);
      fd.append("hand_in_point", document.getElementById("foundHandIn").value);
      fd.append("notes", document.getElementById("foundNotes").value);
      const fileInput = document.getElementById("foundPhoto");
      if (fileInput && fileInput.files[0]) {
        fd.append("photo", fileInput.files[0]);
      }
      const res = await api("/api/lost-id/found", { method: "POST", body: fd });
      showToast(
        res.report.status === "Matched"
          ? "Found card logged and auto-matched with owner's lost report!"
          : "Found card report logged. Thank you!",
        "success"
      );
      e.target.reset();
      loadMyOverview();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Request Replacement
  document.getElementById("replacementForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/lost-id/replacements", {
        method: "POST",
        body: { reason: document.getElementById("repReason").value },
      });
      showToast("Replacement request submitted (Stage: Requested).", "success");
      loadMyOverview();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Belongings
  async function loadBelongings() {
    try {
      const data = await api("/api/lost-id/belongings");
      const foundWrap = document.getElementById("foundBelongingsList");
      const lostWrap = document.getElementById("lostBelongingsList");
      const claimsWrap = document.getElementById("myBelongingClaims");

      foundWrap.innerHTML = !data.found_items.length
        ? '<div class="muted">No found items listed.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Item</th><th>Category</th><th>Found Location</th><th>Hand-In Point</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${data.found_items
                .map(
                  (it) => `
                <tr>
                  <td><strong>${esc(it.item_title)}</strong><br><span class="muted">${esc(it.description)}</span></td>
                  <td>${esc(it.category)}</td>
                  <td>${esc(it.location)}<br><span class="muted">${esc(it.event_date)}</span></td>
                  <td>${esc(it.hand_in_point)}</td>
                  <td><span class="badge ${badgeClass(it.status)}">${esc(it.status)}</span></td>
                  <td>
                    <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                      ${
                        it.status === "Open" || it.status === "Claimed"
                          ? `<button class="btn btn-primary btn-sm claim-bel-btn" data-id="${it.id}" data-title="${esc(it.item_title)}">Claim Item</button>`
                          : ""
                      }
                      ${
                        it.is_mine && it.status !== "Closed"
                          ? `<button class="btn btn-danger btn-sm remove-bel-btn" data-id="${it.id}">Remove</button>`
                          : ""
                      }
                      ${it.status === "Closed" ? '<span class="muted">Closed</span>' : ""}
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;

      foundWrap.querySelectorAll(".claim-bel-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const proof = window.prompt(`Describe identifying proof for "${btn.dataset.title}" (serial/sticker/contents):`);
          if (!proof) return;
          try {
            await api(`/api/lost-id/belongings/${btn.dataset.id}/claim`, {
              method: "POST",
              body: { proof_notes: proof },
            });
            showToast("Claim submitted for office admin verification.", "success");
            loadBelongings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      foundWrap.querySelectorAll(".remove-bel-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/belongings/${btn.dataset.id}`, { method: "DELETE" });
            showToast("Found belonging listing removed.", "success");
            loadBelongings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      lostWrap.innerHTML = !data.lost_items.length
        ? '<div class="muted">No active lost item reports.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Item</th><th>Category</th><th>Date</th><th>Location</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${data.lost_items
                .map(
                  (it) => `
                <tr>
                  <td><strong>${esc(it.item_title)}</strong><br><span class="muted">${esc(it.description)}</span></td>
                  <td>${esc(it.category)}</td>
                  <td>${esc(it.event_date)}</td>
                  <td>${esc(it.location)}</td>
                  <td><span class="badge ${badgeClass(it.status)}">${esc(it.status)}</span></td>
                  <td>
                    <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                      ${
                        it.is_mine && it.status !== "Closed"
                          ? `<button class="btn btn-secondary btn-sm mark-bel-found-btn" data-id="${it.id}">Mark as Found</button>
                             <button class="btn btn-danger btn-sm remove-bel-btn" data-id="${it.id}">Remove</button>`
                          : "—"
                      }
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      lostWrap.querySelectorAll(".mark-bel-found-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/belongings/${btn.dataset.id}/mark-found`, { method: "POST" });
            showToast("Lost object marked as Found / Recovered.", "success");
            loadBelongings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      lostWrap.querySelectorAll(".remove-bel-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/belongings/${btn.dataset.id}`, { method: "DELETE" });
            showToast("Lost belonging report removed.", "success");
            loadBelongings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      claimsWrap.innerHTML = !data.my_claims.length
        ? '<div class="muted">No item claims submitted.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Item</th><th>Proof</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${data.my_claims
                .map(
                  (c) => `
                <tr>
                  <td>${esc(c.item_title)}</td>
                  <td>${esc(c.proof_notes)}</td>
                  <td><span class="badge ${badgeClass(c.status)}">${esc(c.status)}</span></td>
                  <td>
                    ${
                      c.status === "Pending"
                        ? `<button class="btn btn-danger btn-sm withdraw-claim-btn" data-id="${c.id}">Withdraw</button>`
                        : "—"
                    }
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      claimsWrap.querySelectorAll(".withdraw-claim-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/belongings/claims/${btn.dataset.id}`, { method: "DELETE" });
            showToast("Claim withdrawn.", "success");
            loadBelongings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("belongingForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/lost-id/belongings", {
        method: "POST",
        body: {
          report_type: document.getElementById("belType").value,
          category: document.getElementById("belCategory").value,
          item_title: document.getElementById("belTitle").value,
          event_date: document.getElementById("belDate").value,
          location: document.getElementById("belLocation").value,
          hand_in_point: document.getElementById("belHandIn").value,
          description: document.getElementById("belDesc").value,
        },
      });
      showToast("Belonging report published.", "success");
      e.target.reset();
      if (belDateInput) belDateInput.value = today;
      loadBelongings();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Security Verification
  document.getElementById("securityVerifyForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = document.getElementById("secVerifyResult");
    const num = document.getElementById("secCardInput").value.trim();
    try {
      const res = await api(`/api/lost-id/security/verify?cardNumber=${encodeURIComponent(num)}`);
      const isValid = res.status === "Valid";
      out.innerHTML = `
        <div class="alert ${isValid ? "alert-success" : "alert-danger"}">
          <strong>Card:</strong> <code>${esc(res.card_number)}</code> &mdash;
          <span class="badge ${isValid ? "badge-success" : "badge-danger"}" style="font-size:0.95rem;">${esc(res.status)}</span>
        </div>
      `;
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  });

  // Admin Dashboard
  async function loadAdminDashboard() {
    try {
      const d = await api("/api/lost-id/admin/dashboard");
      const m = d.metrics;
      document.getElementById("adminMetricsGrid").innerHTML = `
        <div class="stat-card"><div class="stat-label">Open Lost Cases</div><div class="stat-value">${m.open_cases}</div></div>
        <div class="stat-card"><div class="stat-label">Recovery Rate</div><div class="stat-value">${m.recovery_rate}%</div></div>
        <div class="stat-card"><div class="stat-label">Unmatched Found</div><div class="stat-value">${m.unmatched_found}</div></div>
        <div class="stat-card"><div class="stat-label">Pending Replacements</div><div class="stat-value">${m.pending_replacements}</div></div>
      `;

      document.getElementById("adminTopLocations").innerHTML = !d.top_locations.length
        ? '<div class="muted">No data yet.</div>'
        : `<ul>${d.top_locations.map((l) => `<li><strong>${esc(l.location)}</strong>: ${l.count} report(s)</li>`).join("")}</ul>`;

      document.getElementById("adminFoundCases").innerHTML = !d.found_cases.length
        ? '<div class="muted">No found reports.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>ID</th><th>Card</th><th>Hand-In</th><th>Status</th><th>Photo</th></tr></thead>
            <tbody>
              ${d.found_cases
                .map(
                  (f) => `
                <tr>
                  <td>#${f.id}</td>
                  <td><code>${esc(f.card_number)}</code></td>
                  <td>${esc(f.hand_in_point)}</td>
                  <td><span class="badge ${badgeClass(f.status)}">${esc(f.status)}</span></td>
                  <td>${f.has_photo ? `<a class="btn btn-secondary btn-sm" target="_blank" href="/api/lost-id/found/${f.id}/photo">View Photo</a>` : "None"}</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;

      const lostEl = document.getElementById("adminLostCases");
      lostEl.innerHTML = !d.lost_cases.length
        ? '<div class="muted">No lost reports.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>ID</th><th>Owner</th><th>Card</th><th>Card Status</th><th>Report Status</th><th>Action</th></tr></thead>
            <tbody>
              ${d.lost_cases
                .map(
                  (c) => `
                <tr>
                  <td>#${c.id}</td>
                  <td>${esc(c.owner_name)}<br><span class="muted">${esc(c.department)}</span></td>
                  <td><code>${esc(c.card_number)}</code></td>
                  <td><span class="badge ${badgeClass(c.card_status)}">${esc(c.card_status)}</span></td>
                  <td><span class="badge ${badgeClass(c.status)}">${esc(c.status)}</span></td>
                  <td>
                    <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                      ${
                        c.status === "Matched" || c.status === "Claimed"
                          ? `<button class="btn btn-primary btn-sm verify-handover-btn" data-id="${c.id}">Verify Handover &amp; Close</button>`
                          : ""
                      }
                      ${
                        c.status !== "Closed"
                          ? `<button class="btn btn-secondary btn-sm adm-mark-lost-found-btn" data-id="${c.id}">Mark as Found</button>`
                          : ""
                      }
                      <button class="btn btn-danger btn-sm adm-remove-lost-btn" data-id="${c.id}">Remove</button>
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      lostEl.querySelectorAll(".verify-handover-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            const res = await api(`/api/lost-id/admin/lost/${b.dataset.id}/verify-handover`, { method: "POST" });
            showToast(res.detail, "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      lostEl.querySelectorAll(".adm-mark-lost-found-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            const res = await api(`/api/lost-id/lost/${b.dataset.id}/mark-found`, { method: "POST" });
            showToast(res.detail, "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      lostEl.querySelectorAll(".adm-remove-lost-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/lost/${b.dataset.id}`, { method: "DELETE" });
            showToast("Lost report removed by admin.", "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      const repEl = document.getElementById("adminReplacements");
      repEl.innerHTML = !d.replacements.length
        ? '<div class="muted">No replacement requests.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>ID</th><th>Requester</th><th>Card</th><th>Stage</th><th>Fee Paid</th><th>Update</th></tr></thead>
            <tbody>
              ${d.replacements
                .map(
                  (r) => `
                <tr>
                  <td>#${r.id}</td>
                  <td>${esc(r.requester_name)}</td>
                  <td><code>${esc(r.card_number)}</code></td>
                  <td><span class="badge ${badgeClass(r.stage)}">${esc(r.stage)}</span></td>
                  <td>
                    <button class="btn btn-secondary btn-sm toggle-fee-btn" data-id="${r.id}" data-paid="${r.fee_paid ? 0 : 1}">
                      ${r.fee_paid ? "Paid (Mark Unpaid)" : "Unpaid (Mark Paid)"}
                    </button>
                  </td>
                  <td>
                    <div style="display:flex; gap:0.35rem; align-items:center;">
                      <select class="rep-stage-select" data-id="${r.id}" style="width:auto;">
                        ${["Requested", "Approved", "Printed", "Collected"]
                          .map((st) => `<option value="${st}" ${r.stage === st ? "selected" : ""}>${st}</option>`)
                          .join("")}
                      </select>
                      ${
                        r.stage !== "Collected"
                          ? `<button class="btn btn-danger btn-sm adm-remove-rep-btn" data-id="${r.id}">Remove</button>`
                          : ""
                      }
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      repEl.querySelectorAll(".adm-remove-rep-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/replacements/${b.dataset.id}`, { method: "DELETE" });
            showToast("Replacement request removed.", "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      repEl.querySelectorAll(".toggle-fee-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/admin/replacements/${b.dataset.id}`, {
              method: "PATCH",
              body: { fee_paid: b.dataset.paid === "1" },
            });
            showToast("Fee payment flag updated.", "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      repEl.querySelectorAll(".rep-stage-select").forEach((sel) => {
        sel.addEventListener("change", async () => {
          try {
            await api(`/api/lost-id/admin/replacements/${sel.dataset.id}`, {
              method: "PATCH",
              body: { stage: sel.value },
            });
            showToast(`Replacement moved to ${sel.value}.`, "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
            loadAdminDashboard();
          }
        });
      });

      const clEl = document.getElementById("adminBelongingClaims");
      clEl.innerHTML = !d.belonging_claims.length
        ? '<div class="muted">No belonging claims yet.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Claim</th><th>Item</th><th>Claimant</th><th>Proof</th><th>Status</th><th>Decision</th></tr></thead>
            <tbody>
              ${d.belonging_claims
                .map(
                  (c) => `
                <tr>
                  <td>#${c.id}</td>
                  <td>${esc(c.item_title)}</td>
                  <td>${esc(c.claimant_name)}</td>
                  <td>${esc(c.proof_notes)}</td>
                  <td><span class="badge ${badgeClass(c.status)}">${esc(c.status)}</span></td>
                  <td>
                    ${
                      c.status === "Pending"
                        ? `<button class="btn btn-primary btn-sm resolve-claim-btn" data-id="${c.id}" data-decision="Approved">Approve</button>
                           <button class="btn btn-danger btn-sm resolve-claim-btn" data-id="${c.id}" data-decision="Rejected">Reject</button>`
                        : "—"
                    }
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      clEl.querySelectorAll(".resolve-claim-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/lost-id/admin/claims/${b.dataset.id}/resolve`, {
              method: "POST",
              body: { decision: b.dataset.decision },
            });
            showToast(`Claim ${b.dataset.decision}.`, "success");
            loadAdminDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      const belRepEl = document.getElementById("adminBelongingReports");
      if (belRepEl) {
        belRepEl.innerHTML = !d.belonging_reports.length
          ? '<div class="muted">No belonging reports.</div>'
          : `<div class="table-wrap"><table>
              <thead><tr><th>ID</th><th>Type</th><th>Item</th><th>Reporter</th><th>Location</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                ${d.belonging_reports
                  .map(
                    (b) => `
                  <tr>
                    <td>#${b.id}</td>
                    <td><span class="badge badge-neutral">${esc(b.report_type)}</span></td>
                    <td><strong>${esc(b.item_title)}</strong><br><span class="muted">${esc(b.category)}</span></td>
                    <td>${esc(b.reporter_name)}</td>
                    <td>${esc(b.location)}</td>
                    <td><span class="badge ${badgeClass(b.status)}">${esc(b.status)}</span></td>
                    <td>
                      <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                        ${
                          b.status !== "Closed"
                            ? `<button class="btn btn-secondary btn-sm adm-bel-found-btn" data-id="${b.id}">Mark as Found</button>`
                            : ""
                        }
                        <button class="btn btn-danger btn-sm adm-bel-remove-btn" data-id="${b.id}">Remove</button>
                      </div>
                    </td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table></div>`;
        belRepEl.querySelectorAll(".adm-bel-found-btn").forEach((btn) => {
          btn.addEventListener("click", async () => {
            try {
              await api(`/api/lost-id/belongings/${btn.dataset.id}/mark-found`, { method: "POST" });
              showToast("Belonging marked as Found / Closed.", "success");
              loadAdminDashboard();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
        belRepEl.querySelectorAll(".adm-bel-remove-btn").forEach((btn) => {
          btn.addEventListener("click", async () => {
            try {
              await api(`/api/lost-id/belongings/${btn.dataset.id}`, { method: "DELETE" });
              showToast("Belonging report removed.", "success");
              loadAdminDashboard();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      }

      document.getElementById("adminAuditLogs").innerHTML = !d.audit_logs.length
        ? '<div class="muted">No audit logs.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
            <tbody>
              ${d.audit_logs
                .map(
                  (a) => `
                <tr>
                  <td class="muted">${esc(a.created_at)}</td>
                  <td>${esc(a.actor_name)} (${esc(a.actor_role)})</td>
                  <td><code>${esc(a.action)}</code></td>
                  <td>${esc(a.details)}</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  loadMyOverview();
});
