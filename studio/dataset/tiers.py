"""Application-decision readiness tiers (Tier A/B/C/Quarantine).

North star: maximize Tier A decision-ready researchers — not sparse field fill.
Never invent sources to inflate tiers.
"""

from __future__ import annotations

from typing import Any

TIER_A = "A"
TIER_B = "B"
TIER_C = "C"
TIER_Q = "Q"


def classify_row(row: dict[str, Any]) -> dict[str, Any]:
    """Classify one researcher/application profile.

    Tier A: identity + contact + research signal + at least one decision facet
            (opportunity/funding/eligibility/contact_rule) with evidence pointer.
    Tier B: identity + contact + research signal; decision facets incomplete.
    Tier C: identity only / thin research.
    Tier Q: rights/personal_data/quality quarantine.
    """
    flags: list[str] = []
    name = _s(row.get("display_name") or row.get("name"))
    email = _s(row.get("email"))
    uni = _s(row.get("university") or row.get("institution"))
    paper = _s(row.get("paper_title") or row.get("publication_title"))
    topics = _s(row.get("topics") or row.get("research_interests"))
    rights = _s(row.get("rights_status") or row.get("licence_status")).lower()
    personal = _s(row.get("personal_data_basis") or row.get("personal_data")).lower()
    funding = _s(row.get("funding") or row.get("funding_hint"))
    opportunity = _s(row.get("opportunity") or row.get("opening_type"))
    contact_rule = _s(row.get("contact_rule") or row.get("outreach_note"))
    evidence = _s(row.get("evidence_url") or row.get("source_url") or row.get("paper_url"))

    if rights in {"blocked", "unknown", "disputed"} or personal in {"no_basis", "withdrawn"}:
        return {"tier": TIER_Q, "flags": ["rights_or_personal_data"], "reason": "Quarantine"}

    if not name:
        return {"tier": TIER_Q, "flags": ["missing_name"], "reason": "Quarantine"}

    has_contact = bool(email) and "@" in email
    has_research = bool(paper or topics)
    decision_facets = sum(bool(x) for x in (funding, opportunity, contact_rule))
    has_evidence = bool(evidence)

    if has_contact and has_research and decision_facets >= 1 and has_evidence:
        return {
            "tier": TIER_A,
            "flags": flags,
            "reason": "Decision-ready profile with evidence",
        }
    if has_contact and has_research:
        if decision_facets == 0:
            flags.append("missing_decision_facet")
        if not has_evidence:
            flags.append("missing_evidence")
        return {"tier": TIER_B, "flags": flags, "reason": "Contact + research; incomplete decision layer"}
    if name and (uni or has_contact or has_research):
        flags.append("thin_profile")
        return {"tier": TIER_C, "flags": flags, "reason": "Thin identity/research"}
    return {"tier": TIER_Q, "flags": ["unusable"], "reason": "Quarantine"}


def remediate_flagged_cell(row: dict[str, Any], field: str, value: Any, *, source: str) -> dict[str, Any]:
    """Apply a remediation only when a real source is provided — never invent."""
    if not _s(source):
        raise ValueError("Refuse to fill without source")
    out = dict(row)
    out[field] = value
    hist = list(out.get("_remediation") or [])
    hist.append({"field": field, "source": source})
    out["_remediation"] = hist
    return out


def summarize_tiers(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts = {TIER_A: 0, TIER_B: 0, TIER_C: 0, TIER_Q: 0}
    classified = []
    for r in rows:
        c = classify_row(r)
        counts[c["tier"]] = counts.get(c["tier"], 0) + 1
        classified.append({**c, "id": r.get("canonical_id") or r.get("email") or r.get("name")})
    total = max(1, sum(counts.values()))
    return {
        "counts": counts,
        "tier_a_rate": round(counts[TIER_A] / total, 4),
        "n": sum(counts.values()),
        "rows": classified,
    }


def local_import_status() -> dict[str, Any]:
    """Used by get_dataset_coverage — licensed / bundled / BYO import present?"""
    try:
        from studio.db import connect

        conn = connect()
        try:
            bundled = conn.execute(
                "SELECT COUNT(*) AS c FROM researcher WHERE origin = 'bundled'"
            ).fetchone()["c"]
            imported = conn.execute(
                "SELECT COUNT(*) AS c FROM researcher WHERE origin IN ('import', 'faculty')"
            ).fetchone()["c"]
            # Mini seed is a handful of bundled demo rows — require a real pack size.
            licensed = bundled >= 20 or imported >= 5
            return {
                "licensed": licensed,
                "bundled_researchers": bundled,
                "imported_researchers": imported,
                "tier_counts": {
                    "bundled": bundled,
                    "import": imported,
                },
            }
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return {"licensed": False, "tier_counts": {}}


def _s(v: Any) -> str:
    return str(v or "").strip()
