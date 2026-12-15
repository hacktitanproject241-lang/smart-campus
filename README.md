# SMART CAMPUS — College Digital Services

One unified, role-protected, **100% software-based** web platform integrating three clearly separated college systems behind a single landing page, consistent navigation bar, shared authentication, and shared SQLite database:

1. **Project 1 — Lost ID Card & Belongings Management** (`/lost-id`)
2. **Project 2 — SafeCampus (Ragging & Harassment Reporting & Support)** (`/safecampus`)
3. **Project 3 — Smart Library Seat Management** (`/library`)

> **Environment Note:** Because Node.js, npm, and PostgreSQL/Docker are not installed in the local workspace environment, the platform is implemented in **Python 3.14 standard library + SQLite (WAL mode)** with a responsive HTML5/CSS3/JS frontend and zero external package dependencies. For multi-server production deployment, swap `db_core.py` to PostgreSQL and configure HTTPS + private object storage.

---

## Quick Start (Run Locally)

From the project root (`c:\Users\LENOVO\New folder\hackathon`):

```powershell
python server.py
```

Then open: **http://127.0.0.1:8000**

*(Optional: set `$env:PORT=8080` to run on a different port, or `$env:SMART_CAMPUS_SECRET="your-secret"` for custom cookie signing.)*

---

## Run Automated Tests

```powershell
python -m unittest discover -s tests -v
```

Covers unified foundation/auth, Lost ID & Belongings workflows (matching, private photos, replacement invariants, student/admin remove & mark-found actions), SafeCampus safeguarding isolation (`system_admin` blocked, internal notes hidden), and Smart Library concurrency/double-booking prevention & no-show expiry.

---

## Seeded Demo Accounts (Fictional Data Only)

You can also click **Use Account** on `/login` for one-click sign-in:

| Role | Name | Email | Password | Primary Scope |
|---|---|---|---|---|
| `student` | Aarav Nair | `aarav.student@college.edu` | `Student123!` | Card `STU-2026-101`, Library, SafeCampus |
| `student` | Meera Menon | `meera.student@college.edu` | `Student123!` | Card `STU-2026-102`, Library, SafeCampus |
| `student` | Rohan Das | `rohan.student@college.edu` | `Student123!` | Card `STU-2026-103` (seeded `Blocked`) |
| `staff` | Dr. Priya Iyer | `priya.staff@college.edu` | `Staff123!` | Card `STF-2026-201`, Found reports |
| `admin` | Campus Office Admin | `office.admin@college.edu` | `Admin123!` | Lost & Found Admin, Library Admin |
| `security` | Gate Security Officer | `gate.security@college.edu` | `Security123!` | Security Valid/Blocked Card Check |
| `support_officer` | Ananya Rao | `officer.ananya@college.edu` | `Officer123!` | SafeCampus Assigned Cases Only |
| `committee_admin` | Dr. Kavita Nair | `committee.chair@college.edu` | `Committee123!` | SafeCampus Committee Assignment & Logs |
| `librarian` | Vikram Shenoy | `librarian.vikram@college.edu` | `Library123!` | Smart Library Operations & Reports |
| `system_admin` | IT System Admin | `tech.sysadmin@college.edu` | `SysAdmin123!` | IT role — explicitly blocked (`403`) from SafeCampus cases |

### Demo SafeCampus Tracking Reference
- **Reference Code:** `SC-DEMO1001` | **Access Passcode:** `DEMO26`

---

## Module Summaries & Security Highlights

### 1. Lost ID Card & Belongings (`/lost-id`)
- **Lost ID Reporting:** Immediately sets `IdCard.status = 'Blocked'`, logs audit trail, and checks unmatched found reports.
- **Found ID Reporting:** Any logged-in user can submit; optional photo is magic-byte validated and stored in private storage (`storage/private/lost_id/`) accessible **only** to `admin`. Finders never see owner PII.
- **Bidirectional Auto-Matching:** Matches normalized card numbers, updates both reports, sends in-app notifications, and logs simulated dev emails to server console (`[EMAIL DEV LOG]`).
- **Claim, Handover, Remove & Mark as Found:**
  - Students can claim matched cards, **Mark as Found**, or **Remove** open requests (and withdraw pending replacements/claims).
  - Office Admins can verify handovers (unblocking the card **unless** a replacement has reached `Printed`/`Collected`), manage replacements (`Requested` → `Approved` → `Printed` → `Collected` + `fee_paid`), **Mark as Found**, and **Remove** requests.
- **Belongings:** Lost & found belongings reporting, public found-item catalog, ownership claim proof submission, admin verification, plus student/admin mark-as-found and remove controls.
- **Security Verification:** Returns strictly `Valid` or `Blocked` with zero owner details.

### 2. SafeCampus (`/safecampus`)
- **Non-Emergency Disclaimer & Privacy Notice:** Prominent warning and limits-of-anonymity notice before submission.
- **Confidential & Anonymous Reporting:** 8 incident categories, affected/witness mode, `identified`/`confidential`/`anonymous` modes, safe contact request, optional private evidence upload (`storage/private/safecampus/`), generates high-entropy `SC-XXXXXXXX` reference + 6-char access passcode.
- **Least-Privilege Isolation:** `system_admin`, `admin`, `student`, `security`, and `librarian` receive `403 Forbidden` on case endpoints; `support_officer` sees **only** assigned cases; internal staff notes are hidden from the public tracker; small-group category counts `<5` are suppressed; audit logs store metadata only.
- **Help & Awareness:** Verified college Anti-Ragging, ICC, Counsellor, and external helplines plus evidence preservation & prevention guides.

### 3. Smart Library Seat Management (`/library`)
- **100% Software-Based:** No hardware, ESP32, RFID, NFC, or physical sensors. Check-in uses software booking references + 6-digit check-in codes or librarian desk check-in.
- **Interactive Seat Map:** Floors, sections, time slots, and 5 accessible states (`Available`, `Selected`, `Reserved`, `Checked In / Occupied`, `Out of Service`) with zero student PII exposed to other students.
- **Concurrency-Safe Transactions:** Uses SQLite `BEGIN IMMEDIATE` transactions with time-slot overlap checks, student conflict limits, cancellation deadline enforcement, and automatic grace-period no-show expiration.
- **Librarian Dashboard:** Manage seats (`active`/`out_of_service`), add seats, update policy rules, desk check-in/release, view aggregated analytics, and export CSV usage reports (`/api/library/librarian/report.csv`).
