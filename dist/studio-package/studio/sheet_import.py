"""Ordinary CSV/Excel import with size and formula protections."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

FORMULA_PREFIXES = ("=", "+", "-", "@")


def neutralize_formula(value: str) -> str:
    text = str(value) if value is not None else ""
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def read_tabular(filename: str, raw: bytes) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """Return headers, rows, warnings."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds 20 MB limit")
    warnings: list[str] = []
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        # size of decompressed workbook roughly bounded by openpyxl read
        from openpyxl import load_workbook

        bio = io.BytesIO(raw)
        try:
            wb = load_workbook(bio, read_only=True, data_only=False)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Corrupt workbook: {exc}") from exc
        # skip hidden sheets
        visible = [s for s in wb.sheetnames if wb[s].sheet_state == "visible"]
        hidden = [s for s in wb.sheetnames if s not in visible]
        if hidden:
            warnings.append(f"Skipped hidden sheets: {', '.join(hidden)}")
        if not visible:
            raise ValueError("No visible sheets")
        ws = wb[visible[0]]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration as exc:
            raise ValueError("Empty sheet") from exc
        headers = [str(h or f"column_{i}").strip() for i, h in enumerate(header_row)]
        # duplicate headers
        seen = {}
        dupes = []
        for h in headers:
            seen[h] = seen.get(h, 0) + 1
            if seen[h] > 1:
                dupes.append(h)
        if dupes:
            warnings.append(f"Duplicate columns require manual mapping: {', '.join(sorted(set(dupes)))}")
        rows = []
        for row in rows_iter:
            item = {}
            for h, v in zip(headers, row):
                item[h] = neutralize_formula("" if v is None else str(v))
            if any(item.values()):
                rows.append(item)
        return headers, rows, warnings

    # CSV
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("windows-1252")
            warnings.append("Decoded as windows-1252")
        except UnicodeDecodeError as exc:
            raise ValueError("Unknown encoding") from exc
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("Missing header row")
    headers = list(reader.fieldnames)
    # duplicates
    if len(headers) != len(set(headers)):
        warnings.append("Duplicate columns require manual mapping")
    rows = []
    for row in reader:
        item = {k: neutralize_formula(v or "") for k, v in row.items() if k is not None}
        rows.append(item)
    return headers, rows, warnings


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    """Map spreadsheet columns — wider than name/affiliation/email for faculty CSVs."""
    mapping: dict[str, str | None] = {
        "name": None,
        "affiliation": None,
        "email": None,
        "profile_url": None,
        "title": None,
        "department": None,
        "topics": None,
        "orcid": None,
        "funding": None,
        "status": None,
        "eligibility": None,
        "deadline": None,
        "apply_url": None,
        "note": None,
    }
    for h in headers:
        low = h.lower().strip()
        if mapping["name"] is None and any(
            x in low
            for x in ("person name", "full name", "display name", "professor", "faculty")
        ):
            mapping["name"] = h
        # Prefer a standalone "name" column; skip first_name/last_name (bridge composes those).
        if mapping["name"] is None and low == "name":
            mapping["name"] = h
        if mapping["affiliation"] is None and any(
            x in low for x in ("university", "affiliation", "institution", "school", "college")
        ):
            mapping["affiliation"] = h
        if mapping["email"] is None and any(x in low for x in ("mail", "e-mail", "email id")):
            mapping["email"] = h
        if mapping["profile_url"] is None and any(
            x in low for x in ("url", "profile", "homepage", "website", "linkedin")
        ):
            mapping["profile_url"] = h
        if mapping["title"] is None and any(
            x in low for x in ("title", "rank", "position", "role")
        ):
            mapping["title"] = h
        if mapping["department"] is None and "department" in low:
            mapping["department"] = h
        if mapping["topics"] is None and any(
            x in low
            for x in (
                "topic",
                "interest",
                "research area",
                "keywords",
                "field",
                "courses / area",
                "courses",
            )
        ):
            mapping["topics"] = h
        if mapping["affiliation"] is None and any(
            x in low for x in ("company", "employer", "organization")
        ):
            mapping["affiliation"] = h
        if mapping["orcid"] is None and "orcid" in low:
            mapping["orcid"] = h
        if mapping["funding"] is None and "fund" in low:
            mapping["funding"] = h
        if mapping["status"] is None and any(
            x in low for x in ("status", "recruiting", "hiring", "opening")
        ):
            mapping["status"] = h
        if mapping["eligibility"] is None and "eligib" in low:
            mapping["eligibility"] = h
        if mapping["deadline"] is None and "deadline" in low:
            mapping["deadline"] = h
        if mapping["apply_url"] is None and any(x in low for x in ("apply", "application url")):
            mapping["apply_url"] = h
        if mapping["note"] is None and any(x in low for x in ("note", "comment", "remark")):
            mapping["note"] = h
    return mapping


def _cell(row: dict[str, str], col: str | None) -> str:
    if not col:
        return ""
    return (row.get(col) or "").strip()


def commit_import(
    conn,
    rows: list[dict[str, str]],
    mapping: dict[str, str],
    *,
    origin: str = "import",
    progress: Any | None = None,
) -> int:
    """Atomic import. Name + university enough. Extra faculty fields stored when mapped.

    ``origin`` is typically ``import`` (BYO/bridge) or ``faculty`` (directory CSV twin).
    ``progress`` is an optional callable ``(0..100) -> None`` for background jobs.
    """
    name_col = mapping.get("name")
    aff_col = mapping.get("affiliation")
    email_col = mapping.get("email")
    if not name_col or not aff_col:
        raise ValueError("Name and university mapping required")
    origin = (origin or "import").strip() or "import"
    count = 0
    chunk_size = 500
    prepared: list[tuple[Any, ...]] = []
    for row in rows:
        name = _cell(row, name_col)
        aff = _cell(row, aff_col)
        email = _cell(row, email_col)
        if not name or not aff:
            continue
        topics = _cell(row, mapping.get("topics"))
        title = _cell(row, mapping.get("title"))
        department = _cell(row, mapping.get("department"))
        orcid = _cell(row, mapping.get("orcid"))
        funding = _cell(row, mapping.get("funding")) or "unknown"
        status = _cell(row, mapping.get("status")) or "unknown"
        eligibility = _cell(row, mapping.get("eligibility")) or "unknown"
        deadline = _cell(row, mapping.get("deadline")) or None
        apply_url = _cell(row, mapping.get("apply_url")) or None
        profile_url = _cell(row, mapping.get("profile_url"))
        note_bits = [
            x
            for x in (
                _cell(row, mapping.get("note")),
                f"title:{title}" if title else "",
                f"dept:{department}" if department else "",
                f"topics:{topics}" if topics else "",
                f"profile:{profile_url}" if profile_url else "",
            )
            if x
        ]
        note = "; ".join(note_bits) if note_bits else "Imported from spreadsheet"
        prepared.append(
            (name, email or None, origin, aff, orcid, funding, status, eligibility, deadline, apply_url, note)
        )

    total = len(prepared)
    if progress:
        try:
            progress(2)
        except Exception:
            pass
    for start in range(0, total, chunk_size):
        chunk = prepared[start : start + chunk_size]
        conn.execute("BEGIN IMMEDIATE")
        try:
            for name, email, orig, aff, orcid, funding, status, eligibility, deadline, apply_url, note in chunk:
                cur = conn.execute(
                    """
                    INSERT INTO researcher(display_name, email, origin, stale)
                    VALUES (?, ?, ?, 0)
                    """,
                    (name, email, orig),
                )
                rid = cur.lastrowid
                ext = email.lower() if email else f"{orig}:{name}|{aff}".lower()
                conn.execute(
                    "INSERT OR IGNORE INTO researcher_id(researcher_id, source, external_id) VALUES (?, 'manual', ?)",
                    (rid, ext),
                )
                if orcid:
                    conn.execute(
                        "INSERT OR IGNORE INTO researcher_id(researcher_id, source, external_id) VALUES (?, 'orcid', ?)",
                        (rid, orcid),
                    )
                conn.execute(
                    "INSERT INTO affiliation(researcher_id, institution, is_current) VALUES (?, ?, 1)",
                    (rid, aff),
                )
                conn.execute(
                    """
                    INSERT INTO opportunity(
                        researcher_id, kind, status, funding, eligibility,
                        deadline, apply_url, email_invited, checked_at, origin, demo, note
                    ) VALUES (?, 'unknown', ?, ?, ?,
                              ?, ?, 'unknown', date('now'), ?, 0, ?)
                    """,
                    (rid, status, funding, eligibility, deadline, apply_url, orig, note),
                )
                count += 1
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        if progress and total:
            # Leave headroom for index rebuild (95–100).
            pct = min(90, int(90 * count / total))
            try:
                progress(max(2, pct))
            except Exception:
                pass

    # Refresh search indexes once after bulk write (directory must not rebuild every hit).
    if progress:
        try:
            progress(92)
        except Exception:
            pass
    try:
        from studio.search.hybrid import ensure_search_indexes

        ensure_search_indexes(conn, force=True)
    except Exception:
        # Import itself succeeded; index rebuild can happen on next forced refresh.
        pass
    if progress:
        try:
            progress(100)
        except Exception:
            pass
    return count
