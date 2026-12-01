# Public launch qualification (14 gates)

| # | Gate | Status |
| --- | --- | --- |
| 1 | Public export passes disclosure audit | Partial — allowlist exporter + packaging_scan; continue artifact hardening |
| 2 | No obsolete paid-software pricing | In progress — Studio free; scrub remaining docs |
| 3 | Free discovery works with actual public data | Partial — OpenAlex/public providers + synthetic; needs live task evidence per release |
| 4 | CLI performs real academic tasks | CI: `astudio discover` + doctor |
| 5 | Local MCP passes real-client testing | CI: `verify_mcp_tools`; client E2E still manual |
| 6 | One-step connection paths qualified | Cursor/Claude/VS Code helpers present; Instinct experimental |
| 7 | PyPI package built and independently tested | Wheel/sdist built+attached on tags; upload gated by `ENABLE_PYPI_PUBLISH` + Trusted Publisher (`docs/PYPI_PUBLISH.md`) |
| 8 | MCP Bundle built and independently tested | `AcademicStudio.mcpb` on GitHub Release `v0.1.0` |
| 9 | MCP Registry metadata prepared | **Published** `io.github.vaibhav11123/academic-studio@0.1.0` (mcpb) |
| 10 | Instinct feasibility verdict documented | `/docs/instinct-feasibility/` — not LIVE |
| 11 | Public website and privacy pages verified | Pages live; IA expanded |
| 12 | Public CI and release workflows verified | CI green path includes packaging + MCP/CLI smoke |
| 13 | Private data and operator tooling preserved | Private monorepo untouched as vault |
| 14 | Owner approves irreversible publication | MCP Registry published; PyPI still pending owner Trusted Publisher / token |

Unchecked / partial gates are not claims of completion.
