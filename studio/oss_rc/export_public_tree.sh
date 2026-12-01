#!/usr/bin/env bash
# Allowlist-based public Academic Studio export (never flip the private monorepo).
# Ships full product CODE (studio, outreach, scrapers, live_ops, licensing tooling)
# and public-site. Excludes PII dumps, GFI binaries, keys, indexes, and operator vault.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-/tmp/academic-studio-public}"
rm -rf "$OUT"
mkdir -p "$OUT"
export ROOT OUT

PY_BIN="${ROOT}/.venv/bin/python"
if [ ! -x "$PY_BIN" ]; then
  PY_BIN="$(command -v python3 || command -v python)"
fi
PYTHONPATH="$ROOT" "$PY_BIN" <<'PY'
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

root = Path(os.environ["ROOT"])
out = Path(os.environ["OUT"])
out.mkdir(parents=True, exist_ok=True)

# Explicit allowlist of top-level trees / files to copy (then sanitize).
ALLOW_TOP = [
    "studio",
    "outreach",
    "faculty-scraper",
    "scraper_bridge",
    "public-site",
    "LICENSE",
    "pyproject.toml",
    "requirements.txt",
    "pytest.ini",
]

# Paths relative to OUT that must be deleted after copy (data/secrets/operator).
DENY_GLOBS = [
    "**/__pycache__/**",
    "**/*.pyc",
    "**/.pytest_cache/**",
    "**/*.egg-info/**",
    "**/academic_studio.egg-info/**",
    "**/.env",
    "**/.env.*",
    "**/prod_qual/**",
    "**/ZERO_COST*.md",
    "**/GROQ_PARTNER*.md",
    "**/MERCHANT_OUTREACH*.md",
    "**/HUMAN_SETUP_SESSION.md",
    "**/Academic_Studio_Global_Faculty_Intelligence*.xlsx",
    "**/GlobalResearch.xlsx",
    "**/Summer-2027-research-data*.zip",
    "**/cold_email_outreach*",
    "**/dev_issuer*",
    "**/packaging_identity_denylist.txt",
    "**/test_packaging_identity_denylist.py",
    "**/delivery_ledger.sqlite",
    "**/payment_events.jsonl",
    "**/license_store.json",
    "**/secrets.json",
    "faculty-scraper/data/**",
    "scraper_bridge/*.csv",
    "scraper_bridge/mx_cache.json",
    "scraper_bridge/*log*",
    "scraper_bridge/**/*.csv",
    "data/raw/**",
    "data/processed/**",
    "data/catalog/**",
    "**/vcr_cassettes/**",
    "**/*.sqlite",
    "**/*.sqlite3",
    "**/*embedding*.npy",
    "**/*embed*.npz",
    "**/faculty_fts*",
    "**/*.asdb",
    "**/*.aspkg",
    "**/live_capture/**",
]

SKIP_DIR_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    ".tox",
    ".mypy_cache",
    "site-packages",
}


def should_skip(path: Path) -> bool:
    return any(p in SKIP_DIR_NAMES for p in path.parts)


def copy_path(src: Path, dst: Path) -> None:
    if src.is_dir():
        if should_skip(src):
            return
        dst.mkdir(parents=True, exist_ok=True)
        for child in src.iterdir():
            if child.name in SKIP_DIR_NAMES:
                continue
            copy_path(child, dst / child.name)
    elif src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


for name in ALLOW_TOP:
    src = root / name
    if not src.exists():
        print(f"skip missing allowlist entry: {name}")
        continue
    copy_path(src, out / name)

# Remove denied patterns from the export.
for pattern in DENY_GLOBS:
    for path in out.glob(pattern):
        if path.is_file():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path, ignore_errors=True)

# Ensure faculty-scraper/data is absent (no placeholder under the forbidden path).
fs_data = out / "faculty-scraper" / "data"
if fs_data.exists():
    shutil.rmtree(fs_data, ignore_errors=True)
fs_root = out / "faculty-scraper"
if fs_root.is_dir():
    (fs_root / "DATA.md").write_text(
        "# Runtime data\n\nCreate a local `data/` directory for faculty dumps.\n"
        "No production CSVs ship in the public repository.\n",
        encoding="utf-8",
    )

# Example config instead of operator target list.
cfg = out / "config"
cfg.mkdir(parents=True, exist_ok=True)
(cfg / "target_companies.example.csv").write_text(
    "company,notes\nExample Corp,Replace with your own targets\n",
    encoding="utf-8",
)

# Root docs from OSS RC + expanded public README.
shutil.copy2(root / "studio" / "oss_rc" / "README.md", out / "README.md")
for name in ("SECURITY.md", "CONTRIBUTING.md", "SANITIZE_CHECKLIST.md"):
    src = root / "studio" / "oss_rc" / name
    if src.is_file():
        shutil.copy2(src, out / name)

# Keep exporter in public tree for reproducibility.
# (already under studio/oss_rc via studio copy)

# Bundled mini assets only.
bundled = out / "studio" / "data" / "bundled"
bundled.mkdir(parents=True, exist_ok=True)
for name in ("exclusions.txt", "README.md"):
    src = root / "studio" / "data" / "bundled" / name
    if src.is_file():
        shutil.copy2(src, bundled / name)

# CHANGELOG / CODE_OF_CONDUCT / server.json
(out / "CHANGELOG.md").write_text(
    "# Changelog\n\n## 0.1.0\n\n- Public Academic Studio preview: CLI, MCP, scrapers, campaign engine, free software.\n",
    encoding="utf-8",
)
(out / "CODE_OF_CONDUCT.md").write_text(
    "# Code of Conduct\n\nBe respectful. No harassment. Report security issues via SECURITY.md — not public issues for secrets.\n",
    encoding="utf-8",
)
(out / "server.json").write_text(
    json.dumps(
        {
            "name": "io.github.vaibhav11123/academic-studio",
            "description": "Academic Studio MCP — local research outreach tools (discover, draft, approve; never auto-send).",
            "repository": {"url": "https://github.com/vaibhav11123/academic-studio", "source": "github"},
            "version": "0.1.0",
            "packages": [
                {
                    "registry_name": "pypi",
                    "name": "academic-studio",
                    "version": "0.1.0",
                    "package_arguments": [
                        {"type": "positional", "value": "-m"},
                        {"type": "positional", "value": "studio.ai.mcp_server"},
                    ],
                    "runtime": "python",
                }
            ],
        },
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)

# CI + Pages (Actions deploy of public-site/ — cannot use branch /public-site source).
gh = out / ".github"
(gh / "workflows").mkdir(parents=True, exist_ok=True)
(gh / "ISSUE_TEMPLATE").mkdir(parents=True, exist_ok=True)
(gh / "workflows" / "ci.yml").write_text(
    """name: ci
on:
  push:
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - run: pip install -e ".[dev]"
      - run: pytest -q studio/tests -k "not prod_qual"
      - run: python -m studio.packaging_scan .
      - run: astudio doctor --json || python -m studio.cli doctor --json
""",
    encoding="utf-8",
)
(gh / "workflows" / "pages.yml").write_text(
    """name: pages
on:
  push:
    branches: [main]
    paths:
      - "public-site/**"
      - ".github/workflows/pages.yml"
  workflow_dispatch:
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: pages
  cancel-in-progress: true
jobs:
  deploy:
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: public-site
      - id: deployment
        uses: actions/deploy-pages@v4
""",
    encoding="utf-8",
)

# Scrub $39.99 software pricing leftovers in the export text.
for path in out.rglob("*"):
    if not path.is_file():
        continue
    if path.suffix.lower() not in {".md", ".html", ".py", ".txt", ".json", ".yml", ".yaml"}:
        continue
    if "prod_qual" in path.parts:
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        continue
    if "$39.99" not in text and "39.99" not in text:
        continue
    # Only rewrite customer-facing claims that price Studio software.
    new = text
    new = new.replace("Academic Studio ($39.99)", "Academic Studio (free)")
    new = new.replace("Academic Studio (software) — $39.99", "Academic Studio (software) — free")
    new = new.replace("Studio **$39.99**", "Studio **free**")
    new = new.replace("· Studio **$39.99**", "· Studio **free**")
    if new != text:
        path.write_text(new, encoding="utf-8")

# Identity denylist leak check (private file, if present).
deny_candidates = [
    root / "studio" / "packaging_identity_denylist.txt",
    Path.home() / ".config" / "academic-studio" / "packaging_identity_denylist.txt",
]
env_deny = (os.environ.get("STUDIO_PACKAGING_IDENTITY_DENYLIST") or "").strip()
if env_deny:
    deny_candidates.insert(0, Path(env_deny).expanduser())
deny = next((p for p in deny_candidates if p.is_file()), None)
# Public product is intentionally branded to the public GitHub owner / operator
# contact used on the live site. Do not treat those as accidental private leaks.
PUBLIC_IDENTITY_OK = {
    "vaibhav11123",
    "vaibhavsingh",
    "vaibhavsinghiitd28",
    "academic-studio",
    "academic-outreach.studio",
}
leaks: list[str] = []
if deny is not None:
    tokens = []
    for line in deny.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        tok = raw.replace("\\", "")
        if tok.lower() in PUBLIC_IDENTITY_OK or any(
            ok in tok.lower() for ok in PUBLIC_IDENTITY_OK
        ):
            continue
        tokens.append(tok)
    for path in out.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".zip", ".xlsx", ".pyc", ".so"}:
            continue
        try:
            blob = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        low = blob.lower()
        for tok in tokens:
            if tok.lower() in low:
                leaks.append(f"{path.relative_to(out)}:{tok}")
if leaks:
    raise SystemExit("operator identity leaked into export: " + ", ".join(leaks[:20]))

# Hard fail if GFI / PII artifacts remain.
forbidden_hits = []
for path in out.rglob("*"):
    if not path.is_file():
        continue
    rel = str(path.relative_to(out)).replace("\\", "/").lower()
    name = path.name.lower()
    if any(
        x in rel
        for x in (
            "faculty-scraper/data/",
            "data/raw/",
            "data/processed/",
            "data/catalog/",
            "globalresearch.xlsx",
            "global_faculty_intelligence",
            "cold_email_outreach",
            "final_verified_leads",
            "mx_cache.json",
            "delivery_ledger",
            "payment_events",
            "dev_issuer",
        )
    ):
        # allow example / documentation mentions in md only if not the binary
        if path.suffix.lower() in {".xlsx", ".csv", ".sqlite", ".zip", ".jsonl"} or name.endswith(".sqlite"):
            forbidden_hits.append(rel)
        elif name in {
            "mx_cache.json",
            "target_companies.csv",
            "final_verified_leads.csv",
            "og_final_verified_leads.csv",
            "converted_it_companies_deduplicated.csv",
        }:
            forbidden_hits.append(rel)
if forbidden_hits:
    raise SystemExit("forbidden artifacts in export: " + ", ".join(forbidden_hits[:30]))

# Require live_ops real module (full product), outreach, public-site.
for req in (
    out / "studio" / "live_ops.py",
    out / "outreach" / "campaign.py",
    out / "public-site" / "index.html",
    out / "public-site" / "privacy.html",
    out / "faculty-scraper" / "scripts",
    out / "scraper_bridge" / "staffspy_ingest.py",
):
    if not req.exists():
        raise SystemExit(f"required product path missing from export: {req}")

# live_ops must not be the closed stub
live = (out / "studio" / "live_ops.py").read_text(encoding="utf-8")
if "not_in_public_build" in live and "Public-build stub" in live:
    raise SystemExit("export still contains live_ops stub — full product required")

manifest = {
    "format": "academic-studio-public-export-v2",
    "allow_top": ALLOW_TOP,
    "notes": "Allowlist export; PII/GFI/keys excluded; software is free; GFI commercial separate.",
}
(out / "EXPORT_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(f"Public tree ready at {out}")
PY

cd "$ROOT"
PYTHONPATH="$ROOT" "$PY_BIN" -m studio.packaging_scan "$OUT"
echo "OK: $OUT"
echo "Next: create empty public repo vaibhav11123/academic-studio and push this orphan tree."
