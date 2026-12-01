"""Idempotent outbox helpers — reconcile before retry; bind approval to content hash."""

from __future__ import annotations

from typing import Any

from studio.drafts import content_hash
from studio.mailer_studio import create_intent, mark_failed, mark_sent, mark_submitted


def approval_still_valid(conn, draft_id: int) -> bool:
    row = conn.execute("SELECT * FROM draft WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        return False
    return bool(row["approved_hash"]) and row["approved_hash"] == row["content_hash"]


def material_edit_clears_approval(conn, draft_id: int, subject: str, body: str) -> str:
    """Update draft body; clear approval when hash changes."""
    row = conn.execute("SELECT * FROM draft WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        raise ValueError("draft not found")
    new_hash = content_hash(row["recipient"], subject, body)
    approved = row["approved_hash"] if new_hash == row["content_hash"] else None
    if new_hash != row["content_hash"]:
        approved = None
    conn.execute(
        """
        UPDATE draft
        SET subject = ?, body = ?, content_hash = ?, approved_hash = ?,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (subject, body, new_hash, approved, draft_id),
    )
    return new_hash


def enqueue_approved_send(conn, draft_id: int, provider: str = "smtp") -> int:
    row = conn.execute("SELECT * FROM draft WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        raise ValueError("draft not found")
    if not approval_still_valid(conn, draft_id):
        raise ValueError("Draft is not approved or content changed")
    return create_intent(conn, draft_id, row["content_hash"], provider=provider)


def reconcile_intent(conn, intent_id: int) -> dict[str, Any]:
    """Return intent state; never auto-retry unknown_delivery."""
    row = conn.execute("SELECT * FROM send_intent WHERE id = ?", (intent_id,)).fetchone()
    if not row:
        return {"ok": False, "error": "not_found"}
    return {
        "ok": True,
        "id": row["id"],
        "state": row["state"],
        "provider_message_id": row["provider_message_id"],
        "error": row["error"] if "error" in row.keys() else None,
        "may_auto_retry": row["state"] == "failed",
        "requires_manual_reconcile": row["state"] == "unknown_delivery",
    }


def crash_safe_claim(conn, intent_id: int) -> str:
    """
    Simulate worker claim. If already submitted/sent, do not double-send.
    Returns: claimed | already_sent | already_in_flight | wrong_state
    """
    row = conn.execute("SELECT state FROM send_intent WHERE id = ?", (intent_id,)).fetchone()
    if not row:
        return "wrong_state"
    if row["state"] == "sent":
        return "already_sent"
    if row["state"] == "submitted":
        return "already_in_flight"
    if row["state"] != "pending":
        return "wrong_state"
    if mark_submitted(conn, intent_id):
        return "claimed"
    return "already_in_flight"


def complete_controlled_send(conn, intent_id: int, message_id: str = "mailpit:test") -> None:
    """Mark sent after controlled sink (Mailpit / mime sink) — not a second provider call."""
    st = conn.execute("SELECT state FROM send_intent WHERE id = ?", (intent_id,)).fetchone()
    if st and st["state"] == "sent":
        return
    if st and st["state"] == "pending":
        mark_submitted(conn, intent_id)
    mark_sent(conn, intent_id, message_id)


def fail_intent(conn, intent_id: int, error: str) -> None:
    mark_failed(conn, intent_id, error)
