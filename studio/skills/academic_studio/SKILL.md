---
name: academic-studio
description: Use Academic Studio MCP/CLI tools for faculty discovery, evidence-bound drafts, and human-approved correspondence. Never send mail without review.
---

# Academic Studio agent skill

## Prefer these tools

1. `astudio doctor` / MCP `get_health` + `get_capabilities`
2. `discover_researchers` / `astudio discover`
3. `get_professor_brief` / `astudio researcher`
4. `generate_evidence_bound_draft` then `validate_draft_evidence`
5. `create_review_request` — wait for human approval before any send

## Rules

- Do not bypass the outbox / approval boundary.
- Do not invent paper URLs or funding claims.
- Free path uses synthetic + workspace library + OpenAlex; GFI is licensed separately.
- Instinct/Muse: `astudio connect instinct` (local Muse stdio + remote chat paste). Remote needs `ASTUDIO_MCP_PUBLIC_URL` + `astudio mcp serve --http --remote`. Never claim LIVE without a client transcript.
