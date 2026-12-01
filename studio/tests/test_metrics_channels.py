"""Channel metrics CLI — PyPI + GitHub Release reporting (mocked HTTP)."""

from __future__ import annotations

import json
from typing import Any

from typer.testing import CliRunner

from studio.cli.main import app
from studio.cli import metrics_channels as mc

runner = CliRunner()


class _FakeResp:
    def __init__(self, status: int, payload: Any):
        self.status = status
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_collect_channel_metrics_not_on_pypi(monkeypatch):
    def fake_urlopen(req, timeout=20.0):  # noqa: ARG001
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "pypi.org/pypi/" in url:
            raise mc.urllib.error.HTTPError(url, 404, "Not Found", hdrs=None, fp=None)
        if "api.github.com" in url:
            return _FakeResp(
                200,
                [
                    {
                        "tag_name": "v0.1.0",
                        "name": "Academic Studio v0.1.0",
                        "published_at": "2026-12-01T15:31:00Z",
                        "html_url": "https://github.com/vaibhav11123/academic-studio/releases/tag/v0.1.0",
                        "assets": [
                            {
                                "name": "AcademicStudio.mcpb",
                                "download_count": 2,
                                "content_type": "application/octet-stream",
                                "browser_download_url": "https://example/AcademicStudio.mcpb",
                            }
                        ],
                    }
                ],
            )
        if "registry.modelcontextprotocol.io" in url:
            return _FakeResp(
                200,
                {
                    "servers": [
                        {
                            "server": {
                                "name": "io.github.vaibhav11123/academic-studio",
                                "version": "0.1.0",
                            },
                            "_meta": {
                                "io.modelcontextprotocol.registry/official": {
                                    "status": "active",
                                    "isLatest": True,
                                    "publishedAt": "2026-12-01T15:31:47Z",
                                }
                            },
                        }
                    ]
                },
            )
        raise AssertionError(url)

    monkeypatch.setattr(mc.urllib.request, "urlopen", fake_urlopen)
    report = mc.collect_channel_metrics()
    assert report["channels"]["pypi"]["live"] is False
    assert report["channels"]["pypi"]["downloads"]["available"] is False
    assert report["channels"]["github_releases"]["asset_download_total"] == 2
    assert report["channels"]["mcp_registry"]["listed"] is True
    assert "no in-app telemetry" in report["rollup"]["note"].lower()


def test_collect_channel_metrics_pypi_live(monkeypatch):
    def fake_urlopen(req, timeout=20.0):  # noqa: ARG001
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "pypi.org/pypi/" in url:
            return _FakeResp(200, {"info": {"version": "0.1.0"}})
        if "pypistats.org" in url:
            return _FakeResp(
                200,
                {"data": {"last_day": 1, "last_week": 7, "last_month": 30}},
            )
        if "api.github.com" in url:
            return _FakeResp(200, [])
        if "registry.modelcontextprotocol.io" in url:
            return _FakeResp(200, {"servers": []})
        raise AssertionError(url)

    monkeypatch.setattr(mc.urllib.request, "urlopen", fake_urlopen)
    report = mc.collect_channel_metrics()
    assert report["channels"]["pypi"]["live"] is True
    assert report["channels"]["pypi"]["downloads"]["last_week"] == 7
    assert report["rollup"]["pypi_last_week_downloads"] == 7


def test_cli_metrics_channels_json(monkeypatch):
    monkeypatch.setattr(
        "studio.cli.metrics_channels.collect_channel_metrics",
        lambda **kwargs: {
            "ok": True,
            "generated_at": "2026-12-01T00:00:00+00:00",
            "package": "academic-studio",
            "github_repo": "vaibhav11123/academic-studio",
            "channels": {"pypi": {"live": False}, "github_releases": {}, "mcp_registry": {}},
            "rollup": {"note": "No in-app telemetry."},
        },
    )
    result = runner.invoke(app, ["metrics", "channels", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert "No in-app telemetry" in payload["rollup"]["note"]
