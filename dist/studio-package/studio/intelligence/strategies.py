"""Communication strategy catalog — no universal email template."""

from __future__ import annotations

from typing import Any

from studio.drafting.schemas import StrategyName

STRATEGY_CATALOG: list[dict[str, Any]] = [
    {
        "id": "advertised_opening",
        "label": "Direct application",
        "when": "Confirmed advertised opening",
    },
    {
        "id": "technical_contribution",
        "label": "Contribution proposal",
        "when": "Relevant demonstrated skills + faculty publication evidence",
    },
    {
        "id": "publication_led",
        "label": "Research discussion",
        "when": "Substantive research question tied to a paper",
    },
    {
        "id": "research_extension",
        "label": "Reproduction proposal",
        "when": "Feasible experiment reproduction",
    },
    {
        "id": "research_alignment",
        "label": "Project inquiry",
        "when": "Relevant active research theme without a posted opening",
    },
    {
        "id": "phd_inquiry",
        "label": "Graduate supervision",
        "when": "Master’s or PhD inquiry",
    },
    {
        "id": "collaboration_inquiry",
        "label": "Collaboration",
        "when": "Complementary research experience",
    },
    {
        "id": "learning_oriented",
        "label": "Exploratory inquiry",
        "when": "Limited openings info; honest early-career ask",
    },
    {
        "id": "referral",
        "label": "Referral",
        "when": "Relevant adjacent researchers",
    },
    {
        "id": "follow_up",
        "label": "Relationship development / follow-up",
        "when": "Existing academic contact or prior send",
    },
]


def describe_strategy(name: StrategyName | str) -> dict[str, Any]:
    for row in STRATEGY_CATALOG:
        if row["id"] == name:
            return row
    return {"id": name, "label": str(name), "when": ""}
