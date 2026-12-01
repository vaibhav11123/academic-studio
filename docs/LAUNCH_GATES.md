# Public launch qualification (14 gates)

Amended MCP/CLI-first GTM tracker. Unchecked / partial ≠ unimplemented claim.

| # | Gate | Status |
| --- | --- | --- |
| 1 | Public export passes disclosure audit | Partial — allowlist `studio/oss_rc/export_public_tree.sh` + `packaging_scan` on source and artifacts; continue hardening |
| 2 | No obsolete paid-software pricing | Code/products Studio `$0`; scrub remaining private `prod_qual` trackers that still say `$39.99` |
| 3 | Free discovery works with actual public data | Partial — OpenAlex/public providers + BYO + labelled synthetic; keep live task evidence per release |
| 4 | CLI performs real academic tasks | CI: `astudio discover` + `astudio doctor`; operator metrics: `astudio metrics channels` |
| 5 | Local MCP passes real-client testing | CI: `verify_mcp_tools`; desktop client E2E still manual |
| 6 | One-step connection paths qualified | `astudio connect` helpers + site `/connect/*`; Instinct experimental / not LIVE |
| 7 | PyPI package built and independently tested | Wheels built+attached on tags; **pending Trusted Publisher registered**; upload waits on `ENABLE_PYPI_PUBLISH` + Environment `pypi` |
| 8 | MCP Bundle built and independently tested | `AcademicStudio.mcpb` on GitHub Release `v0.1.0` |
| 9 | MCP Registry metadata prepared | **Published** `io.github.vaibhav11123/academic-studio@0.1.0` |
| 10 | Instinct feasibility verdict documented | `/docs/instinct-feasibility/` — not advertised LIVE |
| 11 | Public website and privacy pages verified | Pages Actions deploy `public-site/`; `/`, `/install/`, `/mcp/`, privacy/terms live |
| 12 | Public CI and release workflows verified | CI: packaging_scan + doctor + MCP/CLI smoke + dist/mcpb; PyPI upload gated |
| 13 | Private data and operator tooling preserved | Private monorepo remains vault; GFI/indexes/caches stay private |
| 14 | Owner approves irreversible publication | MCP Registry live; first PyPI upload still owner-gated |

## Locked product rules (amendments)

- Academic Studio software is free (Apache 2.0). No Studio `$39.99` fee.
- Global Faculty Intelligence is the separately licensed commercial data product.
- Primary customer journey: `uvx academic-studio` / native MCP connect — git clone is developer verification only.
- Google OAuth must not block MCP/CLI launch; unqualified mail stays experimental.
- Do not rearrange working modules solely to match a logical tree diagram.

## Ops docs

- [PYPI_PUBLISH.md](PYPI_PUBLISH.md)
- [MCP_REGISTRY.md](MCP_REGISTRY.md)
- [METRICS.md](METRICS.md)
