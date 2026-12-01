"""Research Match Intelligence — explainable compatibility, not acceptance probability.

Part P score (live-dynamic weights):
  S = w_t T + w_m M + w_e E + w_c C + w_f F + w_a A

Eligibility / contact instructions are hard gates outside this score.
Funding context F is soft and evidence-bound — never invents openings.
Weights update live via ``matching_weights.adapt_weights_live``.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from studio.matching import embedding_similarity, overlap_score
from studio.matching_weights import (
    MatchWeights,
    adapt_weights_live,
    load_weights,
    weighted_score,
)

# Kept for import compatibility; prefer load_weights / adapt_weights_live.
TOPIC_W = 0.25
PUB_W = 0.15
SKILL_W = 0.15
EXP_W = 0.20


@dataclass
class MatchBreakdown:
    overall: int  # 0–100 research compatibility index (NOT acceptance probability)
    topic: int
    skills: int
    publications: int
    experience: int
    method: int = 0
    contribution: int = 0
    funding_context: int = 0
    opportunity: int = 0
    label: str = ""
    why: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    recruitment_note: str = ""
    funding_note: str = ""
    weights: dict[str, Any] = field(default_factory=dict)
    disclaimer: str = (
        "Compatibility is not an acceptance probability. "
        "Recruitment and funding are shown separately. "
        "Component weights update live from your profile and workspace outcomes."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _pct(x: float) -> int:
    return max(0, min(100, int(round(100 * x))))


def _label(overall: int) -> str:
    if overall >= 80:
        return "Strong research alignment"
    if overall >= 60:
        return "Promising research alignment"
    if overall >= 40:
        return "Partial research alignment"
    if overall > 0:
        return "Limited research alignment"
    return "Insufficient evidence to score"


_MODE_KIND_HINTS = {
    "internship": {"internship", "summer", "unknown", "ra"},
    "phd": {"phd", "programme", "fellowship", "unknown"},
    "visiting": {"visit", "visiting", "collaboration", "unknown"},
    "ra": {"ra", "internship", "unknown"},
}


def explain_match(
    profile_facts: list[dict[str, Any]],
    opportunity: dict[str, Any],
    publications: list[dict[str, Any]],
    *,
    applicant_mode: str | None = None,
    funding_need: str | None = None,
    degree_level: str | None = None,
    conn=None,
    weights: MatchWeights | None = None,
    adapt: bool = True,
) -> MatchBreakdown:
    projects = [f for f in profile_facts if f.get("kind") == "project" and f.get("confirmed")]
    skills = [f for f in profile_facts if f.get("kind") == "skill" and f.get("confirmed")]
    interests = [f for f in profile_facts if f.get("kind") == "interest" and f.get("confirmed")]
    coursework = [f for f in profile_facts if f.get("kind") == "coursework" and f.get("confirmed")]

    if weights is None:
        if adapt and conn is not None:
            weights = adapt_weights_live(conn, profile_facts=profile_facts, persist=True)
        elif adapt:
            weights = adapt_weights_live(None, profile_facts=profile_facts, persist=False)
        else:
            weights = load_weights(conn)

    student_topic = " ".join(f.get("body", "") for f in (interests + projects + coursework))
    student_skills = " ".join(f.get("body", "") for f in skills)
    student_exp = " ".join(f.get("body", "") for f in (projects + coursework))
    lab_text = " ".join(
        filter(
            None,
            [
                opportunity.get("note") or "",
                opportunity.get("kind") or "",
                " ".join(p.get("title") or "" for p in publications),
                " ".join((p.get("abstract") or "")[:400] for p in publications),
                " ".join(p.get("venue") or "" for p in publications),
            ],
        )
    )

    # T — topic
    topic_s, topic_tok = overlap_score(student_topic, lab_text)
    topic_s = max(topic_s, embedding_similarity(student_topic, lab_text) * 0.9)

    # M — methodological / publication relevance
    method_s = 0.0
    best_pub = None
    for pub in publications:
        blob = f"{pub.get('title') or ''} {pub.get('abstract') or ''}"
        s = max(overlap_score(student_topic, blob)[0], embedding_similarity(student_topic, blob))
        # Method cues in skills/projects vs abstract
        s = max(s, overlap_score(student_skills + " " + student_exp, blob)[0] * 0.9)
        if s > method_s:
            method_s = s
            best_pub = pub

    # E — demonstrated experience
    exp_s, exp_tok = overlap_score(student_exp, lab_text)
    if projects:
        exp_s = max(exp_s, min(1.0, exp_s + 0.15))

    # C — feasible contribution (skills × lab needs)
    contrib_s, skill_tok = overlap_score(student_skills, lab_text)
    if skill_tok and projects:
        contrib_s = max(contrib_s, min(1.0, contrib_s + 0.1))

    # F — funding context (soft; 0 when unknown — never invent)
    funding = (opportunity.get("funding") or "unknown").lower()
    fund_s = 0.0
    if funding in {"stated-yes", "yes"}:
        fund_s = 1.0 if funding_need == "need_funded" else 0.55
    elif funding in {"stated-no", "no"}:
        fund_s = 0.15 if funding_need == "need_funded" else 0.35
    else:
        fund_s = 0.25  # unknown — weak neutral context, not a fake opening

    # A — opportunity alignment (kind vs applicant mode)
    mode = (applicant_mode or "").lower().strip()
    kind = (opportunity.get("kind") or "unknown").lower().strip()
    opp_s = 0.35
    if mode and mode in _MODE_KIND_HINTS:
        allowed = _MODE_KIND_HINTS[mode]
        if kind in allowed and kind not in {"", "unknown"}:
            opp_s = 0.9
        elif kind in {"", "unknown"}:
            opp_s = 0.45
        else:
            opp_s = 0.15

    components = {
        "topic": topic_s,
        "method": method_s,
        "experience": exp_s,
        "contribution": contrib_s,
        "funding_context": fund_s,
        "opportunity": opp_s,
    }
    overall = weighted_score(components, weights)

    why: list[str] = []
    gaps: list[str] = []

    if topic_tok and (interests or projects or coursework):
        src = (interests or projects or coursework)[0]["body"]
        why.append(
            f"Your interests around “{src[:120]}” overlap with this lab’s sourced research themes."
        )
    if skill_tok and skills:
        why.append(
            f"Your skill “{skills[0]['body'][:100]}” appears relevant to the lab description or publications."
        )
    if best_pub and best_pub.get("title") and method_s > 0.05:
        doi = best_pub.get("doi") or ""
        cite = f"Relevant publication: “{best_pub['title'][:140]}”"
        if doi:
            cite += f" (DOI {doi})"
        if best_pub.get("source"):
            cite += f" · source {best_pub['source']}"
        why.append(cite + ".")
    if projects:
        why.append(f"Confirmed project evidence: “{projects[0]['body'][:120]}”.")
    elif coursework and not projects:
        why.append("No confirmed research project yet — scoring uses coursework and interests.")
        gaps.append("Limited research project evidence; consider confirming a project or lab experience.")
    if not skills:
        gaps.append("Add confirmed technical skills to improve contribution alignment.")
    if not publications:
        gaps.append("No sourced publications on file for this researcher in the local catalog.")
    if contrib_s < 0.05 and skills:
        gaps.append("Limited overlap between your skills and this lab’s published focus.")

    if mode and mode in _MODE_KIND_HINTS:
        allowed = _MODE_KIND_HINTS[mode]
        if kind not in allowed and kind not in {"", "unknown"}:
            gaps.append(
                f"Your goal is “{mode}” but this record is labeled “{kind}” — verify fit before applying."
            )
        elif kind in allowed and kind != "unknown":
            why.append(f"Opportunity kind “{kind}” aligns with your stated goal ({mode}).")

    if degree_level:
        why.append(f"Matching with degree level: {degree_level}.")

    status = (opportunity.get("status") or "unknown").lower()
    recruitment_note = {
        "stated-yes": "Confirmed opening (as recorded in catalog).",
        "stated-no": "Not currently recruiting (as recorded).",
        "unknown": "Recruitment unconfirmed — treat as potential supervisor.",
    }.get(status, f"Recruitment status: {status}.")
    funding_note = {
        "stated-yes": "Funding stated yes in catalog (verify independently).",
        "stated-no": "Funding stated no in catalog.",
        "unknown": "Funding unconfirmed.",
    }.get(funding, f"Funding: {funding}.")
    if funding_need == "need_funded" and funding in {"stated-no", "unknown"}:
        funding_note += " Your profile prefers funded roles — treat this as a constraint gate, not silent score theater."
    funding_note += " Grant records elsewhere are not vacancies."
    wdict = weights.normalized().as_dict()
    why.append(
        "Live weights: "
        + ", ".join(f"{k}={wdict[k]:.0%}" for k in ("topic", "method", "experience", "contribution", "funding_context", "opportunity"))
        + f" · source={wdict.get('source')} · adaptations={wdict.get('adaptations')}."
    )

    return MatchBreakdown(
        overall=_pct(overall),
        topic=_pct(topic_s),
        skills=_pct(contrib_s),  # UI label "Technical skills" ← contribution facet
        publications=_pct(method_s),  # UI label "Relevant publications" ← method facet
        experience=_pct(exp_s),
        method=_pct(method_s),
        contribution=_pct(contrib_s),
        funding_context=_pct(fund_s),
        opportunity=_pct(opp_s),
        label=_label(_pct(overall)),
        why=why[:7],
        gaps=gaps[:5],
        recruitment_note=recruitment_note,
        funding_note=funding_note,
        weights=wdict,
    )


def attach_match_intel_to_shortlist(conn) -> int:
    """Refresh shortlist_item.rank_explanation with MatchBreakdown JSON."""
    facts = [
        dict(r)
        for r in conn.execute(
            "SELECT kind, body, confirmed FROM profile_fact WHERE confirmed = 1"
        )
    ]
    # One live adaptation pass for the whole rebuild
    adapt_weights_live(conn, profile_facts=facts, persist=True)
    rows = conn.execute("SELECT opportunity_id FROM shortlist_item").fetchall()
    n = 0
    for row in rows:
        oid = row["opportunity_id"]
        opp = conn.execute("SELECT * FROM opportunity WHERE id=?", (oid,)).fetchone()
        if not opp:
            continue
        pubs = [
            dict(p)
            for p in conn.execute(
                "SELECT title, year, url, abstract FROM publication WHERE researcher_id=?",
                (opp["researcher_id"],),
            )
        ]
        breakdown = explain_match(facts, dict(opp), pubs, conn=conn, adapt=False)
        payload = {
            "intel": breakdown.to_dict(),
            "reasons": [
                {"type": "topic", "applicant": w, "source": "", "url": ""} for w in breakdown.why
            ],
        }
        conn.execute(
            """
            UPDATE shortlist_item
            SET rank_score = ?, rank_explanation = ?
            WHERE opportunity_id = ?
            """,
            (breakdown.overall / 100.0, json.dumps(payload), oid),
        )
        n += 1
    return n
