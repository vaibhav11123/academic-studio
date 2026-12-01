"""Wire monorepo collectors into the Studio Collect → graph → Campaign → Mail loop.

Faculty Ruby CSVs, scraper_bridge normalized leads, and the master campaign CSV
all land in the same Studio product surfaces. Live LinkedIn scrape and volume SMTP
are first-class jobs in ``studio.live_ops`` (not env-gated).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from studio.paths import REPO_ROOT
from studio.sheet_import import commit_import, read_tabular, suggest_mapping


FACULTY_DATA = REPO_ROOT / "faculty-scraper" / "data"
BRIDGE_DIR = REPO_ROOT / "scraper_bridge"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
MASTER_CSV = PROCESSED_DIR / "cold_email_outreach_all_cleaned_ranked.csv"


def detect_schema(headers: list[str]) -> str:
    """Return ``faculty``, ``bridge``, or ``generic`` from column headers."""
    lows = {h.lower().strip() for h in headers}
    if {"company", "first_name", "last_name"} <= lows or (
        "company" in lows and "email" in lows and "linkedin_url" in lows
    ):
        return "bridge"
    if "name" in lows and ("email id" in lows or "email" in lows) and (
        "courses / area" in lows or "courses" in lows or any("area" in h for h in lows)
    ):
        return "faculty"
    if any(h in lows for h in ("person name", "full name", "professor", "faculty")):
        return "faculty"
    return "generic"


def suggest_mapping_for_schema(headers: list[str], *, schema: str | None = None) -> dict[str, str | None]:
    schema = schema or detect_schema(headers)
    mapping = suggest_mapping(headers)
    by_low = {h.lower().strip(): h for h in headers}

    if schema == "faculty":
        if mapping.get("name") is None and "name" in by_low:
            mapping["name"] = by_low["name"]
        if mapping.get("email") is None:
            for key in ("email id", "email", "e-mail"):
                if key in by_low:
                    mapping["email"] = by_low[key]
                    break
        if mapping.get("topics") is None:
            for key in ("courses / area", "courses", "area", "research area"):
                if key in by_low:
                    mapping["topics"] = by_low[key]
                    break
        # Ruby dumps often omit university — caller may inject default affiliation.
        if mapping.get("affiliation") is None and "university" in by_low:
            mapping["affiliation"] = by_low["university"]

    if schema == "bridge":
        # Compose name from first/last; never treat first_name alone as the person.
        if mapping.get("affiliation") is None and "company" in by_low:
            mapping["affiliation"] = by_low["company"]
        if "first_name" in by_low or "last_name" in by_low:
            mapping["name"] = "__bridge_full_name__"
        elif mapping.get("name") is None and "name" in by_low:
            mapping["name"] = by_low["name"]
        if mapping.get("email") is None and "email" in by_low:
            mapping["email"] = by_low["email"]
        if mapping.get("title") is None and "role" in by_low:
            mapping["title"] = by_low["role"]
        if mapping.get("note") is None and "linkedin_url" in by_low:
            mapping["note"] = by_low["linkedin_url"]

    return mapping


def _materialize_bridge_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Add a synthetic full-name column for bridge first/last splits."""
    out: list[dict[str, str]] = []
    for row in rows:
        item = dict(row)
        first = (item.get("first_name") or item.get("First_Name") or "").strip()
        last = (item.get("last_name") or item.get("Last_Name") or "").strip()
        composed = f"{first} {last}".strip()
        item["__bridge_full_name__"] = composed
        out.append(item)
    return out


def commit_rows_to_studio(
    conn,
    rows: list[dict[str, str]],
    headers: list[str],
    *,
    schema: str | None = None,
    default_affiliation: str = "",
    origin: str | None = None,
) -> dict[str, Any]:
    """Import tabular rows into Studio SQLite with the right origin."""
    schema = schema or detect_schema(headers)
    if schema == "bridge":
        rows = _materialize_bridge_rows(rows)
        headers = list(headers) + ["__bridge_full_name__"]
    mapping = suggest_mapping_for_schema(headers, schema=schema)
    if not mapping.get("affiliation") and default_affiliation:
        # Inject a constant affiliation column
        aff_key = "__default_affiliation__"
        for row in rows:
            row[aff_key] = default_affiliation
        mapping["affiliation"] = aff_key
        headers = list(headers) + [aff_key]
    if not mapping.get("name") or not mapping.get("affiliation"):
        raise ValueError(
            f"Cannot map {schema} CSV — need name and university/company "
            f"(got name={mapping.get('name')!r}, affiliation={mapping.get('affiliation')!r})"
        )
    if origin is None:
        origin = "faculty" if schema == "faculty" else "import"
    n = commit_import(conn, rows, mapping, origin=origin)
    return {"ok": True, "imported": n, "schema": schema, "origin": origin}


def list_faculty_csv_candidates() -> list[dict[str, str]]:
    """Ruby faculty-scraper output CSVs on disk."""
    out: list[dict[str, str]] = []
    if not FACULTY_DATA.is_dir():
        return out
    for path in sorted(FACULTY_DATA.glob("*.csv")):
        school = path.stem.replace("_", " ").replace("-", " ").title()
        out.append(
            {
                "path": str(path),
                "label": path.name,
                "school": school,
                "kind": "faculty",
            }
        )
    return out


def list_bridge_csv_candidates() -> list[dict[str, str]]:
    """Normalized bridge / processed lead CSVs safe to import (files only)."""
    out: list[dict[str, str]] = []
    patterns = [
        (BRIDGE_DIR, "*normalized*.csv"),
        (BRIDGE_DIR, "*qualified*.csv"),
        (BRIDGE_DIR, "*outreach*.csv"),
        (PROCESSED_DIR, "*.csv"),
    ]
    seen: set[str] = set()
    for root, pattern in patterns:
        if not root.is_dir():
            continue
        for path in sorted(root.glob(pattern)):
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "path": str(path),
                    "label": f"{path.parent.name}/{path.name}",
                    "school": "",
                    "kind": "bridge" if "scraper_bridge" in str(path) else "processed",
                }
            )
    return out[:40]


def import_csv_path(
    conn,
    path: Path | str,
    *,
    default_affiliation: str = "",
    origin: str | None = None,
) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    # Stay inside the monorepo — no arbitrary filesystem reads from the UI.
    try:
        path.resolve().relative_to(REPO_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("Import path must be inside the repository") from exc
    raw = path.read_bytes()
    headers, rows, warnings = read_tabular(path.name, raw)
    result = commit_rows_to_studio(
        conn,
        rows,
        headers,
        default_affiliation=default_affiliation or path.stem.replace("-", " ").replace("_", " ").title(),
        origin=origin,
    )
    result["warnings"] = warnings
    result["path"] = str(path)
    return result


def arm_approved_drafts(conn, *, limit: int = 20) -> dict[str, Any]:
    """Queue approved ready drafts into Studio outbox — never calls outreach.campaign."""
    from studio.mail.outbox import enqueue_approved_send

    rows = conn.execute(
        """
        SELECT d.id AS draft_id
        FROM draft d
        WHERE d.approved_hash IS NOT NULL
          AND d.content_hash IS NOT NULL
          AND d.approved_hash = d.content_hash
        ORDER BY d.id DESC
        LIMIT ?
        """,
        (max(1, limit),),
    ).fetchall()
    armed: list[int] = []
    skipped: list[dict[str, Any]] = []
    for row in rows:
        did = int(row["draft_id"])
        try:
            intent_id = enqueue_approved_send(conn, did, provider="smtp")
            armed.append(intent_id)
        except Exception as exc:  # noqa: BLE001
            skipped.append({"draft_id": did, "error": str(exc)[:160]})
    return {"ok": True, "armed": len(armed), "intent_ids": armed, "skipped": skipped}


def pipeline_status() -> dict[str, Any]:
    faculty = list_faculty_csv_candidates()
    bridge = list_bridge_csv_candidates()
    return {
        "faculty_csvs": len(faculty),
        "bridge_csvs": len(bridge),
        "master_csv": MASTER_CSV.is_file(),
        "faculty_scraper_dir": (REPO_ROOT / "faculty-scraper").is_dir(),
        "scraper_bridge_dir": BRIDGE_DIR.is_dir(),
        "outreach_dir": (REPO_ROOT / "outreach").is_dir(),
        "wired": True,
        "live_linkedin_scrape": (
            "opt-in STUDIO_ENABLE_LINKEDIN_SCRAPE=1 — /ops/linkedin-scrape"
        ),
        "volume_smtp": "dry-run default — /planner/run-hr (confirm SEND for live)",
        "candidates": {"faculty": faculty[:10], "bridge": bridge[:10]},
    }
