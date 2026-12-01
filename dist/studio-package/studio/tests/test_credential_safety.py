"""Credential model: free-safe OpenRouter routing + OpenAlex polite headers."""

from __future__ import annotations

from studio.ai.providers.openrouter import DEFAULT_MODEL, resolve_free_safe_model
from studio.connections.manager import one_click_connections
from studio.openalex import _headers


def test_resolve_free_safe_model_defaults_and_suffix(monkeypatch):
    monkeypatch.setattr(
        "studio.ai.providers.openrouter.get_secret",
        lambda name: None,
    )
    assert resolve_free_safe_model(None) == DEFAULT_MODEL
    assert resolve_free_safe_model("") == DEFAULT_MODEL
    assert resolve_free_safe_model("meta-llama/llama-3.2-3b-instruct:free").endswith(":free")
    # Paid-looking id without opt-in snaps to free router
    assert resolve_free_safe_model("openai/gpt-4o-mini") == DEFAULT_MODEL


def test_resolve_free_safe_model_paid_opt_in(monkeypatch):
    monkeypatch.setattr(
        "studio.ai.providers.openrouter.get_secret",
        lambda name: "1" if name == "ai_openrouter_allow_paid" else None,
    )
    assert resolve_free_safe_model("openai/gpt-4o-mini") == "openai/gpt-4o-mini"


def test_openalex_headers_include_mailto(monkeypatch):
    monkeypatch.setattr("studio.openalex.get_secret", lambda name: None)
    h = _headers()
    assert "mailto:" in h.get("User-Agent", "")
    assert "Authorization" not in h


def test_openalex_headers_bearer_when_keyed(monkeypatch):
    def _sec(name):
        if name == "openalex_api_key":
            return "test-key"
        return None

    monkeypatch.setattr("studio.openalex.get_secret", _sec)
    h = _headers()
    assert h.get("Authorization") == "Bearer test-key"


def test_one_click_has_mail_ai_library():
    steps = one_click_connections()
    ids = [s["id"] for s in steps]
    assert ids == ["mail", "ai", "library"]
    blob = " ".join(s["detail"].lower() for s in steps)
    assert "oauth" in blob
    assert "library" in blob or "linkedin scrape" in blob
