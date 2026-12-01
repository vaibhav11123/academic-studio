"""Live ops surfaces: dry-run defaults + LinkedIn scrape opt-in (no real scrape/send)."""

from __future__ import annotations

from studio.live_ops import linkedin_creds_present, ops_status, smtp_creds_present


def test_ops_status_linkedin_disabled_by_default(monkeypatch):
    monkeypatch.delenv("STUDIO_ENABLE_LINKEDIN_SCRAPE", raising=False)
    st = ops_status()
    assert st["linkedin_scrape"] == "disabled_tos"
    assert st["volume_smtp"] == "available"
    assert st["hr_planner"] == "always_on"


def test_hr_planner_on_by_default(monkeypatch):
    from studio.app import hr_planner_enabled

    monkeypatch.delenv("STUDIO_ENABLE_HR_PLANNER", raising=False)
    assert hr_planner_enabled() is True
    monkeypatch.setenv("STUDIO_ENABLE_HR_PLANNER", "0")
    assert hr_planner_enabled() is False


def test_volume_smtp_route_defaults_to_dry_run(client, monkeypatch):
    monkeypatch.delenv("STUDIO_ENABLE_HR_PLANNER", raising=False)
    page = client.get("/planner?queue=hr&stage=INITIAL_SEND")
    assert page.status_code == 200
    assert "Dry-run" in page.text
    assert 'name="confirm_send"' in page.text
    r = client.post(
        "/planner/run-hr",
        data={
            "page_token": client.page_token,
            "stage": "INITIAL_SEND",
            "dry_run": "1",
        },
        follow_redirects=False,
    )
    assert r.status_code in {303, 302}
    assert "/job/" in (r.headers.get("location") or "")


def test_volume_smtp_live_requires_confirm(client, monkeypatch):
    monkeypatch.delenv("STUDIO_ENABLE_HR_PLANNER", raising=False)
    r = client.post(
        "/planner/run-hr",
        data={
            "page_token": client.page_token,
            "stage": "INITIAL_SEND",
            "dry_run": "0",
            "confirm_send": "",
        },
        follow_redirects=False,
    )
    assert r.status_code in {303, 302}
    loc = r.headers.get("location") or ""
    assert "err=1" in loc
    assert "/job/" not in loc


def test_linkedin_scrape_route_disabled_by_default(client, monkeypatch):
    monkeypatch.delenv("STUDIO_ENABLE_LINKEDIN_SCRAPE", raising=False)
    r = client.post(
        "/ops/linkedin-scrape",
        data={"page_token": client.page_token, "company": "Acme", "acknowledge_tos": "1"},
        follow_redirects=False,
    )
    assert r.status_code in {303, 302}
    assert "err=1" in (r.headers.get("location") or "")


def test_linkedin_scrape_route_requires_company(client, monkeypatch):
    monkeypatch.setenv("STUDIO_ENABLE_LINKEDIN_SCRAPE", "1")
    r = client.post(
        "/ops/linkedin-scrape",
        data={
            "page_token": client.page_token,
            "company": "   ",
            "acknowledge_tos": "1",
        },
        follow_redirects=False,
    )
    assert r.status_code in {303, 302}
    assert "err=1" in (r.headers.get("location") or "")
