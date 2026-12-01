"""Wire Academic Studio into Muse Code local settings (stdio MCP).

Muse Code reads ``~/.config/muse/settings.json`` (or ``$XDG_CONFIG_HOME/muse``).
This is the *local* half of the Instinct/Muse moat — remote chat agents still need
Streamable HTTP + a public URL (see ``studio.ai.remote_http``).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

SERVER_NAME = "academic-studio"


def muse_settings_path() -> Path:
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    if xdg:
        return Path(xdg) / "muse" / "settings.json"
    return Path.home() / ".config" / "muse" / "settings.json"


def merge_muse_stdio(path: Path | None = None) -> dict[str, Any]:
    path = path or muse_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            bak = path.with_suffix(path.suffix + ".astudio.bak")
            bak.write_bytes(path.read_bytes())
            data = {}
    data["schema_version"] = int(data.get("schema_version") or 1)
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
        data["mcpServers"] = servers
    replaced = SERVER_NAME in servers
    servers[SERVER_NAME] = {
        "type": "stdio",
        "command": sys.executable,
        "args": ["-m", "studio.ai.mcp_server"],
        "cwd": str(Path.cwd()),
        "required": False,
    }
    bak = path.with_suffix(path.suffix + ".astudio.bak")
    if path.exists() and not bak.exists():
        bak.write_bytes(path.read_bytes())
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {
        "path": str(path),
        "replaced_existing": replaced,
        "other_servers": [k for k in servers if k != SERVER_NAME],
    }
