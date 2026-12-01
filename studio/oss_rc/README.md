# Academic Studio

**Free, open-source academic intelligence** — CLI, local MCP, scrapers, campaign tooling, and a local workstation.  
**Apache 2.0.** Optional **Global Faculty Intelligence** (paid data package) activates into Studio; that fee is for the catalog, not the software.

Canonical site (when published): https://vaibhav11123.github.io/academic-studio/  
Privacy: https://vaibhav11123.github.io/academic-studio/privacy.html

## Customer paths (target)

```bash
uvx academic-studio
# or
uv tool install academic-studio
astudio doctor --json
astudio discover "scientific ML" --json
astudio connect cursor
astudio mcp serve
```

PyPI / MCP Registry publication is the P0 distribution goal. Until the package is live, use a git checkout:

```bash
git clone https://github.com/vaibhav11123/academic-studio.git
cd academic-studio
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
```

## What is free

- Academic Studio app + `astudio` CLI + local MCP
- Faculty scrapers / enrichment scripts (bring your own targets)
- Campaign / outreach engine (approve-before-send; compliance gates)
- Licence activation tooling for purchased catalogs (no issuer keys in git)
- Synthetic demos + BYO import + public academic APIs (OpenAlex and similar)

## What you buy (optional)

- Curated Global Faculty Intelligence catalog (Sheets and/or Studio-ready package)
- Signed / activated import into free Studio after purchase

## Connect an AI client

```bash
astudio connect claude
astudio connect cursor
astudio connect vscode
astudio connect instinct   # reveal token: --show-token (Vault only — never chat)
astudio mcp serve          # stdio
astudio mcp serve --http --remote   # Streamable HTTP for tunnels
```

## Security

See [SECURITY.md](SECURITY.md). Do not commit secrets, campaign ledgers, or purchased catalogs into forks.

## Licence

Apache 2.0 — see [LICENSE](LICENSE).
