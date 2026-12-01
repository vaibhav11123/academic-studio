"""Free-tier failover router + VCR cassette replay (zero live quota)."""

from __future__ import annotations

from unittest import mock

import pytest
import yaml

from studio.ai.free_router import (
    FAILOVER_ORDER,
    classify_failure,
    cool_down,
    is_cooling,
    reset_cooldowns,
    rewrite_with_failover,
    status_snapshot,
)
from studio.ai.types import EvidenceBoundRequest, RewriteResult
from studio.testing.vcr_cassettes import (
    CASSETTES_DIR,
    cassette_statuses,
    load_cassette,
    sync_live_capture_fixtures_to_cassettes,
    vcr_config,
)


@pytest.fixture(autouse=True)
def _reset_router():
    reset_cooldowns()
    yield
    reset_cooldowns()


def _req() -> EvidenceBoundRequest:
    return EvidenceBoundRequest(
        recipient="p@ex.edu",
        subject="s",
        body='Hello with "Attention patterns"',
        evidence_snippets=["Attention patterns"],
    )


class _FakeProvider:
    def __init__(self, pid: str, results: list[RewriteResult]):
        self.id = pid
        self._results = list(results)
        self.calls = 0

    def get_status(self):
        from studio.ai.types import ProviderStatus

        return ProviderStatus(
            id=self.id,
            connected=True,
            label=self.id,
            detail="ok",
            auth_kind="guided_key",
            can_rewrite=True,
        )

    def rewrite(self, request):
        self.calls += 1
        if not self._results:
            return RewriteResult(ok=False, error="empty", provider_id=self.id)
        return self._results.pop(0)


def test_failover_order_includes_overflow():
    assert FAILOVER_ORDER[0] == "groq"
    assert "openrouter" in FAILOVER_ORDER
    assert "workers_ai" in FAILOVER_ORDER
    assert "requesty" in FAILOVER_ORDER
    assert FAILOVER_ORDER[-1] == "ollama"


def test_classify_failure_kinds():
    assert classify_failure("OpenRouter rate limit", http_hint=429) == "rate_limit"
    assert classify_failure("Payment Required", http_hint=402) == "auth"
    assert classify_failure("gone", http_hint=404) == "not_found"
    assert classify_failure("boom", http_hint=503) == "unavailable"


def test_rewrite_failsover_on_429(monkeypatch):
    groq = _FakeProvider(
        "groq",
        [RewriteResult(ok=False, error="Groq rate limit 429", provider_id="groq")],
    )
    orouter = _FakeProvider(
        "openrouter",
        [RewriteResult(ok=True, subject="s", body="Polished", provider_id="openrouter")],
    )

    def fake_get(pid):
        return {"groq": groq, "openrouter": orouter}.get(pid)

    monkeypatch.setattr("studio.ai.registry.get_provider", fake_get)
    # Only expose these two in the chain
    monkeypatch.setattr(
        "studio.ai.free_router.FAILOVER_ORDER",
        ("groq", "openrouter"),
    )
    out = rewrite_with_failover(_req())
    assert out.ok is True
    assert out.provider_id == "openrouter"
    assert groq.calls == 1
    assert orouter.calls == 1
    assert is_cooling("groq")


def test_cooldown_skips_provider(monkeypatch):
    cool_down("groq", 60.0, reason="rate_limited", status_hint=429)
    orouter = _FakeProvider(
        "openrouter",
        [RewriteResult(ok=True, subject="s", body="ok", provider_id="openrouter")],
    )

    def fake_get(pid):
        if pid == "groq":
            return _FakeProvider("groq", [])
        if pid == "openrouter":
            return orouter
        return None

    monkeypatch.setattr("studio.ai.registry.get_provider", fake_get)
    monkeypatch.setattr("studio.ai.free_router.FAILOVER_ORDER", ("groq", "openrouter"))
    out = rewrite_with_failover(_req())
    assert out.ok
    assert orouter.calls == 1
    snap = status_snapshot()
    assert "groq" in snap["cooling"]


def test_no_multi_account_rotation_in_policy():
    snap = status_snapshot()
    assert "multi-account" in snap["policy"].lower() or "BYOK" in snap["policy"]


def test_cassettes_synced_from_live_capture():
    paths = sync_live_capture_fixtures_to_cassettes()
    assert paths
    assert (CASSETTES_DIR / "openalex_author_ok.yaml").exists()
    assert (CASSETTES_DIR / "research_live_smoke.yaml").exists()
    statuses = cassette_statuses("research_live_smoke")
    assert 200 in statuses
    assert 429 in statuses or 403 in statuses


def test_vcr_cassette_yaml_shape():
    doc = load_cassette("openalex_author_ok")
    assert doc["version"] == 1
    inter = doc["interactions"][0]
    assert inter["response"]["status"]["code"] == 200
    body = inter["response"]["body"]["string"]
    assert "Hinton" in body or "display_name" in body


def test_vcr_config_filters_secrets():
    cfg = vcr_config()
    assert cfg["record_mode"] == "none"
    assert "authorization" in cfg["filter_headers"]


@pytest.mark.vcr
def test_vcr_replay_openalex_author_cassette():
    """Replay a live-captured OpenAlex entity lookup via VCR (no network)."""
    import requests

    # Cassette URI must match — use the recorded URL from live capture
    cassette = load_cassette("openalex_author_ok")
    uri = cassette["interactions"][0]["request"]["uri"]
    # Manual cassette use so we don't depend on pytest-recording path quirks
    import vcr as vcr_mod

    with vcr_mod.use_cassette(
        str(CASSETTES_DIR / "openalex_author_ok.yaml"),
        record_mode="none",
        match_on=["method", "scheme", "host", "port", "path"],
    ):
        resp = requests.get(uri, timeout=5)
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("display_name") or data.get("id")


def test_free_router_status_endpoint(client):
    r = client.get("/ai/free-router/status")
    assert r.status_code == 200
    data = r.json()
    assert "failover_order" in data
    assert "groq" in data["failover_order"]


def test_free_router_chat_exhausted(client, monkeypatch):
    # Force no connected free providers so the router must fail closed (503).
    # (Local Ollama may be LIVE on cloud VMs — still assert fail-closed when chain empty.)
    monkeypatch.setattr(
        "studio.ai.free_router.connected_free_chain",
        lambda: [],
    )
    r = client.post(
        "/ai/free-router/v1/chat/completions",
        json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert r.status_code == 503
    assert r.json()["error"]["code"] == 503


def test_engine_uses_free_router_for_groq_active(monkeypatch):
    from studio.ai import engine as eng

    monkeypatch.setattr(
        eng,
        "get_active_provider",
        lambda: type(
            "P",
            (),
            {
                "id": "groq",
                "get_status": lambda self: type(
                    "S",
                    (),
                    {"connected": True, "can_rewrite": True, "detail": ""},
                )(),
            },
        )(),
    )

    called = {"n": 0}

    def fake_failover(req):
        called["n"] += 1
        return RewriteResult(
            ok=True,
            subject=req.subject,
            body=req.body,
            provider_id="openrouter",
            model="openrouter/free",
        )

    monkeypatch.setattr(
        "studio.ai.free_router.rewrite_with_failover", fake_failover
    )
    out = eng.rewrite_draft(_req())
    assert called["n"] == 1
    assert out.ok
    assert out.provider_id == "openrouter"
