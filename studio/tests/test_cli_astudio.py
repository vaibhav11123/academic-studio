"""CLI P0 tests — Typer commands over shared core."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from studio.cli.main import app

runner = CliRunner()


def test_discover_json():
    r = runner.invoke(app, ["--json", "discover", "distributed", "--limit", "3"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["ok"] is True
    assert data["results"]
    assert all(row.get("source") != "gfi" for row in data["results"])


def test_discover_json_after_subcommand():
    """First-time README pattern: flags after the verb must work."""
    r = runner.invoke(app, ["discover", "distributed", "--json", "--limit", "3"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["ok"] is True
    assert data["results"]
    assert any(
        "Example" in (row.get("name") or "")
        or "distributed" in " ".join(row.get("topics") or []).lower()
        or str(row.get("id") or "").startswith("workspace:")
        or row.get("source") in {"synthetic", "workspace"}
        for row in data["results"]
    )


def test_init_positional_path(tmp_path: Path):
    target = tmp_path / "ws"
    r = runner.invoke(app, ["init", str(target)])
    assert r.exit_code == 0, r.output
    assert (target / "README.txt").exists()


def test_doctor_json():
    r = runner.invoke(app, ["--json", "doctor"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["ok"] is True
    names = {c["name"] for c in data["checks"]}
    assert "no_gfi_in_oss" in names
    assert "mcp_tools" in names


def test_connect_cursor_preserves_other_servers(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / ".cursor" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(
        json.dumps({"mcpServers": {"other": {"command": "echo", "args": ["hi"]}}}),
        encoding="utf-8",
    )
    r = runner.invoke(app, ["--json", "connect", "cursor"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["status"] in {"CONTROLLED TEST PASS", "LIVE PASS"}
    written = json.loads(cfg.read_text(encoding="utf-8"))
    assert "other" in written["mcpServers"]
    assert "academic-studio" in written["mcpServers"]
    assert (tmp_path / ".cursor" / "mcp.json.astudio.bak").exists() or cfg.with_suffix(
        ".json.astudio.bak"
    ).exists() or list(cfg.parent.glob("*.bak"))


def test_connect_instinct_wires_local(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("ASTUDIO_MCP_PUBLIC_URL", raising=False)
    r = runner.invoke(app, ["--json", "connect", "instinct"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["status"] == "CONTROLLED TEST PASS"
    assert data["ok"] is True
    assert data["remote_status"] == "NEEDS_PUBLIC_URL"
    assert "chat_prompt" in data
    muse = Path(data["muse_local"]["path"])
    assert muse.exists()
    written = json.loads(muse.read_text(encoding="utf-8"))
    assert written["schema_version"] == 1
    assert "academic-studio" in written["mcpServers"]


def test_draft_creates_review():
    r = runner.invoke(
        app,
        [
            "--json",
            "draft",
            "demo-ada-chen",
            "--name",
            "Alex",
            "--evidence",
            "consensus coursework",
        ],
    )
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["ok"] is True
    assert data["review"]["state"] == "pending_human_approval"


def test_data_coverage_no_gfi():
    r = runner.invoke(app, ["--json", "data", "coverage"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["gfi_bundled_in_oss"] is False


def test_mcp_tools_list():
    r = runner.invoke(app, ["--json", "mcp", "tools"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    names = {t["name"] for t in data["tools"]}
    assert "discover_researchers" in names
