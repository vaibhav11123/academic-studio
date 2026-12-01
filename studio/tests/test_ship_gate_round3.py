"""Ship-gate round 3: export hygiene, send compliance, polish."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_packaging_scan_source_has_no_hardcoded_operator_emails():
    src = Path(__file__).resolve().parents[1] / "packaging_scan.py"
    text = src.read_text(encoding="utf-8").lower()
    # Build tokens without embedding the private denylist literals in this file.
    tokens = [
        "vaibhav" + "11123",
        "vaibhav" + "singh",
        "scion" + "2304",
    ]
    for token in tokens:
        assert token not in text
    example = Path(__file__).resolve().parents[1] / "packaging_identity_denylist.example.txt"
    assert example.is_file()
    ex = example.read_text(encoding="utf-8").lower()
    for token in tokens:
        assert token not in ex


def test_create_intent_blocks_placeholder_footer(conn):
    from studio.drafts import content_hash, save_or_update_draft
    from studio.mailer_studio import create_intent
    from studio.summer_loader import seed_mini_bundled

    seed_mini_bundled(conn)
    opp = conn.execute("SELECT id FROM opportunity ORDER BY id LIMIT 1").fetchone()
    body = (
        "Dear Professor Example,\n\nHello.\n\n"
        "Unsubscribe: https://example.com/unsubscribe\n"
        "Your Postal Address\n"
    )
    h = content_hash("ada.example@uni.edu", "Hi", body)
    did = save_or_update_draft(
        conn,
        int(opp["id"]),
        {
            "recipient": "ada.example@uni.edu",
            "subject": "Hi",
            "body": body,
            "content_hash": h,
        },
    )
    conn.execute("UPDATE draft SET approved_hash=content_hash WHERE id=?", (did,))
    with pytest.raises(ValueError, match="placeholder|Postal|unsubscribe"):
        create_intent(conn, did, h, provider="smtp")


def test_create_intent_honors_file_suppression(conn, tmp_path, monkeypatch):
    from outreach import compliance
    from studio.drafts import content_hash, save_or_update_draft
    from studio.mailer_studio import create_intent
    from studio.summer_loader import seed_mini_bundled

    seed_mini_bundled(conn)
    path = tmp_path / "suppression_list.txt"
    monkeypatch.setenv("OUTREACH_SUPPRESSION_LIST", str(path))
    compliance.append_suppression("blocked@example.edu", reason="unsubscribe")
    opp = conn.execute("SELECT id FROM opportunity ORDER BY id LIMIT 1").fetchone()
    body = "Dear Professor Example,\n\nClean letter with no placeholders.\n"
    h = content_hash("blocked@example.edu", "Hi", body)
    did = save_or_update_draft(
        conn,
        int(opp["id"]),
        {
            "recipient": "blocked@example.edu",
            "subject": "Hi",
            "body": body,
            "content_hash": h,
        },
    )
    conn.execute("UPDATE draft SET approved_hash=content_hash WHERE id=?", (did,))
    with pytest.raises(ValueError, match="suppressed"):
        create_intent(conn, did, h, provider="smtp")


def test_styled_404(client):
    r = client.get("/this-route-does-not-exist-ship-gate")
    assert r.status_code == 404
    assert "Page not found" in r.text
    assert "Academic Studio" in r.text


def test_directory_signal_not_bare_dash_for_seeded(client, conn):
    r = client.get("/directory")
    assert r.status_code == 200
    assert "Research signal" in r.text
    # Seeded demo rows should show paper titles or topics, not only em dashes.
    assert "Reliable Edge Consensus" in r.text or "distributed systems" in r.text


def test_export_public_tree_excludes_internals(tmp_path):
    import os
    import subprocess

    out = tmp_path / "public"
    script = Path(__file__).resolve().parents[1] / "oss_rc" / "export_public_tree.sh"
    env = os.environ.copy()
    env["ROOT"] = str(Path(__file__).resolve().parents[2])
    proc = subprocess.run(
        ["bash", str(script), str(out)],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not (out / "studio" / "prod_qual").exists()
    assert not list(out.rglob("ZERO_COST*.md"))
    assert not list(out.rglob("GROQ_PARTNER*.md"))
    # Full product cut: real live_ops ships; only PII/GFI/keys stay private.
    live = (out / "studio" / "live_ops.py").read_text(encoding="utf-8")
    assert "not_in_public_build" not in live
    assert "Public-build stub" not in live
    assert (out / "outreach" / "campaign.py").is_file()
    assert (out / "public-site" / "index.html").is_file()
    assert not (out / "studio" / "packaging_identity_denylist.txt").exists()
    assert not (out / "faculty-scraper" / "data").exists()
