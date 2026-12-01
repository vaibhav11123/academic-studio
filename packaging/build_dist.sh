#!/usr/bin/env bash
# Build reproducible sdist + wheel for Academic Studio (does not publish).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${ROOT}/.venv/bin/python"
if [ ! -x "$PY" ]; then PY="$(command -v python3 || command -v python)"; fi
"$PY" -m pip install -q build
rm -rf dist build *.egg-info
"$PY" -m build
"$PY" -m studio.packaging_scan dist
echo "Artifacts:"
ls -la dist
sha256sum dist/* > dist/SHA256SUMS.txt
cat dist/SHA256SUMS.txt
