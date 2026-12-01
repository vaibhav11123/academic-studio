"""Prepare-workspace helpers: skill gaps from match intel + reading/proposal briefs."""

from __future__ import annotations

import sqlite3
from typing import Any

from studio.academic.landscape import interview_brief, proposal_outline, reading_roadmap
from studio.match_intel import explain_match


def skill_gaps_for_opportunity(
    conn: sqlite3.Connection,
    opportunity_id: int,
    profile_facts: list[dict[str, Any]],
) -> dict[str, Any]:
    opp = conn.execute(
        "SELECT * FROM opportunity WHERE id = ?", (opportunity_id,)
    ).fetchone()
    if not opp:
        return {"ok": False, "message": "Opportunity not found"}
    pubs = [
        dict(p)
        for p in conn.execute(
            """
            SELECT title, year, url, abstract, doi, venue, source
            FROM publication WHERE researcher_id = ?
            """,
            (opp["researcher_id"],),
        )
    ]
    intel = explain_match(profile_facts, dict(opp), pubs)
    return {
        "ok": True,
        "gaps": intel.gaps,
        "why": intel.why,
        "label": intel.label,
        "overall": intel.overall,
        "funding_note": intel.funding_note,
        "recruitment_note": intel.recruitment_note,
        "disclaimer": intel.disclaimer,
    }


def prepare_pack(conn: sqlite3.Connection, researcher_id: int, query: str = "") -> dict[str, Any]:
    from studio.intelligence.contribution import suggest_contributions
    from studio.intelligence.followups import followup_plan
    from studio.intelligence.lookalike import lookalike_researchers
    from studio.intelligence.strategies import STRATEGY_CATALOG

    facts = [
        dict(r)
        for r in conn.execute(
            "SELECT kind, body, confirmed FROM profile_fact WHERE confirmed = 1"
        )
    ]
    name_row = conn.execute(
        "SELECT display_name FROM researcher WHERE id = ?", (researcher_id,)
    ).fetchone()
    q = query or (name_row["display_name"] if name_row else "")
    contrib = suggest_contributions(conn, researcher_id, facts, limit=5)
    gaps = None
    opp = conn.execute(
        """
        SELECT id FROM opportunity WHERE researcher_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (researcher_id,),
    ).fetchone()
    if opp:
        gaps = skill_gaps_for_opportunity(conn, int(opp["id"]), facts)
    interview = interview_brief(conn, researcher_id)
    # Enrich interview brief with prep gaps when match intel exists
    if gaps and gaps.get("ok") and interview.get("ok"):
        interview = {
            **interview,
            "prep_gaps": gaps.get("gaps") or [],
            "alignment_why": gaps.get("why") or [],
            "likely_themes": [
                (g.get("missing") or g.get("gap") or str(g))
                if isinstance(g, dict)
                else str(g)
                for g in (gaps.get("gaps") or [])[:5]
            ],
        }
    return {
        "roadmap": reading_roadmap(conn, q),
        "interview": interview,
        "proposal": proposal_outline(conn, researcher_id, facts),
        "contributions": contrib,
        "lookalikes": lookalike_researchers(conn, researcher_id, limit=8),
        "followup_plan": followup_plan(
            has_new_project=any(f.get("kind") == "project" for f in facts),
            has_new_paper_link=bool((interview.get("talking_points") or [])),
        ),
        "strategies": STRATEGY_CATALOG,
    }
