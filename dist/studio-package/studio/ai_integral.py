"""How BYOAI plugs into every Studio workspace.

AI is optional and evidence-bound: it may only rephrase sentences that already
cite confirmed profile facts or sourced papers. It is not a separate product —
it sits between Prepare and Campaign in the journey, and surfaces wherever
letters, packs, or follow-ups are written.
"""

from __future__ import annotations

from typing import Any


def ai_workspace_status() -> dict[str, Any]:
    """Compact status for templates (never raises)."""
    try:
        from studio.ai.registry import get_active_provider, list_provider_cards

        active = get_active_provider()
        if active is not None:
            st = active.get_status()
            return {
                "connected": True,
                "label": getattr(active, "display_name", None)
                or getattr(active, "id", "AI"),
                "hint": getattr(st, "account_hint", "") or "",
                "detail": getattr(st, "detail", "")
                or "Ready to rewrite evidenced sentences on any draft.",
                "href": "/ai",
                "cta": "Open AI · rewrite from drafts",
                "drafts_href": "/drafts",
            }
        for card in list_provider_cards():
            st = card.get("status")
            if st is not None and getattr(st, "connected", False):
                return {
                    "connected": True,
                    "label": card.get("title") or card.get("id") or "AI",
                    "hint": getattr(st, "account_hint", "") or "",
                    "detail": "Connected — activate it on Connect AI to use for rewrite.",
                    "href": "/ai",
                    "cta": "Activate for rewrite",
                    "drafts_href": "/drafts",
                }
    except Exception:  # noqa: BLE001
        pass
    return {
        "connected": False,
        "label": "Your AI",
        "hint": "",
        "detail": (
            "Optional — built-in drafts work offline. Connect Groq, OpenRouter, "
            "or local Ollama to polish evidenced lines only."
        ),
        "href": "/ai",
        "cta": "Connect AI",
        "drafts_href": "/drafts",
    }


# Where the AI strip appears — keep it off Discover/Directory/Dashboard chrome.
AI_STRIP_STEPS = frozenset(
    {
        "prepare",
        "campaign",
        "mail",
    }
)


def ai_context(nav: str = "", journey_current: str | None = None) -> dict[str, Any]:
    step = journey_current
    # Full /ai page is the home — skip the strip there to avoid double chrome
    if nav == "ai" or step == "ai":
        show = False
    else:
        show = step in AI_STRIP_STEPS or nav in {
            "drafts",
            "prepare",
            "planner",
            "mail",
        }
    status = ai_workspace_status()
    return {
        "ai_integral": status,
        "show_ai_strip": bool(show),
    }
