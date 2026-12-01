#!/usr/bin/env bash
# Build a Claude Desktop MCP Bundle (.mcpb) from the local package (does not publish).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
OUT_DIR="$ROOT/dist"
STAGE="$OUT_DIR/mcpb-stage"
mkdir -p "$OUT_DIR"
rm -rf "$STAGE"
mkdir -p "$STAGE"

VERSION="$(python3 - <<'PY'
import tomllib
from pathlib import Path
print(tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"])
PY
)"

cat > "$STAGE/manifest.json" <<EOF
{
  "manifest_version": "0.2",
  "name": "academic-studio",
  "display_name": "Academic Studio",
  "version": "${VERSION}",
  "description": "Local academic discovery, drafting, and approve-before-send outreach tools via MCP.",
  "author": {
    "name": "Vaibhav Singh",
    "email": "vaibhavsinghiitd28@gmail.com"
  },
  "license": "Apache-2.0",
  "repository": {
    "type": "git",
    "url": "https://github.com/vaibhav11123/academic-studio"
  },
  "server": {
    "type": "python",
    "entry_point": "studio.ai.mcp_server",
    "mcp_config": {
      "command": "python",
      "args": ["-m", "studio.ai.mcp_server"]
    }
  },
  "keywords": ["academic", "research", "mcp", "outreach"]
}
EOF

cat > "$STAGE/README.md" <<'EOF'
# Academic Studio MCP Bundle

Install via Claude Desktop extension UI when published, or use:

```bash
uv tool install academic-studio
astudio connect claude
```

Never paste bearer tokens into chat. Remote MCP is experimental until Instinct E2E qualification.
EOF

BUNDLE="$OUT_DIR/AcademicStudio.mcpb"
rm -f "$BUNDLE"
(
  cd "$STAGE"
  zip -qr "$BUNDLE" .
)
python3 -m studio.packaging_scan "$STAGE" || true
sha256sum "$BUNDLE" | tee -a "$OUT_DIR/SHA256SUMS.txt"
echo "Built $BUNDLE"
