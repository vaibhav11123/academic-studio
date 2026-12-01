"""Studio ecosystem inventory — how repo packages feed the product.

These directories are first-class Studio system pieces wired into Collect → Discover
→ Prepare → Campaign → Mail (same SQLite graph + Studio outbox):

- faculty-scraper/  → in-app Collect job + Ruby CSV import on Expand library
- scraper_bridge/   → LinkedIn scrape job + normalized CSV import into Studio
- data/             → durable scrape & campaign state; processed CSVs importable
- outreach/         → /planner volume SMTP job (master CSV) + academic outbox
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from studio.faculty import SCHOOLS
from studio.paths import REPO_ROOT

MASTER_LEAD_CSV = (
    REPO_ROOT / "data" / "processed" / "cold_email_outreach_all_cleaned_ranked.csv"
)


@dataclass
class EcosystemPackage:
    id: str
    title: str
    path: str
    role: str
    feeds: str
    studio_href: str
    present: bool
    detail: str
    cta: str


def _hr_planner_enabled() -> bool:
    """Volume SMTP / HR queue is always on; ``STUDIO_ENABLE_HR_PLANNER=0`` opts out."""
    raw = (os.environ.get("STUDIO_ENABLE_HR_PLANNER") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True



def _count_ruby_scripts() -> int:
    scripts = REPO_ROOT / "faculty-scraper" / "scripts"
    if not scripts.is_dir():
        return 0
    return len(list(scripts.glob("*.rb")))


def _master_csv_detail() -> tuple[bool, str]:
    if not MASTER_LEAD_CSV.exists():
        return False, "Master lead CSV not present under data/processed/."
    try:
        # Cheap size + line estimate without loading pandas
        size_kb = max(1, MASTER_LEAD_CSV.stat().st_size // 1024)
        with MASTER_LEAD_CSV.open("rb") as fh:
            lines = sum(1 for _ in fh)
        rows = max(0, lines - 1)
        return True, f"{rows:,} rows · {size_kb:,} KB — operator campaign state (do not rewrite sent columns)."
    except OSError as exc:
        return True, f"Present but unreadable: {exc}"


def ecosystem_packages() -> list[EcosystemPackage]:
    ruby_n = _count_ruby_scripts()
    faculty_dir = REPO_ROOT / "faculty-scraper"
    bridge_dir = REPO_ROOT / "scraper_bridge"
    data_dir = REPO_ROOT / "data"
    outreach_dir = REPO_ROOT / "outreach"
    csv_ok, csv_detail = _master_csv_detail()

    return [
        EcosystemPackage(
            id="faculty_scraper",
            title="Faculty directory collectors",
            path="faculty-scraper/",
            role="Public university people pages → Studio library",
            feeds="Expand library Collect job (same schools) or import Ruby CSVs → Discover",
            studio_href="/start#pipeline",
            present=faculty_dir.is_dir() and ruby_n > 0,
            detail=(
                f"{ruby_n} Ruby scripts · {len(SCHOOLS)} in-app Collect schools · CSV import wired"
                if ruby_n
                else "faculty-scraper/scripts missing"
            ),
            cta="Collect / import faculty",
        ),
        EcosystemPackage(
            id="scraper_bridge",
            title="Lead normalization bridge",
            path="scraper_bridge/",
            role="Normalized / qualified lead CSVs → Studio graph",
            feeds="LinkedIn scrape job + file import on Expand library",
            studio_href="/start#pipeline",
            present=bridge_dir.is_dir(),
            detail=(
                "StaffSpy scrape + normalize + Studio import"
                if bridge_dir.is_dir()
                else "scraper_bridge/ missing"
            ),
            cta="Scrape / import bridge",
        ),
        EcosystemPackage(
            id="data",
            title="Campaign & scrape state",
            path="data/",
            role="Raw + processed durable state for scrapes and campaigns",
            feeds="Processed CSVs import into Studio; master CSV remains campaign state",
            studio_href="/start#pipeline",
            present=data_dir.is_dir(),
            detail=csv_detail if data_dir.is_dir() else "data/ missing",
            cta="Import processed CSV",
        ),
        EcosystemPackage(
            id="outreach",
            title="Campaign engine (Studio outbox)",
            path="outreach/",
            role="Plan INITIAL / FOLLOW_UP stages; send via Studio Mail outbox",
            feeds="Academic outbox + volume SMTP on master CSV via /planner (always on)",
            studio_href="/planner?queue=hr&stage=INITIAL_SEND",
            present=outreach_dir.is_dir(),
            detail=(
                "Volume SMTP job + academic arm-approved outbox"
                if outreach_dir.is_dir()
                else "outreach/ missing"
            ),
            cta="Open volume SMTP",
        ),
    ]


def ecosystem_snapshot() -> dict[str, Any]:
    packages = ecosystem_packages()
    try:
        from studio.pipeline_wire import pipeline_status

        pipe = pipeline_status()
    except Exception:  # noqa: BLE001
        pipe = {"wired": False}
    return {
        "packages": [asdict(p) for p in packages],
        "schools_in_app": len(SCHOOLS),
        "ruby_scripts": _count_ruby_scripts(),
        "hr_planner_enabled": _hr_planner_enabled(),
        "master_csv_present": MASTER_LEAD_CSV.exists(),
        "pipeline": pipe,
        "loop": [
            {"label": "Collect", "href": "/start"},
            {"label": "Discover", "href": "/directory"},
            {"label": "Prepare", "href": "/drafts"},
            {"label": "Campaign", "href": "/planner"},
            {"label": "Mail", "href": "/mail"},
        ],
    }
