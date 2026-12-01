"""astudio doctor — diagnose install, MCP, workspace, data path honesty."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from typing import Any

from studio.ai.mcp_server import call_tool
from studio.cli.connect_clients import verify_mcp_tools
from studio.services.academic import get_dataset_coverage, get_health


def run_doctor() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, severity: str = "error") -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "severity": severity})

    add("python", sys.version_info >= (3, 11), f"{sys.version.split()[0]} (need >=3.11)")
    add("mcp_sdk", importlib.util.find_spec("mcp") is not None, "mcp package importable")
    add("typer", importlib.util.find_spec("typer") is not None, "typer importable")
    add("rich", importlib.util.find_spec("rich") is not None, "rich importable")

    health = get_health()
    add("core_health", bool(health.get("ok")), str(health))

    verify = verify_mcp_tools()
    add("mcp_tools", verify["ok"], f"tools={verify.get('tool_count')} discover={verify.get('discover_n')}")

    cov = get_dataset_coverage()
    add(
        "no_gfi_in_oss",
        cov.get("gfi_bundled_in_oss") is False,
        cov.get("free_path", ""),
    )

    # Fabrication guard
    bad = call_tool(
        "validate_draft",
        {"body": "See https://evil.example/x", "evidence_snippets": "https://example.edu/ok"},
    )
    add("faithfulness_guard", bool(bad.get("hard_fail")), "validate_draft blocks invented URLs")

    add("claude_cli", shutil.which("claude") is not None, "claude on PATH", severity="warn")
    add("codex_cli", shutil.which("codex") is not None, "codex on PATH", severity="warn")

    cwd = Path.cwd()
    add(
        "workspace_writable",
        os_access_write(cwd),
        str(cwd),
        severity="warn",
    )

    hard_fail = [c for c in checks if not c["ok"] and c["severity"] == "error"]
    return {
        "ok": not hard_fail,
        "status": "CONTROLLED TEST PASS" if not hard_fail else "FAIL",
        "checks": checks,
        "failed": [c["name"] for c in hard_fail],
    }


def os_access_write(path: Path) -> bool:
    try:
        probe = path / ".astudio_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False
