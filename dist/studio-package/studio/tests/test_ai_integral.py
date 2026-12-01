"""AI as an integral product step — status helper + journey placement."""

from __future__ import annotations

from studio.ai_integral import ai_context, ai_workspace_status
from studio.journey import JOURNEY_STEPS, journey_current_for_nav, journey_context


def test_journey_places_ai_between_prepare_and_campaign():
    ids = [s["id"] for s in JOURNEY_STEPS]
    assert ids.index("ai") == ids.index("prepare") + 1
    assert ids.index("campaign") == ids.index("ai") + 1
    assert journey_current_for_nav("ai") == "ai"
    assert journey_current_for_nav("drafts") == "prepare"
    ctx = journey_context(nav="ai")
    assert ctx["journey_current"] == "ai"
    assert ctx["journey_prev"]["id"] == "prepare"
    assert ctx["journey_next"]["id"] == "campaign"


def test_ai_workspace_status_offline_default(monkeypatch):
    # Isolate from ambient local providers (e.g. Ollama detected on a cloud VM).
    monkeypatch.setattr("studio.ai.registry.get_active_provider", lambda: None)
    monkeypatch.setattr("studio.ai.registry.list_provider_cards", lambda: [])
    st = ai_workspace_status()
    assert st["connected"] is False
    assert st["href"] == "/ai"
    assert "Optional" in st["detail"] or "optional" in st["detail"].lower()


def test_ai_context_strip_rules():
    on_drafts = ai_context(nav="drafts", journey_current="prepare")
    assert on_drafts["show_ai_strip"] is True
    assert "ai_integral" in on_drafts
    on_ai = ai_context(nav="ai", journey_current="ai")
    assert on_ai["show_ai_strip"] is False
    # Keep Discover / Directory / Dashboard free of the AI chrome strip
    assert ai_context(nav="directory", journey_current="discover")["show_ai_strip"] is False
    assert ai_context(nav="dashboard", journey_current="workspace")["show_ai_strip"] is False
