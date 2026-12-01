"""Academic lookalike discovery over the local library + research_edge graph.

Similarity is more than shared keywords: coauthor/citation edges, publication
overlap (embeddings), topics, and optional institutional proximity.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from studio.matching import embedding_similarity, tokenize


def _researcher_blob(conn: sqlite3.Connection, researcher_id: int) -> str:
    pubs = conn.execute(
        """
        SELECT title, abstract, venue FROM publication
        WHERE researcher_id = ? ORDER BY id DESC LIMIT 20
        """,
        (researcher_id,),
    ).fetchall()
    topics = ""
    row = conn.execute(
        "SELECT display_name, topics_json FROM researcher WHERE id = ?",
        (researcher_id,),
    ).fetchone()
    if row:
        topics = row["topics_json"] or ""
    parts = [row["display_name"] if row else "", topics]
    for p in pubs:
        parts.extend([p["title"] or "", p["abstract"] or "", p["venue"] or ""])
    return " ".join(parts)


def _edge_neighbors(conn: sqlite3.Connection, researcher_id: int) -> dict[str, float]:
    """Map related_name / to_id hints → edge weight boost."""
    boosts: dict[str, float] = {}
    try:
        rows = conn.execute(
            """
            SELECT related_name, kind, weight, to_id FROM research_edge
            WHERE researcher_id = ?
            """,
            (researcher_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return boosts
    for r in rows:
        key = (r["related_name"] or r["to_id"] or "").strip().lower()
        if not key:
            continue
        w = float(r["weight"] or 0.5)
        kind = (r["kind"] or "").lower()
        if kind in {"coauthor", "collaborator"}:
            w += 0.35
        elif kind in {"citation", "cites", "cited_by"}:
            w += 0.25
        boosts[key] = max(boosts.get(key, 0.0), w)
    return boosts


def lookalike_researchers(
    conn: sqlite3.Connection,
    seed_researcher_id: int,
    *,
    limit: int = 15,
) -> dict[str, Any]:
    """Find researchers similar to a seed using local graph + publication semantics."""
    seed = conn.execute(
        "SELECT id, display_name FROM researcher WHERE id = ?",
        (seed_researcher_id,),
    ).fetchone()
    if not seed:
        return {"ok": False, "message": "Seed researcher not found", "matches": []}

    seed_blob = _researcher_blob(conn, seed_researcher_id)
    if not tokenize(seed_blob):
        return {
            "ok": True,
            "seed_id": seed_researcher_id,
            "seed_name": seed["display_name"],
            "matches": [],
            "message": "Seed has little local publication text — enrich research data first.",
            "dimensions_used": [],
        }

    edge_boost = _edge_neighbors(conn, seed_researcher_id)
    seed_aff = conn.execute(
        """
        SELECT institution FROM affiliation
        WHERE researcher_id = ? AND is_current = 1
        ORDER BY id DESC LIMIT 1
        """,
        (seed_researcher_id,),
    ).fetchone()
    seed_inst = (seed_aff["institution"] if seed_aff else "") or ""

    candidates = conn.execute(
        """
        SELECT r.id, r.display_name, a.institution
        FROM researcher r
        LEFT JOIN affiliation a ON a.researcher_id = r.id AND a.is_current = 1
        WHERE r.id != ?
        """,
        (seed_researcher_id,),
    ).fetchall()

    scored: list[dict[str, Any]] = []
    for c in candidates:
        cid = int(c["id"])
        blob = _researcher_blob(conn, cid)
        if not tokenize(blob):
            continue
        sem = embedding_similarity(seed_blob, blob)
        name_key = (c["display_name"] or "").strip().lower()
        edge = edge_boost.get(name_key, 0.0)
        inst = c["institution"] or ""
        inst_bonus = 0.15 if seed_inst and inst and seed_inst.lower() == inst.lower() else 0.0
        # Soft topic token overlap
        st, ct = set(tokenize(seed_blob)), set(tokenize(blob))
        overlap = len(st & ct) / max(1, len(st | ct))
        score = 0.55 * sem + 0.25 * min(1.0, edge) + 0.15 * overlap + inst_bonus
        if score < 0.08:
            continue
        dimensions = []
        if sem >= 0.12:
            dimensions.append("publication_semantics")
        if edge > 0:
            dimensions.append("collaboration_or_citation_edge")
        if overlap >= 0.05:
            dimensions.append("shared_topics")
        if inst_bonus:
            dimensions.append("same_institution")
        # Opportunity id if present
        opp = conn.execute(
            """
            SELECT id FROM opportunity WHERE researcher_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (cid,),
        ).fetchone()
        scored.append(
            {
                "researcher_id": cid,
                "display_name": c["display_name"],
                "institution": inst,
                "score": round(score, 4),
                "dimensions": dimensions,
                "opportunity_id": int(opp["id"]) if opp else None,
                "why": (
                    f"Semantic overlap {sem:.2f}"
                    + (f"; graph edge {edge:.2f}" if edge else "")
                    + ("; same institution" if inst_bonus else "")
                ),
            }
        )

    scored.sort(key=lambda m: m["score"], reverse=True)
    top = scored[:limit]
    return {
        "ok": True,
        "seed_id": seed_researcher_id,
        "seed_name": seed["display_name"],
        "matches": top,
        "dimensions_used": sorted(
            {d for m in top for d in m.get("dimensions") or []}
        ),
        "note": (
            "Lookalikes use your local library and research edges — not a guarantee of openings."
        ),
    }


def lookalike_from_query(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 15,
) -> dict[str, Any]:
    """Resolve a seed by name/query then run lookalike."""
    q = (query or "").strip()
    if not q:
        return {"ok": False, "message": "Add a researcher name or topic seed.", "matches": []}
    row = conn.execute(
        """
        SELECT id FROM researcher
        WHERE display_name LIKE ?
        ORDER BY length(display_name) ASC LIMIT 1
        """,
        (f"%{q}%",),
    ).fetchone()
    if not row:
        # Fall back: researcher with strongest publication match to query
        pubs = conn.execute(
            """
            SELECT researcher_id, title, abstract FROM publication
            WHERE title LIKE ? OR IFNULL(abstract,'') LIKE ?
            LIMIT 40
            """,
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
        if not pubs:
            return {
                "ok": True,
                "matches": [],
                "message": f"No local researcher matched “{q}”. Collect or enrich first.",
            }
        best_id, best_s = int(pubs[0]["researcher_id"]), -1.0
        for p in pubs:
            s = embedding_similarity(q, f"{p['title'] or ''} {p['abstract'] or ''}")
            if s > best_s:
                best_s = s
                best_id = int(p["researcher_id"])
        return lookalike_researchers(conn, best_id, limit=limit)
    return lookalike_researchers(conn, int(row["id"]), limit=limit)
