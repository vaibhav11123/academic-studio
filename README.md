<div align="center">

# Academic Studio

**Find the right professors. Write letters that cite their real work. Send only what you approve.**

A free, open-source workstation for students applying to research internships, master's and PhD positions abroad. Runs on your own computer. Your CV and your drafts stay with you.

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-1f6f55.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-1f6f55.svg)
![Local first](https://img.shields.io/badge/data-stays%20on%20your%20machine-1f6f55.svg)
![MCP](https://img.shields.io/badge/MCP-registry-live-1f6f55.svg)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.vaibhav11123%2Facademic--studio-1f6f55.svg)](https://registry.modelcontextprotocol.io/?q=academic-studio)

![Academic Studio: an evidence-bound letter, ready to approve](docs/img/18-evidence-draft.png)

<sub>Captured from the running app with a sample student and fictional faculty.</sub>

</div>

## Why

Writing to professors in another country is slow and easy to get wrong. You do not know who is taking students, generic letters get ignored, and a letter that mentions a paper the professor never wrote ends your chance.

Academic Studio keeps the loop short and honest:

1. **Collect** your CV and confirm the facts it found.
2. **Discover** researchers from your own list, a spreadsheet, or public sources.
3. **Prepare** a letter where every sentence about the professor cites a source you can see.
4. **Approve** the exact text. Changing the recipient, subject or body clears the approval.
5. **Send** from your own email, then track follow-ups.

Nothing is sent without your approval. No invented publications, no promised openings.

<!-- mcp-name: io.github.vaibhav11123/academic-studio -->

## Quickstart

Python 3.11 or newer. Prefer a git checkout until the first PyPI upload lands ([docs/PYPI_PUBLISH.md](docs/PYPI_PUBLISH.md)).

```bash
git clone https://github.com/vaibhav11123/academic-studio.git
cd academic-studio
python3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .

astudio doctor          # checks your install
python -m studio        # opens the app at http://127.0.0.1:8765
```

After PyPI is live: `uvx academic-studio` or `uv tool install academic-studio`.

A few sample researchers are bundled so you can try the whole flow before adding real data.

## Screenshots

| Directory | Researcher brief |
|---|---|
| ![Directory](docs/img/22-directory.png) | ![Researcher](docs/img/16-researcher.png) |
| **Evidence-bound letter** | **Spreadsheet import** |
| ![Letter with evidence](docs/img/18-evidence-draft.png) | ![Import](docs/img/14-import.png) |

## Use it from your AI assistant (MCP)

Listed on the [MCP Registry](https://registry.modelcontextprotocol.io/?q=academic-studio) as `io.github.vaibhav11123/academic-studio`. Local stdio is the supported path; Claude Desktop can also load the [`.mcpb` Release asset](https://github.com/vaibhav11123/academic-studio/releases/tag/v0.1.0).

```bash
astudio connect cursor      # or: claude, codex, vscode
astudio mcp serve           # stdio
```

Tokens are masked in the UI. Show one only when you ask for it, and keep it out of chat.

## How it fits together

![Architecture](docs/img/20-architecture.svg)

The CLI, the web app and the MCP server call one shared core. Profile, researchers, drafts and the send ledger live in a local SQLite workspace.

## Trust and privacy

- Local first. Your workspace is a folder on your machine, with backup and restore in the app.
- Approve before send. The approved text is the text that goes out.
- Gmail access, if you use it, is limited to sending the letters you approve.
- Privacy: https://vaibhav11123.github.io/academic-studio/privacy.html
- Terms: https://vaibhav11123.github.io/academic-studio/terms.html
- Security issues: see [SECURITY.md](SECURITY.md).

## Current limits

- PyPI upload is owner-gated (Trusted Publisher pending; see [docs/PYPI_PUBLISH.md](docs/PYPI_PUBLISH.md)). Install from git until the first upload.
- The bundled practice set is small (3 fictional researchers). Import a CSV or Excel file for more.
- The letter template is a starting point. Edit it before you approve.
- Live research enrichment uses public sources and may be sparse for some fields.

## Docs and contributing

[CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) · [SECURITY.md](SECURITY.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [docs/LAUNCH_GATES.md](docs/LAUNCH_GATES.md) · [docs/MCP_REGISTRY.md](docs/MCP_REGISTRY.md) · [docs/METRICS.md](docs/METRICS.md) (`astudio metrics channels`)

## Licence

Apache 2.0. See [LICENSE](LICENSE).
