"""Business logic for Project 1: Lost ID Card & Belongings Management."""

from __future__ import annotations

import os
import sqlite3
import uuid
from typing import Any

from shared.db_core import create_notification, utc_now, write_audit_log
from shared.security import normalize_card_number, validate_image_magic_bytes

MAX_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB
REPLACEMENT_STAGES = ("Requested", "Approved", "Printed", "Collected")
BELONGING_CATEGORIES = ("Electronics", "Wallet & Keys", "Books & Notes", "Accessories", "Bags & Apparel", "Other")


def save_private_photo(storage_dir: str, photo_file: dict[str, Any] | None) -> str | None:
    """Validate and save optional photo into private non-public storage."""
    if not photo_file:
        return None
    data = photo_file.get("data", b"")
    if len(data) == 0:
        return None
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("Photo exceeds maximum 5 MB size limit")
    ext = validate_image_magic_bytes(data)
    if not ext:
        raise ValueError("Invalid photo format. Allowed formats: PNG, JPEG, WEBP")
    folder = os.path.join(storage_dir, "lost_id")
    os.makedirs(folder, exist_ok=True)
    key = f"{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(folder, key), "wb") as f:
        f.write(data)
    return key


def _match_lost_and_found(conn: sqlite3.Connection, lost_row: sqlite3.Row, found_row: sqlite3.Row, actor_id: int) -> None:
    """Link a LostReport and FoundReport and notify the owner."""
    now = utc_now()
    conn.execute(
        "UPDATE lost_reports SET status = 'Matched', updated_at = ? WHERE id = ?",
        (now, lost_row["id"]),
    )
    conn.execute(
        "UPDATE found_reports SET status = 'Matched', matched_lost_report_id = ?, updated_at = ? WHERE id = ?",
        (lost_row["id"], now, found_row["id"]),
    )
    owner = conn.execute(
        "SELECT u.id, u.email, c.card_number FROM id_cards c JOIN users u ON u.id = c.user_id WHERE c.id = ?",
        (lost_row["card_id"],),
    ).fetchone()
    if owner:
        msg = (
            f"Good news! Your lost ID card ({owner['card_number']}) matched a found report. "
            f"Hand-in point: {found_row['hand_in_point']}. Sign in to claim it."
        )
        create_notification(
            conn,
            owner["id"],
            "lost_id",
            msg,
            email_to=owner["email"],
            email_subject=f"ID Card Match Found: {owner['card_number']}",
        )
    write_audit_log(
        conn,
        "lost_id",
        actor_id,
        "AUTO_MATCH_CARD",
        "LostReport",
        lost_row["id"],
        f"Matched LostReport#{lost_row['id']} with FoundReport#{found_row['id']}",
    )


def submit_lost_report(
    conn: sqlite3.Connection,
    user: dict[str, Any],
    lost_at: str,
    location: str,
    notes: str,
) -> dict[str, Any]:
    lost_at = lost_at.strip()
    location = location.strip()
    notes = notes.strip()
    if not lost_at or not location:
        raise ValueError("Date lost and location are required")

    card = conn.execute("SELECT * FROM id_cards WHERE user_id = ?", (user["id"],)).fetchone()
    if not card:
        raise ValueError("No ID card is registered for your account")

    open_existing = conn.execute(
        "SELECT id FROM lost_reports WHERE card_id = ? AND status IN ('Open', 'Matched', 'Claimed')",
        (card["id"],),
    ).fetchone()
    if open_existing:
        raise ValueError("You already have an active lost report for this ID card")

    now = utc_now()
    # Mark card as Blocked immediately on loss report (unless already Replaced)
    if card["status"] != "Replaced":
        conn.execute("UPDATE id_cards SET status = 'Blocked' WHERE id = ?", (card["id"],))

    cur = conn.execute(
        """
        INSERT INTO lost_reports (card_id, reporter_id, lost_at, location, notes, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, 'Open', ?, ?)
        """,
        (card["id"], user["id"], lost_at, location, notes, now, now),
    )
    lost_id = cur.lastrowid
    write_audit_log(
        conn,
        "lost_id",
        user["id"],
        "LOST_REPORT_CREATED",
        "LostReport",
        lost_id,
        f"Card {card['card_number']} blocked at {location}",
    )
    create_notification(
        conn,
        user["id"],
        "lost_id",
        f"Lost report #{lost_id} submitted. Your ID card ({card['card_number']}) has been blocked.",
        email_to=user["email"],
        email_subject=f"ID Card Blocked: {card['card_number']}",
    )

    # Bidirectional check: see if an Unmatched FoundReport already exists for this card_number
    found_match = conn.execute(
        """
        SELECT * FROM found_reports
        WHERE card_number = ? AND status = 'Unmatched'
        ORDER BY id DESC LIMIT 1
        """,
        (card["card_number"],),
    ).fetchone()
    lost_row = conn.execute("SELECT * FROM lost_reports WHERE id = ?", (lost_id,)).fetchone()
    if found_match:
        _match_lost_and_found(conn, lost_row, found_match, user["id"])
        lost_row = conn.execute("SELECT * FROM lost_reports WHERE id = ?", (lost_id,)).fetchone()

    return dict(lost_row)


def submit_found_report(
    conn: sqlite3.Connection,
    finder: dict[str, Any],
    card_number: str,
    location: str,
    hand_in_point: str,
    notes: str,
    photo_key: str | None,
) -> dict[str, Any]:
    norm_card = normalize_card_number(card_number)
    location = location.strip()
    hand_in_point = hand_in_point.strip()
    notes = notes.strip()
    if not norm_card or not location or not hand_in_point:
        raise ValueError("Card number, found location, and hand-in point are required")

    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO found_reports (card_number, finder_id, location, hand_in_point, notes, photo_key, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'Unmatched', ?, ?)
        """,
        (norm_card, finder["id"], location, hand_in_point, notes, photo_key, now, now),
    )
    found_id = cur.lastrowid
    write_audit_log(
        conn,
        "lost_id",
        finder["id"],
        "FOUND_REPORT_CREATED",
        "FoundReport",
        found_id,
        f"Found report logged for card {norm_card} at {location}",
    )

    found_row = conn.execute("SELECT * FROM found_reports WHERE id = ?", (found_id,)).fetchone()

    # Check if there is an Open LostReport for this card number
    lost_match = conn.execute(
        """
        SELECT lr.* FROM lost_reports lr
        JOIN id_cards c ON c.id = lr.card_id
        WHERE c.card_number = ? AND lr.status = 'Open'
        ORDER BY lr.id DESC LIMIT 1
        """,
        (norm_card,),
    ).fetchone()

    if lost_match:
        _match_lost_and_found(conn, lost_match, found_row, finder["id"])
    else:
        # Even if owner didn't file a lost report yet, notify registered card owner privately
        owner_card = conn.execute(
            """
            SELECT u.id, u.email, c.card_number FROM id_cards c
            JOIN users u ON u.id = c.user_id
            WHERE c.card_number = ?
            """,
            (norm_card,),
        ).fetchone()
        if owner_card:
            create_notification(
                conn,
                owner_card["id"],
                "lost_id",
                f"Your ID card ({owner_card['card_number']}) was reported found at {location} and handed in at {hand_in_point}.",
                email_to=owner_card["email"],
                email_subject=f"Found ID Card Alert: {owner_card['card_number']}",
            )

    # Privacy guarantee: NEVER include owner personal details in finder response
    return {
        "id": found_id,
        "card_number": norm_card,
        "location": location,
        "hand_in_point": hand_in_point,
        "status": conn.execute("SELECT status FROM found_reports WHERE id = ?", (found_id,)).fetchone()["status"],
        "created_at": now,
    }


def claim_lost_report(conn: sqlite3.Connection, user: dict[str, Any], report_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM lost_reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        raise ValueError("Lost report not found")
    if row["reporter_id"] != user["id"]:
        raise PermissionError("You can only claim your own lost card report")
    if row["status"] != "Matched":
        raise ValueError("Only a Matched lost report can be claimed")
    now = utc_now()
    conn.execute("UPDATE lost_reports SET status = 'Claimed', updated_at = ? WHERE id = ?", (now, report_id))
    write_audit_log(conn, "lost_id", user["id"], "OWNER_CLAIMED_CARD", "LostReport", report_id, "Owner initiated claim")
    return dict(conn.execute("SELECT * FROM lost_reports WHERE id = ?", (report_id,)).fetchone())


def admin_verify_handover(conn: sqlite3.Connection, admin_user: dict[str, Any], report_id: int) -> dict[str, Any]:
    if admin_user["role"] != "admin":
        raise PermissionError("Only office admins can verify handovers")
    lr = conn.execute("SELECT * FROM lost_reports WHERE id = ?", (report_id,)).fetchone()
    if not lr:
        raise ValueError("Lost report not found")
    if lr["status"] not in ("Matched", "Claimed"):
        raise ValueError("Report must be Matched or Claimed before handover closure")

    now = utc_now()
    conn.execute("UPDATE lost_reports SET status = 'Closed', updated_at = ? WHERE id = ?", (now, report_id))
    conn.execute(
        "UPDATE found_reports SET status = 'Closed', updated_at = ? WHERE matched_lost_report_id = ?",
        (now, report_id),
    )

    # Check whether a replacement has been issued (Printed or Collected, or card already Replaced)
    card = conn.execute("SELECT * FROM id_cards WHERE id = ?", (lr["card_id"],)).fetchone()
    issued_replacement = conn.execute(
        "SELECT id, stage FROM replacements WHERE card_id = ? AND stage IN ('Printed', 'Collected') ORDER BY id DESC LIMIT 1",
        (lr["card_id"],),
    ).fetchone()

    if issued_replacement or card["status"] == "Replaced":
        unblocked = False
        reason = "Card remains blocked/replaced because a replacement card has already been issued"
    else:
        conn.execute("UPDATE id_cards SET status = 'Active' WHERE id = ?", (lr["card_id"],))
        unblocked = True
        reason = "Card unblocked and restored to Active status"

    write_audit_log(conn, "lost_id", admin_user["id"], "HANDOVER_VERIFIED", "LostReport", report_id, reason)
    owner = conn.execute("SELECT id, email FROM users WHERE id = ?", (lr["reporter_id"],)).fetchone()
    if owner:
        create_notification(
            conn,
            owner["id"],
            "lost_id",
            f"Handover verified for card {card['card_number']}. {reason}.",
            email_to=owner["email"],
            email_subject=f"Handover Completed: {card['card_number']}",
        )
    return {"report_id": report_id, "status": "Closed", "card_unblocked": unblocked, "detail": reason}


def request_replacement(conn: sqlite3.Connection, user: dict[str, Any], reason: str) -> dict[str, Any]:
    card = conn.execute("SELECT * FROM id_cards WHERE user_id = ?", (user["id"],)).fetchone()
    if not card:
        raise ValueError("No ID card found for your account")
    active_rep = conn.execute(
        "SELECT id FROM replacements WHERE card_id = ? AND stage != 'Collected'",
        (card["id"],),
    ).fetchone()
    if active_rep:
        raise ValueError("You already have an active replacement request in progress")

    now = utc_now()
    clean_reason = reason.strip() or "Lost ID card"
    cur = conn.execute(
        """
        INSERT INTO replacements (card_id, requester_id, reason, stage, fee_paid, created_at, updated_at)
        VALUES (?, ?, ?, 'Requested', 0, ?, ?)
        """,
        (card["id"], user["id"], clean_reason, now, now),
    )
    rep_id = cur.lastrowid
    write_audit_log(conn, "lost_id", user["id"], "REPLACEMENT_REQUESTED", "Replacement", rep_id, clean_reason)
    return dict(conn.execute("SELECT * FROM replacements WHERE id = ?", (rep_id,)).fetchone())


def admin_update_replacement(
    conn: sqlite3.Connection,
    admin_user: dict[str, Any],
    replacement_id: int,
    new_stage: str | None = None,
    fee_paid: bool | None = None,
) -> dict[str, Any]:
    if admin_user["role"] != "admin":
        raise PermissionError("Only office admins can update replacements")
    rep = conn.execute("SELECT * FROM replacements WHERE id = ?", (replacement_id,)).fetchone()
    if not rep:
        raise ValueError("Replacement request not found")

    now = utc_now()
    next_fee = rep["fee_paid"] if fee_paid is None else (1 if fee_paid else 0)
    next_stage = rep["stage"]
    if new_stage is not None:
        if new_stage not in REPLACEMENT_STAGES:
            raise ValueError(f"Invalid replacement stage: {new_stage}")
        if REPLACEMENT_STAGES.index(new_stage) < REPLACEMENT_STAGES.index(rep["stage"]):
            raise ValueError("Replacement stage cannot move backwards")
        next_stage = new_stage

    conn.execute(
        "UPDATE replacements SET stage = ?, fee_paid = ?, updated_at = ? WHERE id = ?",
        (next_stage, next_fee, now, replacement_id),
    )

    # Once printed/collected, mark old card permanently Replaced so old found cards stay invalidated
    if next_stage in ("Printed", "Collected"):
        conn.execute("UPDATE id_cards SET status = 'Replaced' WHERE id = ?", (rep["card_id"],))

    write_audit_log(
        conn,
        "lost_id",
        admin_user["id"],
        "REPLACEMENT_UPDATED",
        "Replacement",
        replacement_id,
        f"stage={next_stage}, fee_paid={bool(next_fee)}",
    )
    owner = conn.execute("SELECT id, email FROM users WHERE id = ?", (rep["requester_id"],)).fetchone()
    if owner:
        create_notification(
            conn,
            owner["id"],
            "lost_id",
            f"Replacement request #{replacement_id} updated: stage={next_stage}, fee_paid={'Yes' if next_fee else 'No'}.",
            email_to=owner["email"],
            email_subject=f"ID Replacement Update: {next_stage}",
        )
    return dict(conn.execute("SELECT * FROM replacements WHERE id = ?", (replacement_id,)).fetchone())


def security_verify_card(conn: sqlite3.Connection, actor: dict[str, Any], card_number: str) -> dict[str, Any]:
    """Security lookup: returns strictly Valid or Blocked (or Not Found) with ZERO personal data."""
    if actor["role"] not in ("security", "admin"):
        raise PermissionError("Only security or admin staff may verify ID cards")
    norm = normalize_card_number(card_number)
    if not norm:
        raise ValueError("Card number is required")
    card = conn.execute("SELECT status FROM id_cards WHERE card_number = ?", (norm,)).fetchone()
    if not card:
        result = "Blocked"
        known = False
    else:
        known = True
        result = "Valid" if card["status"] == "Active" else "Blocked"
    write_audit_log(conn, "lost_id", actor["id"], "SECURITY_VERIFY_CARD", "IdCard", None, f"card={norm} result={result}")
    # Strictly minimal payload (no user_id, no name, no department, no notes)
    return {"card_number": norm, "status": result, "registered": known}


def submit_belonging_report(
    conn: sqlite3.Connection,
    user: dict[str, Any],
    report_type: str,
    item_title: str,
    category: str,
    event_date: str,
    location: str,
    hand_in_point: str,
    description: str,
    photo_key: str | None = None,
) -> dict[str, Any]:
    if report_type not in ("lost", "found"):
        raise ValueError("report_type must be 'lost' or 'found'")
    item_title = item_title.strip()
    category = category.strip()
    event_date = event_date.strip()
    location = location.strip()
    hand_in_point = hand_in_point.strip()
    description = description.strip()
    if not item_title or not event_date or not location:
        raise ValueError("Item title, date, and location are required")
    if category not in BELONGING_CATEGORIES:
        category = "Other"
    if report_type == "found" and not hand_in_point:
        raise ValueError("Hand-in point is required for found items")

    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO belongings_reports
          (report_type, reporter_id, item_title, category, event_date, location, hand_in_point, description, photo_key, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?, ?)
        """,
        (report_type, user["id"], item_title, category, event_date, location, hand_in_point, description, photo_key, now, now),
    )
    bid = cur.lastrowid
    write_audit_log(conn, "lost_id", user["id"], "BELONGING_REPORT_CREATED", "Belonging", bid, f"{report_type}: {item_title}")
    return dict(conn.execute("SELECT id, report_type, item_title, category, event_date, location, hand_in_point, description, status, created_at FROM belongings_reports WHERE id = ?", (bid,)).fetchone())


def submit_belonging_claim(conn: sqlite3.Connection, user: dict[str, Any], belonging_id: int, proof_notes: str) -> dict[str, Any]:
    proof_notes = proof_notes.strip()
    if not proof_notes:
        raise ValueError("Please describe identifying details to prove ownership")
    item = conn.execute("SELECT * FROM belongings_reports WHERE id = ?", (belonging_id,)).fetchone()
    if not item or item["report_type"] != "found":
        raise ValueError("Found item not found")
    if item["status"] not in ("Open", "Claimed"):
        raise ValueError("This item is already verified or closed")

    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO belongings_claims (belonging_id, claimant_id, proof_notes, status, created_at, updated_at)
        VALUES (?, ?, ?, 'Pending', ?, ?)
        """,
        (belonging_id, user["id"], proof_notes, now, now),
    )
    conn.execute("UPDATE belongings_reports SET status = 'Claimed', updated_at = ? WHERE id = ?", (now, belonging_id))
    cid = cur.lastrowid
    write_audit_log(conn, "lost_id", user["id"], "BELONGING_CLAIM_SUBMITTED", "BelongingClaim", cid, f"Belonging#{belonging_id}")
    return dict(conn.execute("SELECT * FROM belongings_claims WHERE id = ?", (cid,)).fetchone())


def admin_resolve_belonging_claim(
    conn: sqlite3.Connection,
    admin_user: dict[str, Any],
    claim_id: int,
    decision: str,
    admin_notes: str = "",
) -> dict[str, Any]:
    if admin_user["role"] != "admin":
        raise PermissionError("Only office admins can verify item claims")
    if decision not in ("Approved", "Rejected"):
        raise ValueError("Decision must be Approved or Rejected")
    claim = conn.execute("SELECT * FROM belongings_claims WHERE id = ?", (claim_id,)).fetchone()
    if not claim:
        raise ValueError("Claim not found")

    now = utc_now()
    conn.execute(
        "UPDATE belongings_claims SET status = ?, admin_notes = ?, updated_at = ? WHERE id = ?",
        (decision, admin_notes.strip(), now, claim_id),
    )
    if decision == "Approved":
        conn.execute(
            "UPDATE belongings_reports SET status = 'Closed', updated_at = ? WHERE id = ?",
            (now, claim["belonging_id"]),
        )
    else:
        pending_others = conn.execute(
            "SELECT COUNT(*) AS cnt FROM belongings_claims WHERE belonging_id = ? AND status = 'Pending'",
            (claim["belonging_id"],),
        ).fetchone()["cnt"]
        next_status = "Claimed" if pending_others > 0 else "Open"
        conn.execute(
            "UPDATE belongings_reports SET status = ?, updated_at = ? WHERE id = ?",
            (next_status, now, claim["belonging_id"]),
        )
    write_audit_log(conn, "lost_id", admin_user["id"], "BELONGING_CLAIM_DECISION", "BelongingClaim", claim_id, decision)
    claimant = conn.execute("SELECT id, email FROM users WHERE id = ?", (claim["claimant_id"],)).fetchone()
    if claimant:
        create_notification(
            conn,
            claimant["id"],
            "lost_id",
            f"Your claim #{claim_id} for found item #{claim['belonging_id']} was {decision}.",
            email_to=claimant["email"],
            email_subject=f"Found Item Claim {decision}",
        )
    return dict(conn.execute("SELECT * FROM belongings_claims WHERE id = ?", (claim_id,)).fetchone())


def remove_lost_id_report(conn: sqlite3.Connection, actor: dict[str, Any], report_id: int) -> dict[str, Any]:
    """Allow owner (if Open) or admin to remove a lost ID card request and restore card if no replacement issued."""
    lr = conn.execute("SELECT * FROM lost_reports WHERE id = ?", (report_id,)).fetchone()
    if not lr:
        raise ValueError("Lost report not found")
    is_admin = actor["role"] == "admin"
    if not is_admin and lr["reporter_id"] != actor["id"]:
        raise PermissionError("You can only remove your own lost report")
    if not is_admin and lr["status"] != "Open":
        raise ValueError("Only Open lost reports can be removed by the owner; contact Office Admin for matched/claimed cases")

    now = utc_now()
    # Detach any matched found reports back to Unmatched
    conn.execute(
        "UPDATE found_reports SET status = 'Unmatched', matched_lost_report_id = NULL, updated_at = ? WHERE matched_lost_report_id = ?",
        (now, report_id),
    )
    conn.execute("DELETE FROM lost_reports WHERE id = ?", (report_id,))

    card = conn.execute("SELECT * FROM id_cards WHERE id = ?", (lr["card_id"],)).fetchone()
    issued_replacement = conn.execute(
        "SELECT id FROM replacements WHERE card_id = ? AND stage IN ('Printed', 'Collected') LIMIT 1",
        (lr["card_id"],),
    ).fetchone()
    other_open = conn.execute(
        "SELECT id FROM lost_reports WHERE card_id = ? AND status != 'Closed' LIMIT 1",
        (lr["card_id"],),
    ).fetchone()

    restored = False
    if card and not issued_replacement and card["status"] != "Replaced" and not other_open:
        conn.execute("UPDATE id_cards SET status = 'Active' WHERE id = ?", (lr["card_id"],))
        restored = True

    write_audit_log(
        conn,
        "lost_id",
        actor["id"],
        "LOST_REPORT_REMOVED",
        "LostReport",
        report_id,
        f"Removed LostReport#{report_id}; card_restored={restored}",
    )
    return {"removed_id": report_id, "card_restored": restored}


def mark_lost_id_found(conn: sqlite3.Connection, actor: dict[str, Any], report_id: int) -> dict[str, Any]:
    """Allow owner or admin to mark a lost ID card as found/recovered and unblock unless replacement issued."""
    lr = conn.execute("SELECT * FROM lost_reports WHERE id = ?", (report_id,)).fetchone()
    if not lr:
        raise ValueError("Lost report not found")
    is_admin = actor["role"] == "admin"
    if not is_admin and lr["reporter_id"] != actor["id"]:
        raise PermissionError("You can only mark your own lost card report as found")
    if lr["status"] == "Closed":
        raise ValueError("This lost report is already closed")

    now = utc_now()
    conn.execute("UPDATE lost_reports SET status = 'Closed', updated_at = ? WHERE id = ?", (now, report_id))
    conn.execute(
        "UPDATE found_reports SET status = 'Closed', updated_at = ? WHERE matched_lost_report_id = ?",
        (now, report_id),
    )

    card = conn.execute("SELECT * FROM id_cards WHERE id = ?", (lr["card_id"],)).fetchone()
    issued_replacement = conn.execute(
        "SELECT id FROM replacements WHERE card_id = ? AND stage IN ('Printed', 'Collected') LIMIT 1",
        (lr["card_id"],),
    ).fetchone()
    if issued_replacement or card["status"] == "Replaced":
        unblocked = False
        detail = "Marked found & closed, but card stays blocked/replaced because a replacement has been issued"
    else:
        conn.execute("UPDATE id_cards SET status = 'Active' WHERE id = ?", (lr["card_id"],))
        unblocked = True
        detail = "Marked found & closed; ID card restored to Active"

    write_audit_log(conn, "lost_id", actor["id"], "LOST_ID_MARKED_FOUND", "LostReport", report_id, detail)
    owner = conn.execute("SELECT id, email FROM users WHERE id = ?", (lr["reporter_id"],)).fetchone()
    if owner:
        create_notification(
            conn,
            owner["id"],
            "lost_id",
            f"Lost report #{report_id} ({card['card_number']}) marked as found. {detail}.",
            email_to=owner["email"],
            email_subject=f"ID Card Marked Found: {card['card_number']}",
        )
    return {"report_id": report_id, "status": "Closed", "card_unblocked": unblocked, "detail": detail}


def remove_replacement_request(conn: sqlite3.Connection, actor: dict[str, Any], replacement_id: int) -> dict[str, Any]:
    """Allow requester (when Requested) or admin (when not Collected) to remove a replacement request."""
    rep = conn.execute("SELECT * FROM replacements WHERE id = ?", (replacement_id,)).fetchone()
    if not rep:
        raise ValueError("Replacement request not found")
    is_admin = actor["role"] == "admin"
    if not is_admin and rep["requester_id"] != actor["id"]:
        raise PermissionError("You can only remove your own replacement request")
    if not is_admin and rep["stage"] != "Requested":
        raise ValueError("Only pending 'Requested' replacement requests can be cancelled by the requester")
    if rep["stage"] == "Collected":
        raise ValueError("Collected replacement records cannot be removed")

    conn.execute("DELETE FROM replacements WHERE id = ?", (replacement_id,))
    write_audit_log(
        conn,
        "lost_id",
        actor["id"],
        "REPLACEMENT_REMOVED",
        "Replacement",
        replacement_id,
        f"Removed Replacement#{replacement_id} (was {rep['stage']})",
    )
    return {"removed_id": replacement_id}


def mark_belonging_found(conn: sqlite3.Connection, actor: dict[str, Any], belonging_id: int) -> dict[str, Any]:
    """Allow reporter or admin to mark a lost belonging object as found/recovered."""
    item = conn.execute("SELECT * FROM belongings_reports WHERE id = ?", (belonging_id,)).fetchone()
    if not item:
        raise ValueError("Belonging report not found")
    if actor["role"] != "admin" and item["reporter_id"] != actor["id"]:
        raise PermissionError("You can only mark your own lost object as found")
    if item["status"] == "Closed":
        raise ValueError("This item is already marked found/closed")

    now = utc_now()
    conn.execute("UPDATE belongings_reports SET status = 'Closed', updated_at = ? WHERE id = ?", (now, belonging_id))
    write_audit_log(
        conn,
        "lost_id",
        actor["id"],
        "BELONGING_MARKED_FOUND",
        "Belonging",
        belonging_id,
        f"Marked '{item['item_title']}' as found/closed",
    )
    return dict(
        conn.execute(
            "SELECT id, report_type, item_title, category, event_date, location, hand_in_point, description, status, created_at FROM belongings_reports WHERE id = ?",
            (belonging_id,),
        ).fetchone()
    )


def remove_belonging_report(conn: sqlite3.Connection, actor: dict[str, Any], belonging_id: int) -> dict[str, Any]:
    """Allow reporter (if not Closed) or admin to remove a belonging report."""
    item = conn.execute("SELECT * FROM belongings_reports WHERE id = ?", (belonging_id,)).fetchone()
    if not item:
        raise ValueError("Belonging report not found")
    is_admin = actor["role"] == "admin"
    if not is_admin and item["reporter_id"] != actor["id"]:
        raise PermissionError("You can only remove your own belonging report")
    if not is_admin and item["status"] == "Closed":
        raise ValueError("Closed reports cannot be removed by students")

    conn.execute("DELETE FROM belongings_reports WHERE id = ?", (belonging_id,))
    write_audit_log(
        conn,
        "lost_id",
        actor["id"],
        "BELONGING_REPORT_REMOVED",
        "Belonging",
        belonging_id,
        f"Removed {item['report_type']} belonging '{item['item_title']}'",
    )
    return {"removed_id": belonging_id}


def remove_belonging_claim(conn: sqlite3.Connection, actor: dict[str, Any], claim_id: int) -> dict[str, Any]:
    """Allow claimant (if Pending) or admin to remove/withdraw a belonging claim."""
    claim = conn.execute("SELECT * FROM belongings_claims WHERE id = ?", (claim_id,)).fetchone()
    if not claim:
        raise ValueError("Claim not found")
    is_admin = actor["role"] == "admin"
    if not is_admin and claim["claimant_id"] != actor["id"]:
        raise PermissionError("You can only withdraw your own claim")
    if not is_admin and claim["status"] != "Pending":
        raise ValueError("Only Pending claims can be withdrawn")

    now = utc_now()
    conn.execute("DELETE FROM belongings_claims WHERE id = ?", (claim_id,))
    pending_others = conn.execute(
        "SELECT COUNT(*) AS cnt FROM belongings_claims WHERE belonging_id = ? AND status = 'Pending'",
        (claim["belonging_id"],),
    ).fetchone()["cnt"]
    item = conn.execute("SELECT status FROM belongings_reports WHERE id = ?", (claim["belonging_id"],)).fetchone()
    if item and item["status"] == "Claimed" and pending_others == 0:
        conn.execute("UPDATE belongings_reports SET status = 'Open', updated_at = ? WHERE id = ?", (now, claim["belonging_id"]))
    write_audit_log(conn, "lost_id", actor["id"], "BELONGING_CLAIM_REMOVED", "BelongingClaim", claim_id, "Claim withdrawn/removed")
    return {"removed_id": claim_id}


def get_admin_dashboard(conn: sqlite3.Connection, admin_user: dict[str, Any]) -> dict[str, Any]:
    if admin_user["role"] != "admin":
        raise PermissionError("Admin role required")

    open_lost = conn.execute("SELECT COUNT(*) AS c FROM lost_reports WHERE status != 'Closed'").fetchone()["c"]
    total_lost = conn.execute("SELECT COUNT(*) AS c FROM lost_reports").fetchone()["c"]
    recovered_lost = conn.execute("SELECT COUNT(*) AS c FROM lost_reports WHERE status IN ('Matched', 'Claimed', 'Closed')").fetchone()["c"]
    unmatched_found = conn.execute("SELECT COUNT(*) AS c FROM found_reports WHERE status = 'Unmatched'").fetchone()["c"]
    pending_rep = conn.execute("SELECT COUNT(*) AS c FROM replacements WHERE stage != 'Collected'").fetchone()["c"]
    recovery_rate = round((recovered_lost / total_lost) * 100, 1) if total_lost > 0 else 0.0

    top_locations = [
        dict(r)
        for r in conn.execute(
            """
            SELECT location, COUNT(*) AS count
            FROM lost_reports
            GROUP BY location
            ORDER BY count DESC, location ASC
            LIMIT 5
            """
        ).fetchall()
    ]

    lost_cases = [
        dict(r)
        for r in conn.execute(
            """
            SELECT lr.id, c.card_number, c.status AS card_status, u.name AS owner_name, u.email AS owner_email,
                   u.department, lr.lost_at, lr.location, lr.notes, lr.status, lr.created_at
            FROM lost_reports lr
            JOIN id_cards c ON c.id = lr.card_id
            JOIN users u ON u.id = lr.reporter_id
            ORDER BY lr.id DESC
            """
        ).fetchall()
    ]

    found_cases = [
        dict(r)
        for r in conn.execute(
            """
            SELECT fr.id, fr.card_number, fr.location, fr.hand_in_point, fr.notes,
                   (fr.photo_key IS NOT NULL) AS has_photo, fr.status,
                   fr.matched_lost_report_id, u.name AS finder_name, fr.created_at
            FROM found_reports fr
            JOIN users u ON u.id = fr.finder_id
            ORDER BY fr.id DESC
            """
        ).fetchall()
    ]

    replacements = [
        dict(r)
        for r in conn.execute(
            """
            SELECT r.id, c.card_number, u.name AS requester_name, u.department,
                   r.reason, r.stage, r.fee_paid, r.created_at, r.updated_at
            FROM replacements r
            JOIN id_cards c ON c.id = r.card_id
            JOIN users u ON u.id = r.requester_id
            ORDER BY r.id DESC
            """
        ).fetchall()
    ]

    belonging_claims = [
        dict(r)
        for r in conn.execute(
            """
            SELECT bc.id, bc.belonging_id, br.item_title, br.category, br.hand_in_point,
                   u.name AS claimant_name, u.email AS claimant_email,
                   bc.proof_notes, bc.status, bc.admin_notes, bc.created_at
            FROM belongings_claims bc
            JOIN belongings_reports br ON br.id = bc.belonging_id
            JOIN users u ON u.id = bc.claimant_id
            ORDER BY bc.id DESC
            """
        ).fetchall()
    ]

    belonging_reports = [
        dict(r)
        for r in conn.execute(
            """
            SELECT br.id, br.report_type, br.item_title, br.category, br.event_date,
                   br.location, br.hand_in_point, br.description, br.status,
                   u.name AS reporter_name, br.created_at
            FROM belongings_reports br
            JOIN users u ON u.id = br.reporter_id
            ORDER BY br.id DESC
            """
        ).fetchall()
    ]

    audit_logs = [
        dict(r)
        for r in conn.execute(
            """
            SELECT a.id, COALESCE(u.name, 'System') AS actor_name, COALESCE(u.role, '') AS actor_role,
                   a.action, a.entity_type, a.entity_id, a.details, a.created_at
            FROM audit_logs a
            LEFT JOIN users u ON u.id = a.actor_id
            WHERE a.module = 'lost_id'
            ORDER BY a.id DESC
            LIMIT 40
            """
        ).fetchall()
    ]

    return {
        "metrics": {
            "open_cases": open_lost,
            "unmatched_found": unmatched_found,
            "pending_replacements": pending_rep,
            "recovery_rate": recovery_rate,
            "total_lost": total_lost,
        },
        "top_locations": top_locations,
        "lost_cases": lost_cases,
        "found_cases": found_cases,
        "replacements": replacements,
        "belonging_claims": belonging_claims,
        "belonging_reports": belonging_reports,
        "audit_logs": audit_logs,
    }
