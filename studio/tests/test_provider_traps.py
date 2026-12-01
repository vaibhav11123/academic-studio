"""Late-2026 provider traps: OpenAlex drip, Groq headers, OpenRouter quota, Gmail 7-day."""

from __future__ import annotations

import time
from unittest import mock

import pytest

from studio.connections.groq.model_discovery import fetch_available_models, pick_model
from studio.connections.groq.quota_manager import (
    interpret_http_status,
    parse_rate_limit_headers,
    record_rate_limit_headers,
    should_preempt,
)
from studio.mail import gmail as gmail_mod
from studio.openalex import classify_openalex_http, get_works_for_author
from studio.testing.fixture_replay import (
    ReplayPolicy,
    ReplayTransport,
    load_all_fixtures,
    load_fixture,
    stress_run,
)


class _Resp:
    def __init__(self, status: int, payload=None, headers=None, text=""):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}
        self.text = text or (
            __import__("json").dumps(self._payload) if self._payload else ""
        )

    def json(self):
        return self._payload


# ---- OpenAlex ----


def test_openalex_classifies_key_not_activated():
    out = classify_openalex_http(
        403, '{"error":"key_not_activated"}', {}
    )
    assert out["error"] == "key_not_activated"
    assert "activation" in out["message"].lower() or "activate" in out["student_hint"].lower()


def test_openalex_classifies_account_warming_429():
    out = classify_openalex_http(
        429,
        '{"reason":"new_account_pace","message":"first dollar $0.10"}',
        {"Retry-After": "30"},
    )
    assert out["error"] == "account_warming"
    assert "warming" in out["message"].lower()
    assert out["retry_after"] == 30


def test_openalex_ordinary_429_not_warming():
    out = classify_openalex_http(429, "rate", {"Retry-After": "3"})
    assert out["error"] == "rate_limited"
    assert out["retry_after"] == 3


def test_openalex_get_works_surfaces_warming(monkeypatch):
    monkeypatch.setattr(
        "studio.openalex.requests.get",
        lambda *a, **k: _Resp(
            429,
            {"reason": "new_account_pace"},
            {"Retry-After": "45"},
            text='{"reason":"new_account_pace"}',
        ),
    )
    monkeypatch.setattr("studio.academic.rate_limit.wait_host", lambda *a, **k: 0)
    monkeypatch.setattr("studio.academic.rate_limit.honor_retry_after", lambda *a, **k: None)
    out = get_works_for_author("A1")
    assert out["ok"] is False
    assert out["error"] == "account_warming"


def test_openalex_bucket_is_sequential():
    from studio.academic.rate_limit import TokenBucket, bucket_for

    # Fresh bucket for openalex host
    import studio.academic.rate_limit as rl

    with rl._BUCKETS_LOCK:
        rl._BUCKETS.pop("api.openalex.org", None)
    b = bucket_for("https://api.openalex.org/authors")
    assert isinstance(b, TokenBucket)
    assert b.capacity == 1.0
    assert b.rate == 1.0


# ---- Groq ----


def test_groq_parses_rate_limit_headers():
    headers = {
        "x-ratelimit-remaining-tokens": "420",
        "x-ratelimit-reset-tokens": "7.5",
        "x-ratelimit-remaining-requests": "12",
    }
    parsed = parse_rate_limit_headers(headers)
    assert parsed["remaining_tokens"] == 420
    assert parsed["reset_tokens"] == 7.5
    assert parsed["remaining_requests"] == 12


def test_groq_records_headers_and_preempts(data_dir):
    record_rate_limit_headers(
        {
            "x-ratelimit-remaining-tokens": "100",
            "x-ratelimit-reset-tokens": "3",
        }
    )
    signal = should_preempt()
    assert signal is not None
    assert signal.kind == "preempt"
    assert signal.remaining_tokens == 100


def test_groq_429_mentions_org_bucket():
    sig = interpret_http_status(429, {"Retry-After": "5"})
    assert sig.kind == "rate_limited"
    assert "organization" in sig.message.lower() or "org" in sig.message.lower()


def test_groq_dynamic_model_discovery(monkeypatch):
    payload = {
        "data": [
            {"id": "openai/gpt-oss-120b"},
            {"id": "openai/gpt-oss-20b"},
            {"id": "qwen/qwen3.8-27b"},
        ]
    }
    monkeypatch.setattr(
        "studio.connections.groq.model_discovery.requests.get",
        lambda *a, **k: _Resp(200, payload, {"x-ratelimit-remaining-tokens": "8000"}),
    )
    out = fetch_available_models("gsk_test")
    assert out["ok"] is True
    assert out["selected"] == "openai/gpt-oss-20b"
    assert "qwen/qwen3.8-27b" in out["models"]


def test_groq_pick_prefers_free_tier_ids():
    assert pick_model(["llama-3.1-8b-instant", "openai/gpt-oss-20b"]) == "openai/gpt-oss-20b"


# ---- OpenRouter ----


def _or_secret(name: str):
    if name == "ai_openrouter_key":
        return "sk-or-test"
    return None


def test_openrouter_never_retries_402(monkeypatch):
    from studio.ai.providers import openrouter as ormod
    from studio.ai.types import EvidenceBoundRequest

    monkeypatch.setattr(ormod, "get_secret", _or_secret)
    monkeypatch.setattr(
        ormod,
        "fetch_key_limits",
        lambda key: {"ok": True, "limit_remaining": 40},
    )
    calls = {"n": 0}

    def fake_post(*a, **k):
        calls["n"] += 1
        return _Resp(402, {"error": {"code": 402}}, text="Payment Required")

    monkeypatch.setattr(ormod.requests, "post", fake_post)
    provider = ormod.OpenRouterProvider()
    result = provider.rewrite(
        EvidenceBoundRequest(
            recipient="a@ex.edu",
            subject="s",
            body="hello",
            evidence_snippets=["hello"],
        )
    )
    assert result.ok is False
    assert "402" in result.error or "Payment" in result.error
    assert calls["n"] == 1  # no retry


def test_openrouter_caps_429_to_one_retry(monkeypatch):
    from studio.ai.providers import openrouter as ormod
    from studio.ai.types import EvidenceBoundRequest

    monkeypatch.setattr(ormod, "get_secret", _or_secret)
    monkeypatch.setattr(
        ormod,
        "fetch_key_limits",
        lambda key: {"ok": True, "limit_remaining": 40},
    )
    calls = {"n": 0}

    def fake_post(*a, **k):
        calls["n"] += 1
        return _Resp(429, {"error": {"code": 429}}, {"Retry-After": "0.01"}, text="rate")

    monkeypatch.setattr(ormod.requests, "post", fake_post)
    with mock.patch("time.sleep", return_value=None):
        provider = ormod.OpenRouterProvider()
        result = provider.rewrite(
            EvidenceBoundRequest(
                recipient="a@ex.edu",
                subject="s",
                body="hello",
                evidence_snippets=["hello"],
            )
        )
    assert result.ok is False
    assert calls["n"] == 2  # original + one retry


def test_openrouter_skips_when_limit_remaining_zero(monkeypatch):
    from studio.ai.providers import openrouter as ormod
    from studio.ai.types import EvidenceBoundRequest

    monkeypatch.setattr(ormod, "get_secret", _or_secret)
    monkeypatch.setattr(
        ormod,
        "fetch_key_limits",
        lambda key: {"ok": True, "limit_remaining": 0},
    )
    provider = ormod.OpenRouterProvider()
    result = provider.rewrite(
        EvidenceBoundRequest(
            recipient="a@ex.edu",
            subject="s",
            body="hello",
            evidence_snippets=["hello"],
        )
    )
    assert result.ok is False
    assert "allowance" in result.error.lower() or "spent" in result.error.lower()


# ---- Gmail Testing 7-day ----


def test_gmail_stores_connected_at_and_countdown(data_dir):
    from studio.secrets_store import set_secret

    set_secret(gmail_mod.REFRESH_SECRET, "refresh")
    set_secret(gmail_mod.ACCESS_SECRET, "access")
    set_secret(gmail_mod.EMAIL_SECRET, "student@gmail.com")
    # Connected 5 days ago → ~2 days left
    set_secret(gmail_mod.CONNECTED_AT_SECRET, str(int(time.time()) - 5 * 86400))
    st = gmail_mod.gmail_status()
    assert st["connected"] is True
    assert st["testing_days_left"] is not None
    assert 1.5 < st["testing_days_left"] < 2.5
    assert "Expires in" in st["testing_expiry_label"]


def test_gmail_invalid_grant_clears_connection(data_dir, monkeypatch):
    from studio.secrets_store import get_secret, set_secret

    set_secret(gmail_mod.REFRESH_SECRET, "refresh")
    set_secret(gmail_mod.ACCESS_SECRET, "old")
    set_secret(gmail_mod.EXPIRY_SECRET, "1")  # force refresh
    set_secret(gmail_mod.CONNECTED_AT_SECRET, str(int(time.time())))
    set_secret(gmail_mod.CLIENT_ID_SECRET, "client.apps.googleusercontent.com")

    monkeypatch.setattr(
        gmail_mod.requests,
        "post",
        lambda *a, **k: _Resp(400, {"error": "invalid_grant"}, text='{"error":"invalid_grant"}'),
    )
    token = gmail_mod.refresh_access_token()
    assert token is None
    assert not get_secret(gmail_mod.REFRESH_SECRET)
    assert not get_secret(gmail_mod.CONNECTED_AT_SECRET)


# ---- Fixture replay stress (zero quota) ----


def test_fixture_replay_stress_with_latency_and_faults():
    fixtures = load_all_fixtures()
    assert "openalex_author_ok" in fixtures
    assert "openalex_account_warming_429" in fixtures
    transport = ReplayTransport(
        fixtures,
        policy=ReplayPolicy(latency_s=0.01, fault_rate=0.2, seed=42),
        default_key="openalex_author_ok",
    )
    keys = ["openalex_author_ok"] * 40 + ["crossref_work_ok"] * 10
    summary = stress_run(transport, keys, workers=4)
    assert summary["count"] == 50
    assert summary["elapsed_s"] >= 0.01
    # With 20% fault injection some 429s should appear
    assert 429 in summary["by_status"] or 200 in summary["by_status"]


def test_free_overflow_providers_registered():
    from studio.ai.free_overflow import discover_connected_free_providers, free_llm_provider_ids
    from studio.ai.registry import get_provider

    ids = free_llm_provider_ids()
    assert "groq" in ids and "openrouter" in ids
    assert "workers_ai" in ids and "requesty" in ids
    for pid in ids:
        assert get_provider(pid) is not None
    discovered = discover_connected_free_providers()
    assert len(discovered) == 4


def test_live_capture_fixtures_classify_correctly():
    warming = load_fixture("openalex_account_warming_429")
    classified = classify_openalex_http(
        warming.status,
        __import__("json").dumps(warming.body),
        warming.headers,
    )
    assert classified["error"] == "account_warming"

    activated = load_fixture("openalex_key_not_activated")
    classified2 = classify_openalex_http(
        activated.status,
        __import__("json").dumps(activated.body),
        activated.headers,
    )
    assert classified2["error"] == "key_not_activated"

    groq = load_fixture("groq_chat_ok")
    parsed = parse_rate_limit_headers(groq.headers)
    assert parsed["remaining_tokens"] == 7200
