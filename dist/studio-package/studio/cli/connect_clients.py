"""Register Academic Studio MCP with compatible AI clients.

Uses official mechanisms where documented:
  - Claude Code: `claude mcp add --transport stdio ... -- <cmd> <args>`
  - Codex: `codex mcp add -- <cmd> <args>` → ~/.codex/config.toml
  - Cursor / VS Code: merge into mcp.json without wiping unrelated servers
  - Instinct/Muse: local Muse Code stdio + remote Streamable HTTP chat connector

Never logs secrets. Preserves existing MCP entries for other servers.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from studio.ai.mcp_server import call_tool

SERVER_NAME = "academic-studio"


def python_launcher() -> tuple[str, list[str]]:
    """Command + args to run the local MCP stdio server."""
    return sys.executable, ["-m", "studio.ai.mcp_server"]


def verify_mcp_tools() -> dict[str, Any]:
    health = call_tool("get_health")
    caps = call_tool("get_capabilities")
    disc = call_tool("discover_researchers", {"query": "distributed", "limit": 1})
    return {
        "ok": bool(health.get("ok") and caps.get("tools") and disc.get("results")),
        "health": health,
        "tool_count": len(caps.get("tools") or []),
        "discover_n": len(disc.get("results") or []),
    }


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    bak = path.with_suffix(path.suffix + ".astudio.bak")
    bak.write_bytes(path.read_bytes())
    return bak


def _merge_mcp_json(path: Path, entry: dict[str, Any]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
        data["mcpServers"] = servers
    preserved = SERVER_NAME in servers
    servers[SERVER_NAME] = entry
    _backup(path)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {"path": str(path), "replaced_existing": preserved, "other_servers": [k for k in servers if k != SERVER_NAME]}


def connect_cursor(project_dir: Path | None = None) -> dict[str, Any]:
    root = project_dir or Path.cwd()
    path = root / ".cursor" / "mcp.json"
    cmd, args = python_launcher()
    meta = _merge_mcp_json(path, {"command": cmd, "args": args})
    verify = verify_mcp_tools()
    return {
        "ok": verify["ok"],
        "client": "cursor",
        "method": "mcp.json merge",
        "status": "CONTROLLED TEST PASS" if verify["ok"] else "FAIL",
        "config": meta,
        "verify": verify,
        "prompt": 'Open Cursor and ask: "Use Academic Studio to find research opportunities that match my background."',
    }


def connect_vscode(project_dir: Path | None = None) -> dict[str, Any]:
    root = project_dir or Path.cwd()
    # VS Code Copilot MCP commonly uses .vscode/mcp.json in recent builds
    path = root / ".vscode" / "mcp.json"
    cmd, args = python_launcher()
    meta = _merge_mcp_json(path, {"command": cmd, "args": args})
    verify = verify_mcp_tools()
    return {
        "ok": verify["ok"],
        "client": "vscode",
        "method": "mcp.json merge",
        "status": "CONTROLLED TEST PASS" if verify["ok"] else "FAIL",
        "config": meta,
        "verify": verify,
        "note": "Confirm against your VS Code / Copilot MCP docs if the path differs.",
        "prompt": "Open VS Code Copilot Chat and invoke Academic Studio tools.",
    }


def connect_claude_code(*, use_cli: bool = True) -> dict[str, Any]:
    cmd, args = python_launcher()
    claude = shutil.which("claude")
    if use_cli and claude:
        proc = subprocess.run(
            [
                claude,
                "mcp",
                "add",
                "--transport",
                "stdio",
                "--scope",
                "user",
                SERVER_NAME,
                "--",
                cmd,
                *args,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        verify = verify_mcp_tools()
        return {
            "ok": proc.returncode == 0 and verify["ok"],
            "client": "claude",
            "method": "claude mcp add",
            "status": "LIVE PASS" if proc.returncode == 0 and verify["ok"] else (
                "CONTROLLED TEST PASS" if verify["ok"] else "FAIL"
            ),
            "cli_exit": proc.returncode,
            "cli_stdout": (proc.stdout or "")[:500],
            "cli_stderr": (proc.stderr or "")[:500],
            "verify": verify,
            "prompt": 'Open Claude and ask: "Use Academic Studio to find research opportunities that match my background."',
        }
    # Fallback: write user-level hint file without claiming LIVE
    home = Path.home() / ".claude"
    home.mkdir(parents=True, exist_ok=True)
    hint = home / "academic_studio_mcp_hint.json"
    hint.write_text(
        json.dumps(
            {
                "mcpServers": {
                    SERVER_NAME: {"command": cmd, "args": args}
                },
                "install": f'claude mcp add --transport stdio --scope user {SERVER_NAME} -- {cmd} {" ".join(args)}',
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    verify = verify_mcp_tools()
    return {
        "ok": verify["ok"],
        "client": "claude",
        "method": "hint file (claude CLI not on PATH)",
        "status": "BLOCKED" if not claude else "CONTROLLED TEST PASS",
        "hint_path": str(hint),
        "verify": verify,
        "blocker": None if claude else "Install Claude Code CLI, then re-run: astudio connect claude",
        "prompt": 'Open Claude and ask: "Use Academic Studio to find research opportunities that match my background."',
    }


def connect_codex() -> dict[str, Any]:
    cmd, args = python_launcher()
    codex = shutil.which("codex")
    if codex:
        proc = subprocess.run(
            [codex, "mcp", "add", SERVER_NAME, "--", cmd, *args],
            capture_output=True,
            text=True,
            timeout=60,
        )
        verify = verify_mcp_tools()
        return {
            "ok": proc.returncode == 0 and verify["ok"],
            "client": "codex",
            "method": "codex mcp add",
            "status": "LIVE PASS" if proc.returncode == 0 and verify["ok"] else (
                "CONTROLLED TEST PASS" if verify["ok"] else "FAIL"
            ),
            "cli_exit": proc.returncode,
            "cli_stdout": (proc.stdout or "")[:500],
            "cli_stderr": (proc.stderr or "")[:500],
            "verify": verify,
        }
    # Fallback merge into ~/.codex/config.toml is fragile without a TOML lib — write snippet
    cfg_dir = Path.home() / ".codex"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    snippet = cfg_dir / "academic_studio_mcp_snippet.toml"
    snippet.write_text(
        f'[mcp_servers.{SERVER_NAME}]\n'
        f'command = "{cmd}"\n'
        f"args = {json.dumps(args)}\n",
        encoding="utf-8",
    )
    verify = verify_mcp_tools()
    return {
        "ok": verify["ok"],
        "client": "codex",
        "method": "snippet (codex CLI not on PATH)",
        "status": "BLOCKED",
        "snippet_path": str(snippet),
        "verify": verify,
        "blocker": "Install Codex CLI, then re-run: astudio connect codex",
    }


def connect_instinct(*, show_token: bool = False) -> dict[str, Any]:
    """Dual-path Instinct/Muse moat: local Muse Code stdio + remote HTTP connector paste."""
    from studio.ai.muse_local import merge_muse_stdio
    from studio.ai.remote_http import ensure_bearer_token, public_mcp_url
    from studio.ai.remote_mcp_poc import smoke

    report = smoke()
    verify = verify_mcp_tools()
    muse_meta = merge_muse_stdio()
    token = ensure_bearer_token()
    pub = public_mcp_url()
    instinct = report.get("instinct") or {}
    remote_ready = bool(pub) and bool(verify.get("ok"))
    local_ok = bool(verify.get("ok")) and bool(
        (report.get("local_streamable_http") or {}).get("ok")
    )
    status = (
        "CONTROLLED TEST PASS"
        if local_ok
        else ("FAIL" if not verify.get("ok") else "NEEDS_PUBLIC_URL")
    )
    tunnel_cmd = (
        "astudio mcp serve --http --remote  # then in another terminal:\n"
        "npx --yes cloudflared tunnel --url http://127.0.0.1:8787\n"
        "export ASTUDIO_MCP_PUBLIC_URL=https://YOUR_TUNNEL_HOST/mcp\n"
        "astudio connect instinct --show-token"
    )
    # Local wiring always succeeds when tools verify — remote LIVE still needs human chat.
    out: dict[str, Any] = {
        "ok": local_ok,
        "client": "instinct",
        "method": "muse stdio + remote Streamable HTTP chat connector",
        "status": status,
        "remote_status": instinct.get("status"),
        "remote_ready": remote_ready,
        "feasibility": instinct,
        "docs": instinct.get("muse_docs")
        or "https://meta-models.github.io/muse-code-sdk/next/guides/extend/mcp-servers/",
        "local_http": report.get("local_streamable_http"),
        "muse_local": muse_meta,
        "verify": verify,
        "bearer_token_last4": token[-4:] if token else None,
        "public_url": pub,
        "chat_prompt": instinct.get("chat_prompt"),
        "muse_chat_prompt": instinct.get("muse_chat_prompt"),
        "serve": "astudio mcp serve --http --remote",
        "tunnel_command": tunnel_cmd,
        "prompt": (
            "Local Muse Code MCP is wired. For Instinct/Muse cloud: "
            + (
                "paste chat_prompt into Instinct (or muse_chat_prompt into Muse), "
                "enter the bearer token in Vault/secure credentials (never into chat). "
                "Reveal the token with: astudio connect instinct --show-token"
                if pub
                else "1) `astudio mcp serve --http --remote`  "
                "2) tunnel with `npx --yes cloudflared tunnel --url http://127.0.0.1:8787`  "
                "3) `export ASTUDIO_MCP_PUBLIC_URL=https://YOUR_HOST/mcp`  "
                "4) `astudio connect instinct --show-token`"
            )
        ),
        "live_note": (
            "Do not claim Instinct LIVE PASS without a real client transcript "
            "showing tools listed after chat approval."
        ),
    }
    if show_token:
        out["bearer_token"] = token
        out["show_token"] = True
    else:
        out["show_token_hint"] = "Re-run: astudio connect instinct --show-token"
    return out


CONNECTORS = {
    "claude": connect_claude_code,
    "codex": connect_codex,
    "cursor": connect_cursor,
    "vscode": connect_vscode,
    "instinct": connect_instinct,
}


def connect(client: str, **kwargs: Any) -> dict[str, Any]:
    key = client.strip().lower()
    if key not in CONNECTORS:
        return {
            "ok": False,
            "error": "unknown_client",
            "message": f"Unknown client {client!r}. Choose: {', '.join(sorted(CONNECTORS))}",
            "status": "FAIL",
        }
    fn = CONNECTORS[key]
    if key in {"cursor", "vscode"}:
        project_dir = kwargs.get("project_dir")
        if project_dir is not None and not isinstance(project_dir, Path):
            project_dir = Path(project_dir)
        return fn(project_dir)
    if key == "instinct":
        return fn(show_token=bool(kwargs.get("show_token")))
    return fn()
