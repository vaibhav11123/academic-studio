# Client integrations

One-step connect helpers live in `astudio connect …` (`studio/cli/connect_clients.py`).

| Client | Status | Command |
| --- | --- | --- |
| Cursor | Qualified local MCP merge | `astudio connect cursor` |
| Claude | Qualified local MCP; `.mcpb` on Release `v0.1.0` + MCP Registry | `astudio connect claude` |
| VS Code | Qualified local MCP merge | `astudio connect vscode` |
| Codex | Qualified when CLI present | `astudio connect codex` |
| Instinct | Feasibility — not LIVE | `astudio connect instinct` |
| ChatGPT | Experimental | see `/connect/chatgpt/` |

Do not advertise client compatibility without end-to-end qualification evidence.
