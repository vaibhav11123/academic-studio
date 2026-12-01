"""Research landscape exploration from local graph + optional OpenAlex topics."""

from __future__ import annotations

import sqlite3
from typing import Any

from studio.matching import tokenize


def search_local_landscape(conn: sqlite3.Connection, query: str, *, limit: int = 25) -> dict[str, Any]:
    """Explore topics/researchers/works already in the local catalog (offline-safe)."""
    q = (query or "").strip()
    tokens = tokenize(q)
    out: dict[str, Any] = {
        "query": q,
        "topics": [],
        "researchers": [],
        "works": [],
        "institutions": [],
        "source": "local",
    }
    if not q:
        return out

    # Topics table
    try:
        rows = conn.execute(
            """
            SELECT id, name, openalex_id FROM topic
            WHERE name LIKE ? ORDER BY name LIMIT ?
            """,
            (f"%{q}%", limit),
        ).fetchall()
        out["topics"] = [dict(r) for r in rows]
    except sqlite3.OperationalError:
        pass

    like = f"%{q}%"
    researchers = conn.execute(
        """
        SELECT r.id, r.display_name, a.institution
        FROM researcher r
        LEFT JOIN affiliation a ON a.researcher_id = r.id AND a.is_current = 1
        WHERE r.display_name LIKE ?
           OR IFNULL(a.institution, '') LIKE ?
           OR IFNULL(r.topics_json, '') LIKE ?
        ORDER BY r.display_name
        LIMIT ?
        """,
        (like, like, like, limit),
    ).fetchall()
    out["researchers"] = [dict(r) for r in researchers]

    works = conn.execute(
        """
        SELECT p.id, p.title, p.year, p.doi, p.url, p.oa_url, p.source, r.display_name, r.id AS researcher_id
        FROM publication p
        JOIN researcher r ON r.id = p.researcher_id
        WHERE p.title LIKE ? OR IFNULL(p.abstract, '') LIKE ? OR IFNULL(p.venue, '') LIKE ?
        ORDER BY CASE WHEN p.year IS NULL THEN 0 ELSE p.year END DESC
        LIMIT ?
        """,
        (like, like, like, limit),
    ).fetchall()
    out["works"] = [dict(w) for w in works]

    try:
        inst = conn.execute(
            """
            SELECT id, name, ror_id, country FROM institution
            WHERE name LIKE ? ORDER BY name LIMIT ?
            """,
            (like, limit),
        ).fetchall()
        out["institutions"] = [dict(i) for i in inst]
    except sqlite3.OperationalError:
        # Fall back to distinct affiliations
        aff = conn.execute(
            """
            SELECT DISTINCT institution AS name FROM affiliation
            WHERE institution LIKE ? ORDER BY institution LIMIT ?
            """,
            (like, limit),
        ).fetchall()
        out["institutions"] = [{"name": a["name"], "ror_id": None} for a in aff]

    # Soft token ranking hint when query is multi-word
    if tokens and out["works"]:
        def _score(w: dict) -> int:
            blob = f"{w.get('title') or ''} {w.get('display_name') or ''}".lower()
            return sum(1 for t in tokens if t in blob)

        out["works"] = sorted(out["works"], key=_score, reverse=True)

    return out


def save_topic(conn: sqlite3.Connection, name: str, openalex_id: str | None = None) -> int:
    name = (name or "").strip()
    if not name:
        return 0
    if openalex_id:
        existing = conn.execute(
            "SELECT id FROM topic WHERE openalex_id = ?", (openalex_id,)
        ).fetchone()
        if existing:
            return int(existing["id"])
    existing = conn.execute(
        "SELECT id FROM topic WHERE lower(name) = lower(?)", (name,)
    ).fetchone()
    if existing:
        return int(existing["id"])
    cur = conn.execute(
        "INSERT INTO topic(name, openalex_id) VALUES (?, ?)",
        (name, openalex_id),
    )
    return int(cur.lastrowid)


def reading_roadmap(conn: sqlite3.Connection, query: str, *, limit: int = 12) -> list[dict[str, Any]]:
    """Structured reading list from local works matching a field/lab query."""
    landscape = search_local_landscape(conn, query, limit=limit * 2)
    works = landscape.get("works") or []
    # Prefer DOI/OA and newer years
    def _key(w: dict) -> tuple:
        year = w.get("year") or 0
        has_oa = 1 if w.get("oa_url") or w.get("url") else 0
        return (has_oa, year)

    ordered = sorted(works, key=_key, reverse=True)[:limit]
    roadmap = []
    for i, w in enumerate(ordered):
        stage = "start" if i < 3 else ("core" if i < 8 else "deeper")
        roadmap.append(
            {
                "stage": stage,
                "title": w.get("title"),
                "year": w.get("year"),
                "doi": w.get("doi"),
                "url": w.get("oa_url") or w.get("url"),
                "author": w.get("display_name"),
                "researcher_id": w.get("researcher_id"),
                "provenance": "local_catalog",
            }
        )
    return roadmap


def interview_brief(conn: sqlite3.Connection, researcher_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM researcher WHERE id = ?", (researcher_id,)
    ).fetchone()
    if not row:
        return {"ok": False, "message": "Researcher not found"}
    pubs = conn.execute(
        """
        SELECT title, year, doi, url, oa_url, abstract, venue, source
        FROM publication WHERE researcher_id = ?
        ORDER BY CASE WHEN year IS NULL THEN 0 ELSE year END DESC LIMIT 8
        """,
        (researcher_id,),
    ).fetchall()
    awards = []
    try:
        awards = conn.execute(
            """
            SELECT title, funder, award_id, url, source FROM funding_award
            WHERE researcher_id = ? ORDER BY id DESC LIMIT 5
            """,
            (researcher_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        pass
    edges = []
    try:
        edges = conn.execute(
            """
            SELECT related_name, kind, label, source FROM research_edge
            WHERE researcher_id = ?
            ORDER BY CASE WHEN weight IS NULL THEN 0 ELSE weight END DESC LIMIT 8
            """,
            (researcher_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        pass
    return {
        "ok": True,
        "researcher": dict(row),
        "talking_points": [
            {
                "title": p["title"],
                "year": p["year"],
                "url": p["oa_url"] or p["url"],
                "venue": p["venue"],
                "snippet": (p["abstract"] or "")[:280],
                "certainty": "verified" if p["doi"] or p["url"] else "local",
            }
            for p in pubs
        ],
        "funding_signals": [dict(a) for a in awards],
        "related": [dict(e) for e in edges],
        "vacancy_disclaimer": (
            "Grant records and publications are not confirmation of student openings."
        ),
    }


def proposal_outline(
    conn: sqlite3.Connection,
    researcher_id: int,
    profile_facts: list[dict[str, Any]],
) -> dict[str, Any]:
    from studio.intelligence.contribution import suggest_contributions

    brief = interview_brief(conn, researcher_id)
    if not brief.get("ok"):
        return brief
    interests = [f["body"] for f in profile_facts if f.get("kind") == "interest" and f.get("confirmed")]
    skills = [f["body"] for f in profile_facts if f.get("kind") == "skill" and f.get("confirmed")]
    projects = [f["body"] for f in profile_facts if f.get("kind") == "project" and f.get("confirmed")]
    pubs = brief.get("talking_points") or []
    contrib = suggest_contributions(conn, researcher_id, profile_facts, limit=4)
    contrib_bullets = [
        c["statement"] for c in (contrib.get("contributions") or []) if c.get("statement")
    ] or [
        "Confirm projects/skills and refresh publications to generate grounded contribution options.",
        "Do not invent methods, datasets, or funding not in evidence.",
    ]
    return {
        "ok": True,
        "title": f"Research direction with {brief['researcher'].get('display_name')}",
        "sections": [
            {
                "heading": "Motivation",
                "bullets": interests[:3] or ["(Add confirmed interests on your profile)"],
                "grounding": "profile",
            },
            {
                "heading": "Related work in this group",
                "bullets": [p["title"] for p in pubs[:5]] or ["(Refresh research data for publications)"],
                "grounding": "publications",
            },
            {
                "heading": "Your relevant preparation",
                "bullets": (projects + skills)[:5] or ["(Confirm projects/skills on your profile)"],
                "grounding": "profile",
            },
            {
                "heading": "Proposed contribution",
                "bullets": contrib_bullets,
                "grounding": "contribution_intelligence",
                "guardrail": contrib.get("guardrail"),
                "items": contrib.get("contributions") or [],
            },
        ],
        "vacancy_disclaimer": brief.get("vacancy_disclaimer"),
        "contributions": contrib,
    }
