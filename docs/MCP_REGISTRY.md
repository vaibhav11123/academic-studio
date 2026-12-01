# MCP Registry

Official server name: `io.github.vaibhav11123/academic-studio`  
Listing: https://registry.modelcontextprotocol.io/?q=academic-studio  
Metadata: repository root `server.json`  
README ownership marker: `<!-- mcp-name: io.github.vaibhav11123/academic-studio -->`

## Current status

| Item | State |
| --- | --- |
| Registry entry `0.1.0` | **Active** (published via GitHub OIDC) |
| Package type | `mcpb` on GitHub Release `v0.1.0` |
| PyPI package entry in `server.json` | Present in repo; stripped at publish time until the project exists on PyPI |
| Workflow | `.github/workflows/publish-mcp-registry.yml` (tag `v*` / workflow_dispatch) |

## Install / connect paths

```bash
# From source or (after PyPI) from the installed package:
astudio connect cursor    # or claude, vscode, codex
astudio mcp serve         # stdio

# Claude Desktop bundle asset:
# https://github.com/vaibhav11123/academic-studio/releases/download/v0.1.0/AcademicStudio.mcpb
```

## Republish

1. Bump `version` in `pyproject.toml` / `server.json`.
2. Tag `vX.Y.Z` (or dispatch the workflow).
3. Workflow rebuilds `.mcpb`, updates SHA, attaches the Release asset, validates, and publishes.

After PyPI is live, the same workflow keeps the `pypi` package block so clients can install via `uvx`.
