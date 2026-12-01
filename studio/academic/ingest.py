"""Persist enrichment results into studio.sqlite with graceful column checks."""

from __future__ import annotations

import json
import sqlite3
from typing import Iterable

from studio.academic.types import FundingAward, RelatedEdge, Work
from studio.identity import attach_external_id


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r["name"] if isinstance(r, sqlite3.Row) else r[1] for r in rows}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def upsert_publication(conn: sqlite3.Connection, researcher_id: int, work: Work) -> int:
    """Upsert by DOI when present, else title+year. Returns publication id."""
    cols = _columns(conn, "publication")
    doi = (work.doi or "").strip().lower() or None
    title = (work.title or "").strip()
    if not title:
        return 0

    existing = None
    if doi and "doi" in cols:
        existing = conn.execute(
            "SELECT id FROM publication WHERE researcher_id = ? AND lower(doi) = ?",
            (researcher_id, doi),
        ).fetchone()
    if existing is None:
        if work.year is not None:
            existing = conn.execute(
                """
                SELECT id FROM publication
                WHERE researcher_id = ? AND lower(title) = lower(?) AND year = ?
                """,
                (researcher_id, title, work.year),
            ).fetchone()
        else:
            existing = conn.execute(
                """
                SELECT id FROM publication
                WHERE researcher_id = ? AND lower(title) = lower(?) AND year IS NULL
                """,
                (researcher_id, title),
            ).fetchone()

    fields: dict[str, object] = {"title": title}
    if "year" in cols:
        fields["year"] = work.year
    if "url" in cols:
        fields["url"] = work.url
    if "abstract" in cols:
        fields["abstract"] = work.abstract
    if "doi" in cols:
        fields["doi"] = doi
    if "external_work_id" in cols and work.external_work_id:
        fields["external_work_id"] = work.external_work_id
    if "source" in cols and work.source:
        fields["source"] = work.source
    if "venue" in cols:
        fields["venue"] = work.venue
    if "cite_count" in cols and work.cite_count is not None:
        fields["cite_count"] = work.cite_count
    if "oa_url" in cols and work.oa_url:
        fields["oa_url"] = work.oa_url
    if "fetched_at" in cols:
        fields["fetched_at"] = conn.execute("SELECT datetime('now')").fetchone()[0]

    if existing:
        pid = int(existing["id"] if isinstance(existing, sqlite3.Row) else existing[0])
        sets = ", ".join(f"{k}=?" for k in fields if k != "title")
        vals = [fields[k] for k in fields if k != "title"]
        if sets:
            conn.execute(
                f"UPDATE publication SET {sets} WHERE id = ?",
                (*vals, pid),
            )
        return pid

    fields["researcher_id"] = researcher_id
    keys = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    cur = conn.execute(
        f"INSERT INTO publication({keys}) VALUES ({placeholders})",
        tuple(fields.values()),
    )
    return int(cur.lastrowid)


def upsert_works(
    conn: sqlite3.Connection, researcher_id: int, works: Iterable[Work]
) -> int:
    n = 0
    for w in works:
        if upsert_publication(conn, researcher_id, w):
            n += 1
    return n


def write_funding_awards(
    conn: sqlite3.Connection, researcher_id: int, awards: Iterable[FundingAward]
) -> int:
    if not _table_exists(conn, "funding_award"):
        return 0
    n = 0
    for a in awards:
        title = (a.title or "").strip()
        if not title:
            continue
        try:
            conn.execute(
                """
                INSERT INTO funding_award(
                    researcher_id, title, funder, award_id, amount, currency,
                    start_date, end_date, pi_name, abstract, url, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, award_id) DO UPDATE SET
                    title = excluded.title,
                    funder = excluded.funder,
                    amount = excluded.amount,
                    currency = excluded.currency,
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    pi_name = excluded.pi_name,
                    abstract = excluded.abstract,
                    url = excluded.url,
                    researcher_id = COALESCE(excluded.researcher_id, funding_award.researcher_id),
                    fetched_at = datetime('now')
                """,
                (
                    researcher_id,
                    title,
                    a.funder or "",
                    a.award_id,
                    a.amount,
                    a.currency,
                    a.start_date,
                    a.end_date,
                    a.pi_name,
                    a.abstract,
                    a.url,
                    a.source or "",
                ),
            )
            n += 1
        except sqlite3.IntegrityError:
            # award_id may be NULL — fall back to insert-or-ignore by title+funder
            exists = conn.execute(
                """
                SELECT id FROM funding_award
                WHERE researcher_id = ? AND title = ? AND funder = ? AND source = ?
                """,
                (researcher_id, title, a.funder or "", a.source or ""),
            ).fetchone()
            if exists:
                continue
            conn.execute(
                """
                INSERT INTO funding_award(
                    researcher_id, title, funder, award_id, amount, currency,
                    start_date, end_date, pi_name, abstract, url, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    researcher_id,
                    title,
                    a.funder or "",
                    a.award_id,
                    a.amount,
                    a.currency,
                    a.start_date,
                    a.end_date,
                    a.pi_name,
                    a.abstract,
                    a.url,
                    a.source or "",
                ),
            )
            n += 1
    return n


def write_research_edges(
    conn: sqlite3.Connection, researcher_id: int, edges: Iterable[RelatedEdge]
) -> int:
    if not _table_exists(conn, "research_edge"):
        return 0
    n = 0
    for e in edges:
        try:
            conn.execute(
                """
                INSERT INTO research_edge(
                    researcher_id, related_name, related_external_id, related_source,
                    kind, weight, label, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(researcher_id, related_external_id, kind, source) DO UPDATE SET
                    related_name = excluded.related_name,
                    weight = excluded.weight,
                    label = excluded.label,
                    fetched_at = datetime('now')
                """,
                (
                    researcher_id,
                    e.related_name or e.label,
                    e.to_id,
                    e.source,
                    e.kind,
                    e.weight,
                    e.label,
                    e.source or "",
                ),
            )
            n += 1
        except sqlite3.IntegrityError:
            continue
    return n


def attach_ids(
    conn: sqlite3.Connection,
    researcher_id: int,
    pairs: Iterable[tuple[str, str]],
) -> list[str]:
    results = []
    for source, external_id in pairs:
        if not source or not external_id:
            continue
        results.append(attach_external_id(conn, researcher_id, source, external_id))
    return results


def update_researcher_enrichment(
    conn: sqlite3.Connection,
    researcher_id: int,
    *,
    status: str,
    topics: list[str] | None = None,
) -> None:
    cols = _columns(conn, "researcher")
    sets: list[str] = []
    vals: list[object] = []
    if "enrich_status" in cols:
        sets.append("enrich_status = ?")
        vals.append(status)
    if "enriched_at" in cols:
        sets.append("enriched_at = datetime('now')")
    if "topics_json" in cols and topics is not None:
        sets.append("topics_json = ?")
        vals.append(json.dumps(topics))
    if not sets:
        return
    vals.append(researcher_id)
    conn.execute(f"UPDATE researcher SET {', '.join(sets)} WHERE id = ?", vals)
