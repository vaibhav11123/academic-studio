"""Discovery helpers for secondary free LLM adapters (CI budget expansion).

Failover across these ids is handled by ``studio.ai.free_router`` (in-process
analogue of free-llm-proxy-router / free-model-router). Policy: BYOK only —
never rotate multiple accounts' keys (rotato-style pooling is rejected).
"""

from __future__ import annotations

from typing import Any

# Primary free path + overflow adapters that expand daily free call budget
PRIMARY_FREE_IDS = ("groq", "openrouter")
OVERFLOW_FREE_IDS = ("workers_ai", "requesty")


def free_llm_provider_ids() -> tuple[str, ...]:
    return PRIMARY_FREE_IDS + OVERFLOW_FREE_IDS


def discover_connected_free_providers() -> list[dict[str, Any]]:
    """Return connected free / overflow providers available for rewrite."""
    from studio.ai.registry import get_provider

    out: list[dict[str, Any]] = []
    for pid in free_llm_provider_ids():
        p = get_provider(pid)
        if not p:
            continue
        st = p.get_status()
        out.append(
            {
                "id": pid,
                "connected": bool(st.connected),
                "can_rewrite": bool(st.can_rewrite),
                "overflow": pid in OVERFLOW_FREE_IDS,
                "detail": st.detail,
            }
        )
    return out
