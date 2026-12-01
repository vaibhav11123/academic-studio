"""In-process free-tier LLM failover router (BYOK-safe).

Inspired by kaiser-data/free-llm-proxy-router and tokkkie/free-model-router:
pool *connected* free providers, honour rate-limit cooldowns, and fail over on
429/404 without the caller caring which upstream answered.

Hard rules for Academic Studio:
- One student-owned key per provider (no multi-account key rotation / rotato).
- Never invent a completion when every free tier is exhausted (503-style error).
- 402/403 cool that provider down — never blind-retry (OpenRouter failed-call burn).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from studio.ai.free_overflow import OVERFLOW_FREE_IDS, PRIMARY_FREE_IDS
from studio.ai.types import EvidenceBoundRequest, RewriteResult

# Failover order: primary free → overflow → local offline
FAILOVER_ORDER: tuple[str, ...] = PRIMARY_FREE_IDS + OVERFLOW_FREE_IDS + ("ollama",)

# Cooldown seconds by failure class
COOLDOWN_RATE_LIMIT_S = 30.0
COOLDOWN_NOT_FOUND_S = 600.0
COOLDOWN_AUTH_OR_PAYMENT_S = 600.0
COOLDOWN_UNAVAILABLE_S = 30.0


@dataclass
class ProviderCooldown:
    until: float
    reason: str
    status_hint: int | None = None


@dataclass
class RouterAttempt:
    provider_id: str
    ok: bool
    error: str = ""
    status_hint: int | None = None
    cooled_until: float | None = None


@dataclass
class FreeRouterState:
    """Process-local cooldown map — survives across rewrite calls in one Studio run."""

    cooldowns: dict[str, ProviderCooldown] = field(default_factory=dict)
    attempts: list[RouterAttempt] = field(default_factory=list)

    def clear_attempts(self) -> None:
        self.attempts.clear()


_STATE = FreeRouterState()


def router_state() -> FreeRouterState:
    return _STATE


def reset_cooldowns() -> None:
    _STATE.cooldowns.clear()
    _STATE.attempts.clear()


def _now() -> float:
    return time.monotonic()


def is_cooling(provider_id: str, *, now: float | None = None) -> bool:
    cd = _STATE.cooldowns.get(provider_id)
    if not cd:
        return False
    return (now if now is not None else _now()) < cd.until


def cool_down(
    provider_id: str,
    seconds: float,
    *,
    reason: str,
    status_hint: int | None = None,
) -> float:
    until = _now() + max(0.0, seconds)
    prev = _STATE.cooldowns.get(provider_id)
    if prev and prev.until > until:
        return prev.until
    _STATE.cooldowns[provider_id] = ProviderCooldown(
        until=until, reason=reason, status_hint=status_hint
    )
    return until


def classify_failure(error: str | None, *, http_hint: int | None = None) -> str:
    """Map provider errors to cooldown class: rate_limit | not_found | auth | unavailable | other."""
    text = (error or "").lower()
    if http_hint == 429 or "rate limit" in text or "429" in text or "quota" in text:
        return "rate_limit"
    if http_hint == 404 or "not found" in text or "decommission" in text:
        return "not_found"
    if http_hint in (401, 402, 403) or "payment" in text or "402" in text or "403" in text:
        return "auth"
    if http_hint is not None and http_hint >= 500:
        return "unavailable"
    if "unreachable" in text or "timeout" in text or "unavailable" in text:
        return "unavailable"
    return "other"


def _apply_cooldown(provider_id: str, kind: str, error: str) -> float | None:
    if kind == "rate_limit":
        return cool_down(
            provider_id, COOLDOWN_RATE_LIMIT_S, reason=error or "rate_limited", status_hint=429
        )
    if kind == "not_found":
        return cool_down(
            provider_id, COOLDOWN_NOT_FOUND_S, reason=error or "not_found", status_hint=404
        )
    if kind == "auth":
        return cool_down(
            provider_id,
            COOLDOWN_AUTH_OR_PAYMENT_S,
            reason=error or "auth_or_payment",
            status_hint=402,
        )
    if kind == "unavailable":
        return cool_down(
            provider_id, COOLDOWN_UNAVAILABLE_S, reason=error or "unavailable", status_hint=503
        )
    return None


def connected_free_chain() -> list[Any]:
    """Providers the student has connected, in failover order (skips cooling ones)."""
    from studio.ai.registry import get_provider

    out: list[Any] = []
    now = _now()
    for pid in FAILOVER_ORDER:
        if is_cooling(pid, now=now):
            continue
        p = get_provider(pid)
        if not p:
            continue
        try:
            st = p.get_status()
        except Exception:  # noqa: BLE001
            continue
        if st.connected and st.can_rewrite:
            out.append(p)
    return out


def rewrite_with_failover(request: EvidenceBoundRequest) -> RewriteResult:
    """Try each connected free provider until one succeeds; cool failures down."""
    _STATE.clear_attempts()
    chain = connected_free_chain()
    if not chain:
        return RewriteResult(
            ok=False,
            error=(
                "No free AI providers are connected (or all are cooling down). "
                "Connect Groq or OpenRouter, or use the built-in draft."
            ),
            provider_id="free_router",
        )

    last_error = "All free providers failed"
    for provider in chain:
        pid = getattr(provider, "id", "unknown")
        try:
            raw = provider.rewrite(request)
        except Exception as exc:  # noqa: BLE001
            kind = classify_failure(str(exc))
            until = _apply_cooldown(pid, kind, str(exc))
            _STATE.attempts.append(
                RouterAttempt(
                    provider_id=pid,
                    ok=False,
                    error=str(exc)[:200],
                    cooled_until=until,
                )
            )
            last_error = str(exc)
            continue

        if raw.ok:
            _STATE.attempts.append(RouterAttempt(provider_id=pid, ok=True))
            # Tag so UI can show which free tier answered
            if not raw.provider_id:
                raw.provider_id = pid
            return raw

        err = raw.error or "rewrite failed"
        kind = classify_failure(err)
        until = _apply_cooldown(pid, kind, err)
        _STATE.attempts.append(
            RouterAttempt(
                provider_id=pid,
                ok=False,
                error=err[:200],
                cooled_until=until,
            )
        )
        last_error = err
        # Always move on — never hammer the same free tier

    return RewriteResult(
        ok=False,
        error=f"{last_error} (free-tier failover exhausted)",
        provider_id="free_router",
    )


def openai_compatible_chat(
    messages: list[dict[str, str]],
    *,
    model: str = "auto",
) -> dict[str, Any]:
    """Minimal OpenAI-compatible response shape for local tooling (localhost proxy pattern)."""
    # Flatten last user + system into an evidence-bound request shell
    body_parts = []
    for m in messages:
        role = m.get("role") or "user"
        content = m.get("content") or ""
        body_parts.append(f"{role}: {content}")
    joined = "\n\n".join(body_parts)
    req = EvidenceBoundRequest(
        recipient="",
        subject="",
        body=joined,
        evidence_snippets=[joined[:500]],
    )
    result = rewrite_with_failover(req)
    if not result.ok:
        return {
            "error": {
                "message": result.error or "free router exhausted",
                "type": "free_router_exhausted",
                "code": 503,
            }
        }
    return {
        "id": f"free-router-{int(time.time())}",
        "object": "chat.completion",
        "model": result.model or model or result.provider_id,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": result.body},
                "finish_reason": "stop",
            }
        ],
        "provider_id": result.provider_id,
    }


def status_snapshot() -> dict[str, Any]:
    now = _now()
    cooling = {
        pid: {
            "seconds_left": max(0.0, round(cd.until - now, 1)),
            "reason": cd.reason,
            "status_hint": cd.status_hint,
        }
        for pid, cd in _STATE.cooldowns.items()
        if cd.until > now
    }
    return {
        "failover_order": list(FAILOVER_ORDER),
        "connected": [getattr(p, "id", "") for p in connected_free_chain()],
        "cooling": cooling,
        "last_attempts": [
            {
                "provider_id": a.provider_id,
                "ok": a.ok,
                "error": a.error,
            }
            for a in _STATE.attempts[-12:]
        ],
        "policy": (
            "BYOK only — one student key per provider. "
            "No multi-account key rotation."
        ),
    }
