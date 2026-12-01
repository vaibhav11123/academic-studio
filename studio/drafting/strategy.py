"""Application strategy selection from available evidence + intent."""

from __future__ import annotations

from typing import Any

from studio.drafting.schemas import EvidenceItem, StrategyName, WritingPreferences


def select_strategy(
    evidence: list[EvidenceItem],
    *,
    prefs: WritingPreferences | None = None,
    opportunity: dict[str, Any] | None = None,
    prior_contact: bool = False,
    has_referral_target: bool = False,
) -> StrategyName:
    prefs = prefs or WritingPreferences()
    # Explicit user override via intent / emphasis (customer can force strategy)
    intent = (prefs.intent or "").strip().lower()
    emphasis = (prefs.emphasis or "").strip().lower()
    intent_map = {
        "phd": "phd_inquiry",
        "phd_inquiry": "phd_inquiry",
        "collaboration": "collaboration_inquiry",
        "collaboration_inquiry": "collaboration_inquiry",
        "remote": "collaboration_inquiry",
        "referral": "referral",
        "follow_up": "follow_up",
        "followup": "follow_up",
        "advertised_opening": "advertised_opening",
        "direct_application": "advertised_opening",
        "technical_contribution": "technical_contribution",
        "contribution": "technical_contribution",
        "publication_led": "publication_led",
        "research_discussion": "publication_led",
        "research_extension": "research_extension",
        "reproduction": "research_extension",
        "research_alignment": "research_alignment",
        "project_inquiry": "research_alignment",
        "learning_oriented": "learning_oriented",
        "exploratory": "learning_oriented",
    }
    if intent in intent_map:
        return intent_map[intent]  # type: ignore[return-value]
    if prior_contact or emphasis in {"follow_up", "relationship"}:
        return "follow_up"
    if has_referral_target or emphasis == "referral":
        return "referral"

    has_project = any(e.kind == "student_project" for e in evidence)
    has_course = any(e.kind == "student_coursework" for e in evidence)
    has_skill = any(e.kind == "student_skill" for e in evidence)
    has_pub = any(e.kind == "faculty_publication" for e in evidence)
    status = ((opportunity or {}).get("status") or "").lower()

    if status in {"stated-yes", "open", "accepting"}:
        return "advertised_opening"
    if emphasis in {"reproduction", "reproduce", "research_extension"} and has_pub and (
        has_project or has_skill
    ):
        return "research_extension"
    if has_pub and has_project:
        return "publication_led" if emphasis == "publication" else "technical_contribution"
    if has_project and has_skill:
        return "technical_contribution"
    if has_pub and (has_course or any(e.kind == "student_interest" for e in evidence)):
        return "research_alignment"
    if not has_project and (has_course or has_skill):
        return "learning_oriented"
    return "research_alignment"
