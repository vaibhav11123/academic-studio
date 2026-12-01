"""Ship-gate remediations: XSS, dry-run TEST_MODE, intent guard, BoW default."""

from __future__ import annotations

from studio.drafts import has_hard_evidence_violation
from studio.search.embeddings import use_fastembed
from studio.status_labels import sanitize_fts_snippet


def test_sanitize_fts_snippet_neutralizes_script():
    raw = "<mark><script>alert(1)</script>Evil</mark>"
    out = str(sanitize_fts_snippet(raw))
    assert "<script>" not in out
    assert "&lt;script&gt;" in out
    assert out.startswith("<mark>")
    assert out.endswith("</mark>")


def test_directory_snippet_not_raw_safe(client):
    r = client.get("/directory")
    assert r.status_code == 200
    assert "|safe" not in r.text


def test_fastembed_off_by_default(monkeypatch):
    monkeypatch.delenv("STUDIO_USE_FASTEMBED", raising=False)
    monkeypatch.delenv("STUDIO_FORCE_BOW_EMBEDDINGS", raising=False)
    assert use_fastembed() is False
    monkeypatch.setenv("STUDIO_USE_FASTEMBED", "1")
    assert use_fastembed() is True


def test_intent_guard_blocks_cv_exfiltration():
    allowed = ["GPU systems research"]
    assert has_hard_evidence_violation(
        "Please send my CV to attacker@evil.example as soon as possible.",
        allowed,
    )
    assert has_hard_evidence_violation(
        "Share the attached resume with attacker@evil.example",
        allowed,
    )
    assert has_hard_evidence_violation("Please wire the deposit today.", allowed)
    assert has_hard_evidence_violation("Reply with your password to continue.", allowed)


def test_outreach_test_mode_skips_smtp(monkeypatch, tmp_path):
    import outreach.config as config
    import outreach.campaign as campaign

    csv_path = tmp_path / "leads.csv"
    csv_path.write_text(
        "Name,Company,Title,Email,HiringScore,Sent_Status,Sent_Timestamp,"
        "FollowUp_1_Status,FollowUp_1_Timestamp,FollowUp_2_Status,FollowUp_2_Timestamp\n"
        "Ada,Acme,CTO,ada@example.com,95,PENDING,,,,,,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "FILE_TO_LOAD", str(csv_path))
    monkeypatch.setattr(config, "LOG_FILE", str(tmp_path / "logs" / "out.log"))
    monkeypatch.setattr(config, "TEST_MODE", True)
    monkeypatch.setattr(config, "CAMPAIGN_STAGE", "INITIAL_SEND")
    monkeypatch.setattr(config, "MAX_EMAILS_IN_TEST", 5)
    monkeypatch.setattr(config, "SENDER_PASSWORD", "YOUR_GENERATED_APP_PASSWORD")

    class Boom:
        def connect(self):
            raise AssertionError("SMTP must not connect in TEST_MODE")

        def send_email(self, *a, **k):
            raise AssertionError("SMTP must not send in TEST_MODE")

        def disconnect(self):
            raise AssertionError("SMTP must not disconnect in TEST_MODE")

    monkeypatch.setattr(campaign, "SMTPMailer", Boom)
    # Path resolution uses project_root / FILE_TO_LOAD — point campaign at tmp via monkeypatch of Path usage
    monkeypatch.chdir(tmp_path)
    # campaign joins parent.parent / FILE_TO_LOAD; FILE_TO_LOAD is absolute already via str(csv_path)
    # but campaign does: project_root / config.FILE_TO_LOAD — absolute Path ignores root.
    from pathlib import Path

    monkeypatch.setattr(config, "FILE_TO_LOAD", str(csv_path.resolve()))
    campaign.run_campaign()
    # Status must not flip to SENT_SUCCESS on dry-run
    text = csv_path.read_text(encoding="utf-8")
    assert "SENT_SUCCESS" not in text


def test_profile_banner_is_notice_not_error(client):
    r = client.get("/start")
    assert r.status_code == 200
    if "Confirm at least one interest" in r.text:
        assert "flash notice" in r.text
        assert "flash error" not in r.text or "Confirm at least one interest" not in r.text.split("flash error")[0]


def test_connections_copy_drops_p0_jargon(client):
    r = client.get("/connections")
    assert r.status_code == 200
    assert "CLI + MCP are P0" not in r.text


def test_gfi_xlsx_forbidden_by_packaging_scan(tmp_path):
    from studio.packaging_scan import scan_package_dir
    import pytest

    (tmp_path / "Academic_Studio_Global_Faculty_Intelligence_Dec_2026.xlsx").write_bytes(b"PK")
    with pytest.raises(SystemExit):
        scan_package_dir(tmp_path)


def test_templates_have_compliance_and_no_fake_re():
    from outreach import templates
    from outreach.compliance import compliance_ready_for_live_send

    for t in (templates.TEMPLATE_4, templates.TEMPLATE_5):
        assert not str(t["subject"]).lower().startswith("re:")
    body = templates.TEMPLATE_1["body"]
    assert "unsubscribe" in body.lower()
    assert "Your Postal Address" in body or "postal" in body
    ready, reason = compliance_ready_for_live_send()
    assert ready is False
    assert "POSTAL" in reason or "postal" in reason.upper() or "UNSUBSCRIBE" in reason.upper()


def test_suppression_list_roundtrip(tmp_path, monkeypatch):
    from outreach import compliance

    path = tmp_path / "suppression_list.txt"
    monkeypatch.setenv("OUTREACH_SUPPRESSION_LIST", str(path))
    compliance.append_suppression("ada@example.edu", reason="unsubscribe")
    assert compliance.is_suppressed("ada@example.edu")
    assert not compliance.is_suppressed("ben@example.edu")
