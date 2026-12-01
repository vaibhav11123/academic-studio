"""Global Faculty Intelligence (Dec 2026) workbook — ship + Studio ingest.

The complementary customer catalog lives at::

    data/catalog/Academic_Studio_Global_Faculty_Intelligence_Dec_2026.xlsx

Packaging ships it as ``GlobalResearch.xlsx`` (plus the full-name copy).
Ingest maps Faculty Directory rows into Studio SQLite
(researcher / affiliation / publication / opportunity / evidence).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook, load_workbook

from studio.opportunity_parse import classify_tri_state, parse_deadline, parse_url
from studio.paths import REPO_ROOT

MASTER_FILENAME = "Academic_Studio_Global_Faculty_Intelligence_Dec_2026.xlsx"
ALIAS_FILENAME = "GlobalResearch.xlsx"
SHEET_DIRECTORY = "Faculty Directory"
SHEET_COVERAGE = "Profile Coverage"
SHEET_EVIDENCE = "Evidence & Sources"
SHEET_GUIDE = "Dataset Guide"

ORIGIN_GFI = "gfi_dec2026"

# Faculty Directory columns (Dec 2026 edition — 87 evidence columns)
COL_NAME = "1. Full Name"
COL_EMAIL = "1. Institutional Email"
COL_UNI = "1. University"
COL_DEPT = "1. Department"
COL_TITLE = "1. Academic Position"
COL_PROFILE = "1. Official Faculty Profile URL"
COL_LAB_URL = "1. Lab Website URL"
COL_ORCID = "1. ORCID ID"
COL_PAPER_TITLES = "2. Paper Titles"
COL_PAPER_URLS = "2. Paper URLs / DOIs"
COL_PAPER_YEARS = "2. Publication Years"
COL_VENUES = "2. Publication Venues"
COL_ABSTRACTS = "2. Paper Summaries"
COL_OPP_STATUS = "3. Published Opportunity Status"
COL_OPP_TYPE = "3. Opportunity Type"
COL_DEADLINE = "3. Application Deadline"
COL_OPP_URL = "3. Official Opportunity URL"
COL_PORTAL_URL = "6. Application Portal URL"
COL_FUNDING = "4. Funding Availability"
COL_ELIG = "5. International Applicants Accepted"
COL_EMAIL_APP = "6. Direct Email Applications Permitted"
COL_NOTES = "8. Published Contact Instructions"
COL_CHECKED = "3. Opportunity Verification Date"
COL_FACULTY_ID = "Faculty ID"


def default_master_path() -> Path:
    return REPO_ROOT / "data" / "catalog" / MASTER_FILENAME


def resolve_master(path: Path | None = None) -> Path:
    candidate = Path(path) if path else default_master_path()
    if not candidate.is_file():
        raise FileNotFoundError(
            f"GFI workbook not found at {candidate}. "
            f"Place {MASTER_FILENAME} under data/catalog/."
        )
    return candidate


def _cell(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = row.get(key)
        if val is None:
            continue
        text = str(val).strip()
        if text and text.lower() not in {"none", "nan", "null"}:
            return text
    return ""


def _split_multi(text: str) -> list[str]:
    if not text:
        return []
    # Prefer semicolon, then newline, then pipe
    if ";" in text:
        parts = text.split(";")
    elif "\n" in text:
        parts = text.splitlines()
    elif "|" in text and text.count("|") >= 2:
        parts = text.split("|")
    else:
        parts = [text]
    return [p.strip(" .") for p in parts if p and p.strip(" .")]


def _split_years(text: str, n: int) -> list[int | None]:
    if not text:
        return [None] * n
    raw = re.split(r"[;,\s|/]+", text)
    years: list[int | None] = []
    for tok in raw:
        if tok.isdigit() and 1900 <= int(tok) <= 2100:
            years.append(int(tok))
        elif not tok:
            continue
    while len(years) < n:
        years.append(None)
    return years[:n]


def _professor_key(name: str, email: str, uni: str) -> str:
    seed = f"{email.lower()}|{name.lower()}|{uni.lower()}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
    return f"{ORIGIN_GFI}:{digest}"


def _map_kind(raw: str) -> str:
    low = (raw or "").lower()
    if "intern" in low:
        return "internship"
    if "visit" in low:
        return "visit"
    if "postdoc" in low or "post-doc" in low:
        return "postdoc"
    if "phd" in low or "ph.d" in low:
        return "phd"
    if "ms" in low or "master" in low:
        return "ms"
    if "ra" in low or "research assistant" in low:
        return "ra"
    return "unknown"


def iter_directory_rows(path: Path) -> Iterable[dict[str, Any]]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if SHEET_DIRECTORY not in wb.sheetnames:
            raise ValueError(f"Workbook missing sheet {SHEET_DIRECTORY!r}")
        ws = wb[SHEET_DIRECTORY]
        rows = ws.iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            return
        keys = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(header)]
        for values in rows:
            if not values or all(v is None or str(v).strip() == "" for v in values):
                continue
            yield {keys[i]: values[i] if i < len(values) else None for i in range(len(keys))}
    finally:
        wb.close()


def directory_row_to_record(row: dict[str, Any]) -> dict[str, Any] | None:
    """Map one Faculty Directory row → Studio FACTUAL_FIELDS-compatible record."""
    name = _cell(row, COL_NAME, "Full Name", "Name")
    # Skip blank rows and accidental duplicate header lines
    if not name or name in {COL_NAME, "Full Name"}:
        return None
    faculty_id = _cell(row, COL_FACULTY_ID)
    if faculty_id in {COL_FACULTY_ID, "Faculty ID"}:
        return None
    email = _cell(row, COL_EMAIL, "1. Email Address", "Email Address", "Email")
    uni = _cell(row, COL_UNI, "1. University / Institution", "University / Institution", "University")
    titles = _split_multi(_cell(row, COL_PAPER_TITLES, "Paper Titles"))
    urls = _split_multi(_cell(row, COL_PAPER_URLS, "Paper URLs / DOIs"))
    years = _split_years(_cell(row, COL_PAPER_YEARS, "Publication Years"), max(len(titles), 1))
    abstracts = _split_multi(_cell(row, COL_ABSTRACTS, "2. Abstracts / Summaries", "Abstracts / Summaries"))
    pubs: list[dict[str, Any]] = []
    for i, title in enumerate(titles[:12]):
        url = urls[i] if i < len(urls) else ""
        if url and not url.startswith("http"):
            if url.lower().startswith("10."):
                url = f"https://doi.org/{url}"
            else:
                url = ""
        pubs.append(
            {
                "title": title,
                "year": years[i] if i < len(years) else None,
                "url": url or None,
                "abstract": abstracts[i] if i < len(abstracts) else None,
            }
        )

    status_raw = _cell(row, COL_OPP_STATUS, "Published Opportunity Status")
    funding_raw = _cell(row, COL_FUNDING, "Funding Availability")
    elig_raw = _cell(row, COL_ELIG, "International Applicants Accepted")
    email_raw = _cell(row, COL_EMAIL_APP, "Direct Email Applications Permitted")
    status, status_note = classify_tri_state(status_raw)
    # Structured GFI status often embeds "status: Open" — lift that
    if status == "unknown" and status_raw:
        low = status_raw.lower()
        if re.search(r"status:\s*open\b", low) or re.search(r"\bopen\b", low):
            if "closed" not in low.split("status:")[-1][:40]:
                status = "stated-yes"
                status_note = status_raw
        if re.search(r"status:\s*rolling\b", low):
            status = "stated-yes"
            status_note = status_raw
        if re.search(r"status:\s*closed\b", low) and "open" not in low:
            status = "stated-no"
            status_note = status_raw
    funding, funding_note = classify_tri_state(funding_raw)
    if funding == "unknown" and funding_raw:
        low = funding_raw.lower()
        if any(t in low for t in ("fully funded", "funded_phd", "salary", "stipend", "tv-l", "epsrc")):
            funding = "stated-yes"
            funding_note = funding_raw
        if "unfunded" in low and "funded" not in low.replace("unfunded", ""):
            funding = "stated-no"
            funding_note = funding_raw
    eligibility, elig_note = classify_tri_state(elig_raw)
    email_invited, email_note = classify_tri_state(email_raw)
    if "closed quota" in email_raw.lower() or "no new initial" in email_raw.lower():
        email_invited, email_note = "unknown", email_raw or None

    deadline, deadline_note = parse_deadline(_cell(row, COL_DEADLINE, "Application Deadline") or None)
    apply_url, url_note = parse_url(
        _cell(row, COL_OPP_URL, "Official Opportunity URL")
        or _cell(row, COL_PORTAL_URL)
        or None
    )
    profile = _cell(row, COL_PROFILE, COL_LAB_URL, "1. Profile / Lab URL", "Profile / Lab URL")
    if not apply_url and profile.startswith("http"):
        apply_url = profile

    notes = "; ".join(
        n
        for n in [
            _cell(row, COL_NOTES, "7. Notes / Caveats", "Notes / Caveats"),
            status_note,
            funding_note,
            elig_note,
            email_note,
            deadline_note,
            url_note,
        ]
        if n
    )

    key_seed_email = email or faculty_id
    return {
        "full_name": name,
        "email": email or None,
        "university": uni or None,
        "department": _cell(row, COL_DEPT, "1. Department / Lab", "Department / Lab") or None,
        "role": _cell(row, COL_TITLE, "1. Academic Title / Role", "Academic Title / Role") or None,
        "profile_url": profile or None,
        "orcid": _cell(row, COL_ORCID) or None,
        "faculty_id": faculty_id or None,
        "opportunity_status": status,
        "opportunity_kind": _map_kind(_cell(row, COL_OPP_TYPE, "Opportunity Type")),
        "funding": funding,
        "international_eligibility": eligibility,
        "deadline": deadline,
        "apply_url": apply_url,
        "email_applications": email_invited,
        "checked_at": _cell(row, COL_CHECKED, "8. Last Verified Date", "Last Verified Date") or None,
        "note": notes or None,
        "publications": pubs,
        "paper_title": pubs[0]["title"] if pubs else None,
        "paper_year": pubs[0]["year"] if pubs else None,
        "paper_url": pubs[0]["url"] if pubs else None,
        "paper_abstract": pubs[0]["abstract"] if pubs else None,
        "professor_key": _professor_key(name, key_seed_email, uni),
        "source_origin": ORIGIN_GFI,
    }


def load_gfi_records(path: Path | None = None) -> list[dict[str, Any]]:
    master = resolve_master(path)
    out: list[dict[str, Any]] = []
    for row in iter_directory_rows(master):
        rec = directory_row_to_record(row)
        if rec:
            out.append(rec)
    return out


def gfi_as_packaging_records(records: list[dict[str, Any]] | None = None, path: Path | None = None) -> list[dict[str, Any]]:
    """Flatten GFI rows into FACTUAL_FIELDS-compatible packaging records."""
    rows = records if records is not None else load_gfi_records(path)
    out: list[dict[str, Any]] = []
    for rec in rows:
        out.append(
            {
                "canonical_id": rec["professor_key"],
                "display_name": rec["full_name"],
                "email": rec.get("email"),
                "university": rec.get("university"),
                "status": rec.get("opportunity_status") or "unknown",
                "funding": rec.get("funding") or "unknown",
                "eligibility": rec.get("international_eligibility") or "unknown",
                "deadline": rec.get("deadline"),
                "apply_url": rec.get("apply_url"),
                "email_invited": rec.get("email_applications") or "unknown",
                "note": rec.get("note"),
                "paper_title": rec.get("paper_title"),
                "paper_year": rec.get("paper_year"),
                "paper_url": rec.get("paper_url"),
                "paper_abstract": rec.get("paper_abstract"),
            }
        )
    return out


def ingest_gfi_workbook(
    conn: sqlite3.Connection,
    path: Path | None = None,
    *,
    replace_origin: bool = True,
) -> dict[str, int]:
    """Load Faculty Directory into Studio tables. Returns insert counts."""
    master = resolve_master(path)
    records = load_gfi_records(master)
    stats = {
        "rows_read": len(records),
        "researchers": 0,
        "affiliations": 0,
        "publications": 0,
        "opportunities": 0,
        "updated": 0,
    }
    conn.execute("BEGIN IMMEDIATE")
    try:
        if replace_origin:
            # Remove prior GFI-origin rows (cascade pubs/affils via FK when enabled)
            ids = [
                r["id"]
                for r in conn.execute(
                    "SELECT id FROM researcher WHERE origin = ?",
                    (ORIGIN_GFI,),
                ).fetchall()
            ]
            for rid in ids:
                conn.execute("DELETE FROM opportunity WHERE researcher_id = ?", (rid,))
                conn.execute("DELETE FROM publication WHERE researcher_id = ?", (rid,))
                conn.execute("DELETE FROM affiliation WHERE researcher_id = ?", (rid,))
                conn.execute("DELETE FROM researcher_id WHERE researcher_id = ?", (rid,))
                conn.execute("DELETE FROM researcher WHERE id = ?", (rid,))

        for rec in records:
            key = rec["professor_key"]
            existing = conn.execute(
                "SELECT id FROM researcher WHERE professor_key = ?",
                (key,),
            ).fetchone()
            if existing:
                rid = int(existing["id"] if isinstance(existing, sqlite3.Row) else existing[0])
                conn.execute(
                    """
                    UPDATE researcher
                    SET display_name = ?, email = ?, origin = ?, stale = 0
                    WHERE id = ?
                    """,
                    (rec["full_name"], rec["email"], ORIGIN_GFI, rid),
                )
                stats["updated"] += 1
            else:
                cur = conn.execute(
                    """
                    INSERT INTO researcher(display_name, email, origin, stale, professor_key)
                    VALUES (?, ?, ?, 0, ?)
                    """,
                    (rec["full_name"], rec["email"], ORIGIN_GFI, key),
                )
                rid = int(cur.lastrowid)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO researcher_id(researcher_id, source, external_id)
                    VALUES (?, 'gfi', ?)
                    """,
                    (rid, key),
                )
                stats["researchers"] += 1

            if rec.get("orcid"):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO researcher_id(researcher_id, source, external_id)
                    VALUES (?, 'orcid', ?)
                    """,
                    (rid, rec["orcid"]),
                )
            if rec.get("faculty_id"):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO researcher_id(researcher_id, source, external_id)
                    VALUES (?, 'gfi_faculty_id', ?)
                    """,
                    (rid, rec["faculty_id"]),
                )

            if rec.get("university"):
                has_aff = conn.execute(
                    "SELECT id FROM affiliation WHERE researcher_id = ? AND institution = ?",
                    (rid, rec["university"]),
                ).fetchone()
                if not has_aff:
                    conn.execute(
                        """
                        INSERT INTO affiliation(researcher_id, institution, is_current)
                        VALUES (?, ?, 1)
                        """,
                        (rid, rec["university"]),
                    )
                    stats["affiliations"] += 1

            for pub in rec.get("publications") or []:
                title = pub.get("title") or ""
                if not title:
                    continue
                exists = conn.execute(
                    "SELECT id FROM publication WHERE researcher_id = ? AND title = ?",
                    (rid, title),
                ).fetchone()
                if exists:
                    continue
                conn.execute(
                    """
                    INSERT INTO publication(researcher_id, title, year, url, abstract)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        rid,
                        title,
                        pub.get("year"),
                        pub.get("url"),
                        (pub.get("abstract") or None),
                    ),
                )
                stats["publications"] += 1

            note = rec.get("note")
            kind = rec.get("opportunity_kind") or "unknown"
            status = rec.get("opportunity_status") or "unknown"
            funding = rec.get("funding") or "unknown"
            eligibility = rec.get("international_eligibility") or "unknown"
            deadline = rec.get("deadline")
            apply_url = rec.get("apply_url")
            email_invited = rec.get("email_applications") or "unknown"
            checked_at = rec.get("checked_at")
            existing_opp = conn.execute(
                "SELECT id FROM opportunity WHERE researcher_id = ? AND origin = ?",
                (rid, ORIGIN_GFI),
            ).fetchone()
            if existing_opp:
                oid = int(existing_opp["id"] if isinstance(existing_opp, sqlite3.Row) else existing_opp[0])
                conn.execute(
                    """
                    UPDATE opportunity
                    SET kind=?, status=?, funding=?, eligibility=?, deadline=?,
                        apply_url=?, email_invited=?, checked_at=?, note=?, demo=0
                    WHERE id=?
                    """,
                    (
                        kind,
                        status,
                        funding,
                        eligibility,
                        deadline,
                        apply_url,
                        email_invited,
                        checked_at,
                        note,
                        oid,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO opportunity(
                        researcher_id, kind, status, funding, eligibility,
                        deadline, apply_url, email_invited, checked_at, origin, demo, note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        rid,
                        kind,
                        status,
                        funding,
                        eligibility,
                        deadline,
                        apply_url,
                        email_invited,
                        checked_at,
                        ORIGIN_GFI,
                        note,
                    ),
                )
            stats["opportunities"] += 1

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    # One-shot search index refresh so /directory does not rebuild on every hit.
    try:
        from studio.search.hybrid import ensure_search_indexes

        ensure_search_indexes(conn, force=True)
    except Exception:
        pass
    return stats


def ship_gfi_workbook(
    out_dir: Path,
    *,
    master: Path | None = None,
    license_id: str | None = None,
    customer_id: str | None = None,
) -> dict[str, Any]:
    """Copy the Dec 2026 master into a customer package as GlobalResearch.xlsx."""
    src = resolve_master(master)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest_alias = out_dir / ALIAS_FILENAME
    dest_full = out_dir / MASTER_FILENAME
    shutil.copy2(src, dest_alias)
    if dest_full.resolve() != dest_alias.resolve():
        shutil.copy2(src, dest_full)

    # Lightweight licence stamp workbook (does not mutate the master sheets)
    stamp = Workbook()
    ws = stamp.active
    ws.title = "Licence"
    ws.append(["field", "value"])
    ws.append(["edition", "Academic Studio Global Faculty Intelligence — December 2026"])
    ws.append(["sheets", "Faculty Directory; Profile Coverage; Evidence & Sources; Dataset Guide"])
    ws.append(["faculty_directory_rows", "~1015 named (sheet capacity 1021)"])
    ws.append(["license_id", license_id or ""])
    ws.append(["customer_id", customer_id or ""])
    ws.append(
        [
            "notice",
            "Personal research use under your Academic Studio licence. Redistribution prohibited.",
        ]
    )
    stamp_path = out_dir / "LICENCE_STAMP.xlsx"
    stamp.save(stamp_path)

    # Manifest sidecar
    manifest = {
        "edition": "gfi_dec2026",
        "alias": ALIAS_FILENAME,
        "full_name": MASTER_FILENAME,
        "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
        "bytes": src.stat().st_size,
        "license_id": license_id,
        "customer_id": customer_id,
        "sheets": [SHEET_DIRECTORY, SHEET_COVERAGE, SHEET_EVIDENCE, SHEET_GUIDE],
    }
    (out_dir / "gfi_manifest.json").write_text(
        __import__("json").dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "global_research_xlsx": str(dest_alias),
        "full_xlsx": str(dest_full),
        "licence_stamp": str(stamp_path),
        "manifest": manifest,
    }


def gfi_start_here_blurb() -> str:
    return (
        "## Global Faculty Intelligence (December 2026)\n\n"
        "Your package includes `GlobalResearch.xlsx` — the complementary Academic Studio "
        "faculty catalog (same file also as "
        f"`{MASTER_FILENAME}`).\n\n"
        "Sheets:\n"
        f"- **{SHEET_DIRECTORY}** — ~1,015 named faculty rows × 87 evidence columns "
        "(identity, papers, opportunity, funding, eligibility, email policy, notes).\n"
        f"- **{SHEET_COVERAGE}** — field fill rates across the directory.\n"
        f"- **{SHEET_EVIDENCE}** — citation-backed source rows for claims.\n"
        f"- **{SHEET_GUIDE}** — column definitions and reading notes.\n\n"
        "Studio can ingest this workbook into its local SQLite catalog "
        "(`python -m studio.dataset ingest-gfi`). "
        "`faculty_catalog.csv` / `.json` / `.sqlite` in the same package are the "
        "narrow operational extract used by tooling; the Excel workbook is the "
        "full intelligence deliverable.\n"
    )


def local_import_status() -> dict[str, Any]:
    """Commercial honesty surface used by MCP/CLI coverage (never claims OSS bundles GFI)."""
    from studio.dataset.tiers import local_import_status as _local_import_status

    return _local_import_status()


def readiness_report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    from studio.dataset.tiers import summarize_tiers

    return summarize_tiers(rows)
