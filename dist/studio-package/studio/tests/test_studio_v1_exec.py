"""Studio V1 execution playbook coverage — outbox, faithfulness, tiers, benches."""

from __future__ import annotations

import pytest

from studio.ai.remote_mcp_poc import smoke as remote_smoke
from studio.benchmarks.connectbench import run_connectbench_smoke
from studio.benchmarks.databench import demo_cases, run_databench
from studio.dataset.tiers import remediate_flagged_cell, summarize_tiers
from studio.drafting.faithfulness import judge_draft
from studio.drafts import content_hash, save_or_update_draft
from studio.mail.outbox import (
    crash_safe_claim,
    enqueue_approved_send,
    material_edit_clears_approval,
    reconcile_intent,
)
from studio.mailer_studio import mark_sent


def _demo_opp_id(conn) -> int:
    opp = conn.execute("SELECT id FROM opportunity WHERE demo=1 LIMIT 1").fetchone()
    assert opp is not None
    return int(opp["id"])


def test_faithfulness_blocks_invention():
    r = judge_draft(
        "I discovered a brand new theorem on lunar agriculture at https://evil.example/x",
        ["kernels", "https://example.edu/ok"],
    )
    assert r.hard_fail is True


def test_outbox_no_double_send(conn):
    oid = _demo_opp_id(conn)
    body = "Hello with https://example.edu/p1"
    h = content_hash("a@b.c", "Hi", body)
    did = save_or_update_draft(
        conn, oid, {"recipient": "a@b.c", "subject": "Hi", "body": body, "content_hash": h}
    )
    conn.execute("UPDATE draft SET approved_hash=content_hash WHERE id=?", (did,))
    intent = enqueue_approved_send(conn, did, provider="smtp")
    assert crash_safe_claim(conn, intent) == "claimed"
    assert crash_safe_claim(conn, intent) == "already_in_flight"
    mark_sent(conn, intent, "mailpit:1")
    assert crash_safe_claim(conn, intent) == "already_sent"
    st = reconcile_intent(conn, intent)
    assert st["state"] == "sent"
    intent2 = enqueue_approved_send(conn, did, provider="smtp")
    assert intent2 == intent


def test_material_edit_clears_approval(conn):
    oid = _demo_opp_id(conn)
    h = content_hash("a@b.c", "s", "body https://example.edu/x")
    did = save_or_update_draft(
        conn,
        oid,
        {
            "recipient": "a@b.c",
            "subject": "s",
            "body": "body https://example.edu/x",
            "content_hash": h,
        },
    )
    conn.execute("UPDATE draft SET approved_hash=content_hash WHERE id=?", (did,))
    material_edit_clears_approval(conn, did, "s", "edited body https://example.edu/x")
    row = conn.execute("SELECT approved_hash FROM draft WHERE id=?", (did,)).fetchone()
    assert row["approved_hash"] is None


def test_tier_a_rate_and_no_invented_remediation():
    rows = [
        {
            "display_name": "Ada",
            "email": "a@ex.edu",
            "paper_title": "Edge",
            "funding": "stated-yes",
            "evidence_url": "https://example.edu/e",
        },
        {"display_name": "Ben", "email": "b@ex.edu", "topics": "ml"},
        {"display_name": "Cara"},
    ]
    rep = summarize_tiers(rows)
    assert rep["counts"]["A"] == 1
    assert rep["tier_a_rate"] > 0
    with pytest.raises(ValueError):
        remediate_flagged_cell(rows[2], "email", "x@y.edu", source="")


def test_databench_and_connectbench():
    report = run_databench(demo_cases())
    assert report.n == 5
    assert report.p1_success_rate >= report.b4_success_rate
    cb = run_connectbench_smoke()
    assert cb["ok"] is True
    assert cb["status"] == "CONTROLLED TEST PASS"


def test_remote_mcp_instinct_honest_status():
    rep = remote_smoke()
    assert rep["instinct"]["status"] in {"READY", "NEEDS_PUBLIC_URL"}
    assert "chat_prompt" in rep["instinct"]
    assert rep["local_streamable_http"]["status"] in {
        "CONTROLLED TEST PASS",
        "FAIL",
    }


def test_import_preview_rejects_bad_signature():
    from studio.dataset.import_preview import demo_signature, preview_package

    rows = [
        {
            "display_name": "Ada",
            "email": "a@ex.edu",
            "paper_title": "Edge",
            "funding": "stated-yes",
            "evidence_url": "https://example.edu/e",
        }
    ]
    bad = preview_package(rows, edition="A", manifest_hash="m1", signature="nope")
    assert bad.ok is False and bad.signature_ok is False
    good = preview_package(
        rows, edition="A", manifest_hash="m1", signature=demo_signature("m1")
    )
    assert good.ok is True
