"""Fail the installer / customer package / OSS export if secrets or PII sneak in.

Personal identity patterns live in ``packaging_identity_denylist.txt`` (private
monorepo only) so the public export tree does not embed operator names/emails.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

FORBIDDEN_NAMES = {
    ".env",
    "dev_issuer.json",
    "license_store.json",
    "secrets.json",
    "cipher_license",
    "cold_email_outreach_all_cleaned_ranked.csv",
    "delivery_ledger.sqlite",
    "payment_events.jsonl",
    "final_verified_leads.csv",
    "og_final_verified_leads.csv",
    "converted_it_companies_deduplicated.csv",
    "mx_cache.json",
    "staffspy_ingest_log.txt",
    "target_companies.csv",
    # Private source workbook only — customer packages may ship GlobalResearch.xlsx
    "Academic_Studio_Global_Faculty_Intelligence_Dec_2026.xlsx",
    "packaging_identity_denylist.txt",
}

FORBIDDEN_NAME_SUBSTRINGS = (
    "cold_email_outreach",
    "dev_issuer",
    "dataniti",
    "hr contacts",
    "final_verified_leads",
    "summer-2027-research-data",
    "global_faculty_intelligence",
    "faculty_fts",
    "wrapped_dek",
)

FORBIDDEN_PATH_SUBSTRINGS = (
    "data/raw/",
    "data/processed/",
    "data/catalog/",
)

# Actual secret material — not mere documentation of env var names.
FORBIDDEN_CONTENT_MARKERS = (
    "BEGIN PRIVATE KEY",
    "BEGIN RSA PRIVATE KEY",
    "BEGIN OPENSSH PRIVATE KEY",
)

# Built-in content rules (no personal identity strings).
_BASE_CONTENT_REGEXES = (
    re.compile(r"/Users/(?!example(?:/|$)|someone(?:/|$)|USER(?:/|$))[A-Za-z0-9._-]+/"),
    re.compile(
        r"linkedin\.com/in/(?!your-profile\b|example\b)[A-Za-z0-9_-]+",
        re.I,
    ),
    # Hex private key assignment (not mere getenv of the name).
    re.compile(r"STUDIO_ISSUER_PRIVATE_HEX\s*=\s*['\"]?[0-9a-fA-F]{32,}"),
    # Literal DEK hex dumps, not deny-list documentation.
    re.compile(r"wrapped_dek_plaintext\s*=\s*['\"]?[0-9a-fA-F]{16,}"),
)

LEDGER_CSV_MARKER = re.compile(r"\bSENT_SUCCESS\b")

_SKIP_CONTENT_SCAN_NAMES = frozenset(
    {
        "packaging_scan.py",
        "test_packaging_scan.py",
        "releasebench.py",
        "SANITIZE_CHECKLIST.md",
        "packaging_identity_denylist.txt",
        "packaging_identity_denylist.example.txt",
        "packaging_public_identity_allow.txt",
    }
)

_SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".hypothesis",
        ".pytest_cache",
        "site-packages",
        "dist",
        "build",
        ".tox",
        ".mypy_cache",
    }
)


def _identity_denylist_path() -> Path:
    """Private operator denylist — never ships in OSS export / customer packages.

    Lookup order:
    1. ``STUDIO_PACKAGING_IDENTITY_DENYLIST`` (explicit file path)
    2. ``~/.config/academic-studio/packaging_identity_denylist.txt``
    3. Local ``studio/packaging_identity_denylist.txt`` (gitignored; private monorepo only)
    """
    import os

    env = (os.environ.get("STUDIO_PACKAGING_IDENTITY_DENYLIST") or "").strip()
    if env:
        return Path(env).expanduser()
    xdg = Path.home() / ".config" / "academic-studio" / "packaging_identity_denylist.txt"
    if xdg.is_file():
        return xdg
    return Path(__file__).resolve().parent / "packaging_identity_denylist.txt"


def _public_identity_allow() -> tuple[str, ...]:
    """Tokens that may appear in public READMEs / GitHub Pages (optional file)."""
    path = Path(__file__).resolve().parent / "packaging_public_identity_allow.txt"
    if not path.is_file():
        return ()
    out: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        out.append(raw.lower())
    return tuple(out)


def load_identity_regexes() -> tuple[re.Pattern[str], ...]:
    """Load optional private identity patterns (absent in OSS export)."""
    path = _identity_denylist_path()
    if not path.is_file():
        return ()
    allow = _public_identity_allow()
    out: list[re.Pattern[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        low = raw.lower()
        if allow and any(ok in low for ok in allow):
            continue
        out.append(re.compile(raw, re.I))
    return tuple(out)


def content_regexes() -> tuple[re.Pattern[str], ...]:
    return _BASE_CONTENT_REGEXES + load_identity_regexes()


def _forbidden_path(rel: str, name: str) -> str | None:
    if name in FORBIDDEN_NAMES or name.endswith(".env"):
        return f"{rel} (forbidden name)"
    low = rel.lower().replace("\\", "/")
    name_low = name.lower()
    for sub in FORBIDDEN_NAME_SUBSTRINGS:
        if sub in low or sub in name_low:
            return f"{rel} (forbidden private outreach/operator artifact)"
    for sub in FORBIDDEN_PATH_SUBSTRINGS:
        if sub in low:
            return f"{rel} (forbidden private data path)"
    if name.endswith(".pem"):
        return f"{rel} (forbidden suffix)"
    if name_low.endswith(".xlsx") and "faculty_intelligence" in name_low:
        return f"{rel} (forbidden commercial GFI catalog)"
    if "faculty-scraper/data/" in low and name_low.endswith(".csv"):
        return f"{rel} (forbidden faculty dump)"
    if name_low.endswith(".pdf") and ("hr" in name_low or "contact" in name_low):
        return f"{rel} (forbidden contact PDF)"
    if name_low.endswith(".zip") and "summer-2027" in name_low:
        return f"{rel} (forbidden commercial pack)"
    if name_low.endswith((".npy", ".npz", ".bin")) and any(
        k in low for k in ("embed", "vector", "faiss", "hnsw")
    ):
        return f"{rel} (forbidden embedding / vector index)"
    # .asdb / .aspkg are intentional package_protected delivery artifacts.
    # Ban them only when they show up under catalog-free source paths; never
    # treat a customer delivery directory (tmp out_dir, release stage) as hostile
    # just because it contains ResearchCatalog.asdb.
    if name_low.endswith((".asdb", ".aspkg")):
        source_slots = (
            "studio/tests/",
            "public-site/",
            "docs/",
            "integrations/",
            "faculty-scraper/",
            ".github/",
        )
        if any(p in low for p in source_slots):
            return f"{rel} (forbidden catalog package in source tree)"
    return None


def _is_source_checkout(root: Path) -> bool:
    """True when scanning the git project tree (not a delivery out_dir)."""
    return (root / "pyproject.toml").is_file() and (root / "studio").is_dir()


def scan_package_dir(root: Path) -> None:
    bad: list[str] = []
    regexes = content_regexes()
    source_checkout = _is_source_checkout(root.resolve())
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        parts = set(path.relative_to(root).parts)
        if parts & _SKIP_DIR_NAMES:
            continue
        rel = str(path.relative_to(root))
        name = path.name
        hit = _forbidden_path(rel, name)
        if hit:
            bad.append(hit)
            continue
        # Source checkouts must not commit encrypted catalog packages at all
        # (including repo-root ResearchCatalog.asdb left over from a local pack).
        if source_checkout and name.lower().endswith((".asdb", ".aspkg")):
            bad.append(f"{rel} (forbidden catalog package in source checkout)")
            continue
        if path.suffix.lower() in {
            ".asdb",
            ".aspkg",
            ".sqlite",
            ".xlsx",
            ".pdf",
            ".png",
            ".jpg",
            ".zip",
            ".pyc",
            ".pyo",
        }:
            continue
        if path.stat().st_size > 2_000_000:
            continue
        if name in _SKIP_CONTENT_SCAN_NAMES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for marker in FORBIDDEN_CONTENT_MARKERS:
            if marker in text:
                bad.append(f"{rel} (contains {marker})")
                break
        else:
            for rx in regexes:
                if rx.search(text):
                    bad.append(f"{rel} (matches {rx.pattern})")
                    break
            else:
                low = rel.lower().replace("\\", "/")
                if path.suffix.lower() == ".csv" or "/data/" in low:
                    if LEDGER_CSV_MARKER.search(text):
                        bad.append(f"{rel} (campaign ledger marker SENT_SUCCESS)")
    if bad:
        print("Package scan failed:", ", ".join(bad), file=sys.stderr)
        raise SystemExit(1)
    print("Package scan ok")


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    scan_package_dir(root)


if __name__ == "__main__":
    main()
