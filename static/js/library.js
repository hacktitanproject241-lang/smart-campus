/* Frontend logic for Project 3: Smart Library Seat Management */
document.addEventListener("DOMContentLoaded", () => {
  const { esc, showToast, api, badgeClass, loadNotifications } = window.SmartCampus;
  const tabsWrap = document.getElementById("libTabs");
  if (!tabsWrap) return;

  let metaData = null;
  let selectedSeat = null;

  tabsWrap.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      tabsWrap.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.dataset.tab;
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      const panel = document.getElementById("tab-" + target);
      if (panel) panel.classList.remove("hidden");
      if (target === "bookings") loadMyBookings();
      if (target === "librarian") loadLibrarianDashboard();
    });
  });

  async function initMeta() {
    try {
      metaData = await api("/api/library/meta");
      const p = metaData.policy;
      document.getElementById("libRulesBanner").innerHTML = `
        <strong>Library Rules:</strong> Hours: <strong>${esc(p.opening_hours)}</strong> &middot;
        Check-in grace period: <strong>${p.grace_period_minutes} mins</strong> after slot start (unclaimed seats auto-expire) &middot;
        Self-cancellation deadline: <strong>${p.cancel_deadline_minutes} mins</strong> before slot start &middot;
        Max active bookings: <strong>${p.max_active_bookings}</strong>.
      `;

      const slotSel = document.getElementById("libSlot");
      slotSel.innerHTML = metaData.slots
        .map((s) => `<option value="${s.id}">${esc(s.slot_name)}</option>`)
        .join("");

      const floorSel = document.getElementById("libFloor");
      floorSel.innerHTML =
        '<option value="">All Floors</option>' +
        metaData.floors.map((f) => `<option value="${f.id}">${esc(f.floor_name)}</option>`).join("");

      populateSections();
      loadSeatMap();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function populateSections() {
    if (!metaData) return;
    const floorId = document.getElementById("libFloor").value;
    const secSel = document.getElementById("libSection");
    const filtered = floorId
      ? metaData.sections.filter((s) => String(s.floor_id) === String(floorId))
      : metaData.sections;
    secSel.innerHTML =
      '<option value="">All Sections</option>' +
      filtered.map((s) => `<option value="${s.id}">${esc(s.section_name)}</option>`).join("");
  }

  async function loadSeatMap() {
    const dateVal = document.getElementById("libDate").value;
    const slotId = document.getElementById("libSlot").value;
    const floorId = document.getElementById("libFloor").value;
    const sectionId = document.getElementById("libSection").value;
    if (!dateVal || !slotId) return;

    selectedSeat = null;
    updateConfirmBar();

    const params = new URLSearchParams({ date: dateVal, slotId });
    if (floorId) params.set("floorId", floorId);
    if (sectionId) params.set("sectionId", sectionId);

    const grid = document.getElementById("libSeatGrid");
    try {
      const data = await api(`/api/library/seats?${params.toString()}`);
      if (!data.seats.length) {
        grid.innerHTML = '<div class="muted">No seats match the selected filter.</div>';
        return;
      }
      grid.innerHTML = data.seats
        .map((s) => {
          const disabled = s.state !== "available";
          const labelState =
            s.state === "checked_in"
              ? "Checked In"
              : s.state === "out_of_service"
              ? "Out of Service"
              : s.state === "reserved"
              ? "Reserved"
              : "Available";
          return `
            <button type="button"
              class="seat-tile ${esc(s.state)}"
              data-id="${s.id}"
              data-label="${esc(s.seat_label)}"
              ${disabled ? "disabled" : ""}
              aria-label="Seat ${esc(s.seat_label)}, ${esc(s.seat_type)}, ${labelState}">
              <span class="seat-code">${esc(s.seat_label)}</span>
              <span class="seat-meta">${esc(s.seat_type)}</span>
              <span class="seat-meta"><strong>${labelState}</strong></span>
            </button>`;
        })
        .join("");

      grid.querySelectorAll(".seat-tile.available").forEach((tile) => {
        tile.addEventListener("click", () => {
          grid.querySelectorAll(".seat-tile.selected").forEach((t) => {
            t.classList.remove("selected");
            t.classList.add("available");
          });
          tile.classList.remove("available");
          tile.classList.add("selected");
          selectedSeat = { id: Number(tile.dataset.id), label: tile.dataset.label };
          updateConfirmBar();
        });
      });
    } catch (err) {
      grid.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  function updateConfirmBar() {
    const bar = document.getElementById("libConfirmBar");
    const lbl = document.getElementById("libSelectedLabel");
    if (!bar || !lbl) return;
    if (selectedSeat) {
      lbl.textContent = `Selected: ${selectedSeat.label}`;
      bar.classList.remove("hidden");
    } else {
      bar.classList.add("hidden");
    }
  }

  document.getElementById("libDate")?.addEventListener("change", loadSeatMap);
  document.getElementById("libSlot")?.addEventListener("change", loadSeatMap);
  document.getElementById("libFloor")?.addEventListener("change", () => {
    populateSections();
    loadSeatMap();
  });
  document.getElementById("libSection")?.addEventListener("change", loadSeatMap);

  document.getElementById("libConfirmBtn")?.addEventListener("click", async () => {
    if (!selectedSeat) return;
    try {
      const res = await api("/api/library/bookings", {
        method: "POST",
        body: {
          seat_id: selectedSeat.id,
          booking_date: document.getElementById("libDate").value,
          time_slot_id: Number(document.getElementById("libSlot").value),
        },
      });
      const b = res.booking;
      showToast(`Reserved ${b.seat_label}! Ref: ${b.booking_reference} | Check-in Code: ${b.checkin_code}`, "success");
      loadSeatMap();
      loadNotifications();
    } catch (err) {
      showToast(err.message, "error");
      loadSeatMap();
    }
  });

  async function loadMyBookings() {
    const el = document.getElementById("libMyBookings");
    try {
      const data = await api("/api/library/bookings/me");
      if (!data.bookings.length) {
        el.innerHTML = '<div class="muted">You have no seat reservations yet.</div>';
        return;
      }
      el.innerHTML = `<div class="table-wrap"><table>
        <thead><tr><th>Reference</th><th>Seat</th><th>Date &amp; Slot</th><th>Check-In Code</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>
          ${data.bookings
            .map(
              (b) => `
            <tr>
              <td><code>${esc(b.booking_reference)}</code></td>
              <td><strong>${esc(b.seat_label)}</strong><br><span class="muted">${esc(b.floor_name)}</span></td>
              <td>${esc(b.booking_date)}<br><span class="muted">${esc(b.slot_name)}</span></td>
              <td><code>${esc(b.checkin_code)}</code></td>
              <td><span class="badge ${badgeClass(b.status)}">${esc(b.status)}</span></td>
              <td>
                <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                  ${
                    b.status === "reserved"
                      ? `<button class="btn btn-lib btn-sm self-checkin-btn" data-ref="${esc(b.booking_reference)}" data-code="${esc(b.checkin_code)}">Check In</button>
                         <button class="btn btn-danger btn-sm cancel-booking-btn" data-id="${b.id}">Cancel</button>`
                      : "—"
                  }
                </div>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table></div>`;

      el.querySelectorAll(".self-checkin-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api("/api/library/checkin", {
              method: "POST",
              body: { booking_reference: btn.dataset.ref, checkin_code: btn.dataset.code },
            });
            showToast("Checked in successfully!", "success");
            loadMyBookings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      el.querySelectorAll(".cancel-booking-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/library/bookings/${btn.dataset.id}/cancel`, { method: "POST" });
            showToast("Reservation cancelled and seat released.", "success");
            loadMyBookings();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("libCheckinForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/library/checkin", {
        method: "POST",
        body: {
          booking_reference: document.getElementById("checkinRef").value,
          checkin_code: document.getElementById("checkinCode").value,
        },
      });
      showToast("Check-in verified!", "success");
      e.target.reset();
      loadMyBookings();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  async function loadLibrarianDashboard() {
    try {
      const d = await api("/api/library/librarian/dashboard");
      const m = d.metrics;
      document.getElementById("libMetricsGrid").innerHTML = `
        <div class="stat-card"><div class="stat-label">Total Seats (Maint)</div><div class="stat-value">${m.total_seats} (${m.out_of_service})</div></div>
        <div class="stat-card"><div class="stat-label">Active Reserved</div><div class="stat-value">${m.active_reserved}</div></div>
        <div class="stat-card"><div class="stat-label">Check-In Rate</div><div class="stat-value">${m.checkin_rate_pct}%</div></div>
        <div class="stat-card"><div class="stat-label">No-Show Rate</div><div class="stat-value">${m.no_show_rate_pct}%</div></div>
      `;

      document.getElementById("polHours").value = d.policy.opening_hours;
      document.getElementById("polGrace").value = d.policy.grace_period_minutes;
      document.getElementById("polCancel").value = d.policy.cancel_deadline_minutes;
      document.getElementById("polMax").value = d.policy.max_active_bookings;

      document.getElementById("newSeatSection").innerHTML = d.sections
        .map((s) => `<option value="${s.id}">${esc(s.floor_name)} — ${esc(s.section_name)}</option>`)
        .join("");

      const secFloorEl = document.getElementById("newSecFloor");
      if (secFloorEl) {
        secFloorEl.innerHTML = d.floors.map((f) => `<option value="${f.id}">${esc(f.floor_name)}</option>`).join("");
      }

      const slotsListEl = document.getElementById("libSlotsList");
      if (slotsListEl) {
        slotsListEl.innerHTML = `<div class="table-wrap"><table>
          <thead><tr><th>Slot</th><th>Hours</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${d.slots
              .map(
                (sl) => `
              <tr>
                <td>${esc(sl.slot_name)}</td>
                <td>${esc(sl.start_time)} - ${esc(sl.end_time)}</td>
                <td><span class="badge ${sl.active ? "badge-success" : "badge-neutral"}">${sl.active ? "Active" : "Disabled"}</span></td>
                <td><button class="btn btn-secondary btn-sm toggle-slot-btn" data-id="${sl.id}">${sl.active ? "Disable" : "Enable"}</button></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table></div>`;
        slotsListEl.querySelectorAll(".toggle-slot-btn").forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              await api(`/api/library/librarian/slots/${b.dataset.id}/toggle`, { method: "PATCH" });
              showToast("Time slot status updated.", "success");
              initMeta();
              loadLibrarianDashboard();
            } catch (err) {
              showToast(err.message, "error");
            }
          });
        });
      }

      document.getElementById("libAnalyticsBreakdown").innerHTML = `
        <div><strong>Sections:</strong> ${d.seats_by_section.map((s) => `${esc(s.section_name)} (${s.total_seats}, maint: ${s.maintenance_seats})`).join(" &middot; ")}</div>
        <div class="mt-1"><strong>Slot Demand:</strong> ${d.peak_slots.map((p) => `${esc(p.slot_name)}: ${p.bookings_count}`).join(" &middot; ")}</div>
        <div class="mt-1"><strong>By Date:</strong> ${(d.bookings_by_date || []).map((bd) => `${esc(bd.booking_date)}: ${bd.total}`).join(" &middot; ") || "None"}</div>
      `;

      const seatsEl = document.getElementById("libSeatsTable");
      seatsEl.innerHTML = `<div class="table-wrap"><table>
        <thead><tr><th>Label</th><th>Location</th><th>Type</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>
          ${d.seats
            .map(
              (s) => `
            <tr>
              <td><strong>${esc(s.seat_label)}</strong></td>
              <td>${esc(s.floor_name)} / ${esc(s.section_name)}</td>
              <td>${esc(s.seat_type)}</td>
              <td><span class="badge ${badgeClass(s.status)}">${esc(s.status)}</span></td>
              <td>
                <button class="btn btn-secondary btn-sm toggle-seat-btn" data-id="${s.id}" data-next="${s.status === "active" ? "out_of_service" : "active"}">
                  ${s.status === "active" ? "Block (Maintenance)" : "Reopen Seat"}
                </button>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table></div>`;
      seatsEl.querySelectorAll(".toggle-seat-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/library/librarian/seats/${b.dataset.id}/status`, {
              method: "PATCH",
              body: { status: b.dataset.next },
            });
            showToast("Seat status updated.", "success");
            loadLibrarianDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      const bEl = document.getElementById("libBookingsTable");
      bEl.innerHTML = !d.bookings.length
        ? '<div class="muted">No bookings yet.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Ref</th><th>Student</th><th>Seat</th><th>Date &amp; Slot</th><th>Status</th><th>Desk Actions</th></tr></thead>
            <tbody>
              ${d.bookings
                .map(
                  (b) => `
                <tr>
                  <td><code>${esc(b.booking_reference)}</code></td>
                  <td>${esc(b.student_name)}<br><span class="muted">${esc(b.college_user_id)}</span></td>
                  <td><strong>${esc(b.seat_label)}</strong></td>
                  <td>${esc(b.booking_date)}<br><span class="muted">${esc(b.slot_name)}</span></td>
                  <td><span class="badge ${badgeClass(b.status)}">${esc(b.status)}</span></td>
                  <td>
                    <div style="display:flex; gap:0.35rem;">
                      ${
                        b.status === "reserved"
                          ? `<button class="btn btn-lib btn-sm desk-checkin-btn" data-id="${b.id}">Desk Check-In</button>
                             <button class="btn btn-danger btn-sm desk-cancel-btn" data-id="${b.id}">Cancel</button>`
                          : b.status === "checked_in"
                          ? `<button class="btn btn-danger btn-sm desk-cancel-btn" data-id="${b.id}">Release</button>`
                          : "—"
                      }
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
      bEl.querySelectorAll(".desk-checkin-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/library/librarian/bookings/${b.dataset.id}/checkin`, { method: "POST" });
            showToast("Desk check-in recorded.", "success");
            loadLibrarianDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      bEl.querySelectorAll(".desk-cancel-btn").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/library/bookings/${b.dataset.id}/cancel`, { method: "POST" });
            showToast("Booking released by librarian.", "success");
            loadLibrarianDashboard();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });

      document.getElementById("libAuditLogs").innerHTML = !d.audit_logs.length
        ? '<div class="muted">No audit logs.</div>'
        : `<div class="table-wrap"><table>
            <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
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
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.getElementById("libSweepBtn")?.addEventListener("click", () => {
    loadLibrarianDashboard();
    showToast("No-show expiry sweep completed.", "success");
  });

  document.getElementById("libPolicyForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/library/librarian/policy", {
        method: "POST",
        body: {
          opening_hours: document.getElementById("polHours").value,
          grace_period_minutes: Number(document.getElementById("polGrace").value),
          cancel_deadline_minutes: Number(document.getElementById("polCancel").value),
          max_active_bookings: Number(document.getElementById("polMax").value),
        },
      });
      showToast("Library policy updated.", "success");
      initMeta();
      loadLibrarianDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("libAddSeatForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/library/librarian/seats", {
        method: "POST",
        body: {
          section_id: Number(document.getElementById("newSeatSection").value),
          seat_label: document.getElementById("newSeatLabel").value,
          seat_type: document.getElementById("newSeatType").value,
        },
      });
      showToast("Seat added.", "success");
      e.target.reset();
      initMeta();
      loadLibrarianDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("libAddFloorForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/library/librarian/floors", {
        method: "POST",
        body: {
          floor_name: document.getElementById("newFloorName").value,
          display_order: Number(document.getElementById("newFloorOrder").value || 1),
        },
      });
      showToast("Floor added.", "success");
      e.target.reset();
      initMeta();
      loadLibrarianDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("libAddSectionForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/library/librarian/sections", {
        method: "POST",
        body: {
          floor_id: Number(document.getElementById("newSecFloor").value),
          section_name: document.getElementById("newSecName").value,
          description: document.getElementById("newSecDesc").value,
        },
      });
      showToast("Section added.", "success");
      e.target.reset();
      initMeta();
      loadLibrarianDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("libAddSlotForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/library/librarian/slots", {
        method: "POST",
        body: {
          slot_name: document.getElementById("newSlotName").value,
          start_time: document.getElementById("newSlotStart").value,
          end_time: document.getElementById("newSlotEnd").value,
        },
      });
      showToast("Time slot added.", "success");
      e.target.reset();
      initMeta();
      loadLibrarianDashboard();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  initMeta();
});
