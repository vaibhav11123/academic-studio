"""Product journey — one loop across Studio workspaces.

Collect → Discover → Opportunities → Prepare → AI → Campaign → Mail
"""

from __future__ import annotations

from typing import Any

# Ordered product loop (primary) — AI is optional but first-class in the loop
JOURNEY_STEPS: list[dict[str, str]] = [
    {
        "id": "collect",
        "label": "Collect",
        "href": "/start",
        "detail": "Expand library — faculty directories, CSV, URL",
    },
    {
        "id": "discover",
        "label": "Discover",
        "href": "/directory",
        "detail": "Browse researchers, landscape, funding",
    },
    {
        "id": "opportunities",
        "label": "Opportunities",
        "href": "/shortlist?view=recommended",
        "detail": "Ranked fits from your profile",
    },
    {
        "id": "prepare",
        "label": "Prepare",
        "href": "/drafts",
        "detail": "Evidence-bound letters and packs",
    },
    {
        "id": "ai",
        "label": "AI",
        "href": "/ai",
        "detail": "Optional BYOAI — polish evidenced sentences only",
    },
    {
        "id": "campaign",
        "label": "Campaign",
        "href": "/planner",
        "detail": "Initial sends and follow-ups",
    },
    {
        "id": "mail",
        "label": "Mail",
        "href": "/mail",
        "detail": "Approve then send or export .eml",
    },
]

# Map template `nav` values → journey step id (None = hide rail)
_NAV_TO_STEP: dict[str, str | None] = {
    "start": "collect",
    "reader": "collect",
    "directory": "discover",
    "discover": "discover",
    "research": "discover",
    "funding": "discover",
    "compare": "discover",
    "demo": "discover",
    "shortlist": "opportunities",
    "matches": "opportunities",
    "opportunities": "opportunities",
    "drafts": "prepare",
    "prepare": "prepare",
    "planner": "campaign",
    "tracker": "campaign",
    "return": "campaign",
    "mail": "mail",
    "ai": "ai",
    "dashboard": "workspace",
    "workspace": "workspace",
    "connections": "workspace",
    "backup": "workspace",
    "profile": "profile",
    "activate": None,
    "help": None,
    "offer": None,
    "hosted": None,
}


def journey_current_for_nav(nav: str) -> str | None:
    if not nav:
        return None
    if nav in _NAV_TO_STEP:
        return _NAV_TO_STEP[nav]
    return None


def journey_context(nav: str = "", **extra: Any) -> dict[str, Any]:
    """Fields merged into every template ctx for interconnection UI."""
    current = extra.get("journey_current")
    if current is None:
        current = journey_current_for_nav(nav)
    show = current is not None and current not in {None}
    # Always show on primary loop pages; workspace/profile get a compact rail too
    if current in {"workspace", "profile"}:
        show = True
    steps = list(JOURNEY_STEPS)
    return {
        "journey_steps": steps,
        "journey_current": current,
        "show_journey": bool(show and current),
        "journey_next": _next_step(current),
        "journey_prev": _prev_step(current),
    }


def _index(step_id: str | None) -> int:
    if not step_id:
        return -1
    for i, s in enumerate(JOURNEY_STEPS):
        if s["id"] == step_id:
            return i
    return -1


def _next_step(step_id: str | None) -> dict[str, str] | None:
    i = _index(step_id)
    if i < 0 or i >= len(JOURNEY_STEPS) - 1:
        # workspace/profile → suggest Collect or Campaign
        if step_id in {"workspace", "profile"}:
            return JOURNEY_STEPS[0]
        return None
    return JOURNEY_STEPS[i + 1]


def _prev_step(step_id: str | None) -> dict[str, str] | None:
    i = _index(step_id)
    if i <= 0:
        return None
    return JOURNEY_STEPS[i - 1]
