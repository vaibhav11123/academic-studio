"""Remote MCP feasibility for Instinct-class agents (Streamable HTTP).

Research (2026-12-01, refreshed):
  - fal.ai documents Muse/Instinct adding MCP from chat
    (https://fal.ai/docs/documentation/setting-up/mcp/chat-agents).
  - Muse publishes Custom Connector chat prompts for arbitrary remote HTTPS MCP.
  - Instinct does not publish third-party setup, but community + Muse pattern show
    chat-add / Settings → MCP / Vault credentials work when a public URL exists.
  - Muse Code supports local stdio MCP in ``~/.config/muse/settings.json``.
  - Localhost alone is insufficient for cloud Instinct/Muse hosts — tunnel or host
    Streamable HTTP + bearer, then paste the connector prompt.

This module records honest dual-path status (local + remote-ready), not a permanent
BLOCKED wall.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from studio.ai.remote_http import (
    ensure_bearer_token,
    instinct_chat_prompt,
    muse_chat_prompt,
    public_mcp_url,
    smoke_http,
)


def feasibility_report() -> dict[str, Any]:
    http = smoke_http()
    pub = public_mcp_url()
    token = ensure_bearer_token()
    remote_status = "READY" if pub else "NEEDS_PUBLIC_URL"
    return {
        "instinct": {
            "status": remote_status,
            "reason": (
                "Remote Instinct/Muse connect via Streamable HTTP + bearer. "
                + (
                    f"Public URL set: {pub}"
                    if pub
                    else "Set ASTUDIO_MCP_PUBLIC_URL (ngrok/cloudflared/hosted Studio) then paste the chat prompt."
                )
            ),
            "docs": "https://meta-models.github.io/muse-code-sdk/next/guides/extend/mcp-servers/",
            "muse_docs": "https://meta-models.github.io/muse-code-sdk/next/guides/extend/mcp-servers/",
            "chat_prompt": instinct_chat_prompt(pub or "https://YOUR_PUBLIC_HOST/mcp"),
            "muse_chat_prompt": muse_chat_prompt(pub or "https://YOUR_PUBLIC_HOST/mcp"),
            "bearer_token_last4": token[-4:] if token else None,
            "tunnel_command": (
                "astudio mcp serve --http --remote\n"
                "npx --yes cloudflared tunnel --url http://127.0.0.1:8787"
            ),
            "next_human_step": (
                "Paste chat_prompt into Instinct (or muse_chat_prompt into Muse), "
                "enter bearer token from `astudio connect instinct --show-token` "
                "in the secure credentials / Vault form, approve."
                if pub
                else "Run `astudio mcp serve --http --remote`, tunnel with "
                "`npx --yes cloudflared tunnel --url http://127.0.0.1:8787`, "
                "export ASTUDIO_MCP_PUBLIC_URL=https://…/mcp, "
                "re-run `astudio connect instinct --show-token`."
            ),
        },
        "claude_remote": {
            "status": "READY" if pub else "NEEDS_PUBLIC_URL",
            "reason": "Same Streamable HTTP URL works as a Claude custom connector.",
            "docs": "https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp",
        },
        "local_streamable_http": http,
        "local_muse_stdio": {
            "status": "available",
            "note": "astudio connect instinct writes Muse Code settings.json stdio entry.",
        },
    }


def smoke() -> dict[str, Any]:
    """Controlled local check + dual-path Instinct status."""
    return feasibility_report()


# Lazy back-compat: older imports read FEASIBILITY["instinct"]["status"]
class _FeasibilityProxy(dict):
    def __getitem__(self, key):  # type: ignore[override]
        self.clear()
        self.update(feasibility_report())
        return dict.__getitem__(self, key)

    def get(self, key, default=None):  # type: ignore[override]
        self.clear()
        self.update(feasibility_report())
        return dict.get(self, key, default)


FEASIBILITY: dict[str, Any] = _FeasibilityProxy()


def main() -> None:
    if "--smoke" in sys.argv:
        report = smoke()
        print(json.dumps(report, indent=2))
        return
    print(json.dumps(feasibility_report(), indent=2))
    print("Use --smoke for controlled Streamable HTTP capability check.")
    print("Remote LIVE still needs a public URL + human chat approval in Instinct/Muse.")


if __name__ == "__main__":
    main()
