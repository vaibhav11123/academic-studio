"""Instinct/Muse remote MCP bridge — local HTTP + connect wiring (no live Instinct)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _local_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_FORCE_LOCAL_SECRETS", "1")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("ASTUDIO_MCP_PUBLIC_URL", raising=False)


def test_bearer_middleware_rejects_and_accepts():
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from studio.ai.remote_http import bearer_middleware, ensure_bearer_token

    async def mcp_ok(_request):
        return JSONResponse({"ok": True})

    inner = Starlette(routes=[Route("/mcp", mcp_ok, methods=["POST"])])
    token = ensure_bearer_token(rotate=True)
    app = bearer_middleware(inner, token)
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
    bad = client.post("/mcp", json={})
    assert bad.status_code == 401
    ok = client.post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True


def test_connect_instinct_ready_with_public_url(monkeypatch, tmp_path):
    monkeypatch.setenv("ASTUDIO_MCP_PUBLIC_URL", "https://example.test/mcp")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    from studio.cli import connect_clients

    result = connect_clients.connect_instinct()
    assert result["ok"] is True
    assert result["remote_status"] == "READY"
    assert result["remote_ready"] is True
    assert "https://example.test/mcp" in result["chat_prompt"]
    muse = Path(result["muse_local"]["path"])
    assert muse.exists()


def test_feasibility_not_permanently_blocked():
    from studio.ai.remote_mcp_poc import smoke

    rep = smoke()
    assert rep["instinct"]["status"] != "BLOCKED"
    assert "Add the Academic Studio MCP server" in rep["instinct"]["chat_prompt"]
