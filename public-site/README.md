# Academic Studio public site

Static homepage, privacy policy, and terms for Google OAuth verification and product links.

## Local preview

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

Open `http://127.0.0.1:8765/`.

## Publish

Deploy via GitHub Actions Pages from the public `academic-studio` repo (`public-site/` artifact). Canonical:

| Field | URL |
| --- | --- |
| Application home page | `https://vaibhav11123.github.io/academic-studio/` |
| Privacy | `https://vaibhav11123.github.io/academic-studio/privacy.html` |
| Terms | `https://vaibhav11123.github.io/academic-studio/terms.html` |
| Install | `https://vaibhav11123.github.io/academic-studio/install/` |
| MCP | `https://vaibhav11123.github.io/academic-studio/mcp/` |
| MCP Registry | `https://registry.modelcontextprotocol.io/?q=academic-studio` |

Ops docs in the repo: `docs/PYPI_PUBLISH.md`, `docs/MCP_REGISTRY.md`, `docs/METRICS.md`, `docs/LAUNCH_GATES.md`.

Keep `https://vaibhav11123.github.io/academicstudio/` until OAuth consents are migrated.
