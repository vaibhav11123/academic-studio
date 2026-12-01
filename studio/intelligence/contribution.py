"""Contribution intelligence — realistic, evidence-bound ways a student can help.

Never invent unpaid deliverables the student cannot support. Each suggestion
cites a confirmed student fact and a faculty publication/snippet.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from studio.matching import embedding_similarity, tokenize

# Experience signal → contribution verbs (scoped, preparatory — not promises of results)
CONTRIBUTION_PATTERNS: list[dict[str, Any]] = [
    {
        "id": "systems_benchmark",
        "signals": ("gpu", "cuda", "kernel", "systems", "compiler", "performance", "benchmark", "moe", "routing"),
        "verb": "benchmark",
        "template": (
            "Benchmark an aspect of {paper_short} using my experience with {student_short}, "
            "and report measurements rather than claiming new methods."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "ml_reproduce",
        "signals": ("machine learning", "deep learning", "model", "neural", "pytorch", "tensorflow", "training"),
        "verb": "reproduce",
        "template": (
            "Reproduce a published experiment related to {paper_short}, "
            "grounded in my work on {student_short}."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "data_validate",
        "signals": ("data", "dataset", "analysis", "statistics", "pandas", "sql", "etl"),
        "verb": "investigate",
        "template": (
            "Investigate or validate a dataset/result connected to {paper_short}, "
            "drawing on {student_short}."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "sim_parametric",
        "signals": ("simulation", "finite element", "cad", "mechanical", "parametric", "ansys", "comsol"),
        "verb": "simulate",
        "template": (
            "Run a focused simulation or parametric study relevant to {paper_short}, "
            "using skills from {student_short}."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "econ_empirical",
        "signals": ("econometrics", "causal", "empirical", "regression", "policy evaluation"),
        "verb": "reproduce",
        "template": (
            "Reproduce or extend an empirical check related to {paper_short}, "
            "building on {student_short}."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "humanities_synthesis",
        "signals": ("archive", "literature", "histori", "humanities", "textual", "corpus"),
        "verb": "synthesize",
        "template": (
            "Prepare a short literature or archival synthesis tied to {paper_short}, "
            "informed by {student_short}."
        ),
        "feasibility": "preparatory",
    },
    {
        "id": "bio_public_data",
        "signals": ("biology", "genomics", "assay", "bioinformatics", "sequencing", "protein"),
        "verb": "analyze",
        "template": (
            "Analyze a publicly available dataset related to {paper_short}, "
            "using preparation from {student_short}."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "swe_tooling",
        "signals": ("software", "testing", "ci", "reproducibility", "tooling", "open source", "python", "rust"),
        "verb": "improve",
        "template": (
            "Improve research tooling, tests, or reproducibility around {paper_short}, "
            "leveraging {student_short}."
        ),
        "feasibility": "scoped",
    },
    {
        "id": "beginner_prep",
        "signals": (),  # fallback
        "verb": "prepare",
        "template": (
            "Complete a preparatory reading and small exercise aligned with {paper_short}, "
            "building from {student_short}."
        ),
        "feasibility": "preparatory",
    },
]


def _short(text: str, n: int = 72) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if len(t) <= n:
        return t
    return t[: n - 1].rstrip() + "…"


def _confirmed(facts: list[dict[str, Any]], kinds: tuple[str, ...]) -> list[dict[str, Any]]:
    return [
        f
        for f in facts
        if f.get("confirmed") and (f.get("kind") or "") in kinds and (f.get("body") or "").strip()
    ]


def _match_pattern(student_blob: str) -> dict[str, Any]:
    low = student_blob.lower()
    tokens = set(tokenize(student_blob))
    best = CONTRIBUTION_PATTERNS[-1]
    best_hits = 0
    for pat in CONTRIBUTION_PATTERNS[:-1]:
        hits = 0
        for sig in pat["signals"]:
            if " " in sig:
                if sig in low:
                    hits += 2
            elif sig in tokens or sig in low:
                hits += 1
        if hits > best_hits:
            best_hits = hits
            best = pat
    return best


def suggest_contributions(
    conn: sqlite3.Connection,
    researcher_id: int,
    profile_facts: list[dict[str, Any]],
    *,
    limit: int = 5,
) -> dict[str, Any]:
    """Rank realistic contribution options grounded in profile + publications."""
    row = conn.execute(
        "SELECT id, display_name FROM researcher WHERE id = ?", (researcher_id,)
    ).fetchone()
    if not row:
        return {"ok": False, "message": "Researcher not found", "contributions": []}

    pubs = [
        dict(p)
        for p in conn.execute(
            """
            SELECT id, title, year, url, oa_url, abstract, doi, venue
            FROM publication WHERE researcher_id = ?
            ORDER BY CASE WHEN year IS NULL THEN 0 ELSE year END DESC
            LIMIT 12
            """,
            (researcher_id,),
        )
    ]
    projects = _confirmed(profile_facts, ("project",))
    skills = _confirmed(profile_facts, ("skill",))
    interests = _confirmed(profile_facts, ("interest",))
    student_items = projects + skills + interests
    if not student_items:
        return {
            "ok": True,
            "researcher_id": researcher_id,
            "researcher_name": row["display_name"],
            "contributions": [],
            "message": "Confirm projects or skills on your profile before proposing contributions.",
            "guardrail": (
                "Do not promise substantial unpaid work or results you cannot support with evidence."
            ),
        }
    if not pubs:
        return {
            "ok": True,
            "researcher_id": researcher_id,
            "researcher_name": row["display_name"],
            "contributions": [],
            "message": "Refresh research data to load publications before proposing contributions.",
            "guardrail": (
                "Do not invent papers, methods, or datasets. Contribution proposals need faculty evidence."
            ),
        }

    student_blob = " ".join(f.get("body") or "" for f in student_items)
    pattern = _match_pattern(student_blob)
    scored: list[dict[str, Any]] = []
    for pub in pubs:
        paper = pub.get("title") or ""
        abstract = pub.get("abstract") or ""
        lab_blob = f"{paper} {abstract}"
        # Pair each pub with best overlapping student fact
        best_fact = student_items[0]
        best_sim = -1.0
        for fact in student_items:
            sim = embedding_similarity(fact.get("body") or "", lab_blob)
            if sim > best_sim:
                best_sim = sim
                best_fact = fact
        if best_sim < 0.05 and not set(tokenize(best_fact.get("body") or "")) & set(
            tokenize(lab_blob)
        ):
            continue
        statement = pattern["template"].format(
            paper_short=_short(paper, 80),
            student_short=_short(best_fact.get("body") or "", 80),
        )
        scored.append(
            {
                "id": f"{pattern['id']}-pub{pub.get('id')}",
                "pattern_id": pattern["id"],
                "verb": pattern["verb"],
                "feasibility": pattern["feasibility"],
                "statement": statement,
                "student_fact": best_fact.get("body"),
                "student_kind": best_fact.get("kind"),
                "paper_title": paper,
                "paper_year": pub.get("year"),
                "paper_url": pub.get("oa_url") or pub.get("url") or "",
                "paper_doi": pub.get("doi") or "",
                "relevance": round(float(best_sim), 3),
                "promise_level": "inquiry",  # never a guaranteed deliverable
            }
        )

    scored.sort(key=lambda c: c["relevance"], reverse=True)
    top = scored[: max(1, limit)]
    return {
        "ok": True,
        "researcher_id": researcher_id,
        "researcher_name": row["display_name"],
        "contributions": top,
        "pattern_used": pattern["id"],
        "guardrail": (
            "These are inquiry-level contribution ideas grounded in your confirmed experience "
            "and the researcher's publications. Do not promise results you cannot deliver."
        ),
    }
