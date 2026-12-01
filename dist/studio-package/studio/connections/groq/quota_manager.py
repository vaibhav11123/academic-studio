"""Interpret Groq rate-limit / quota responses for the Connect Assistant and rewrite path."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Mapping

from studio.secrets_store import get_secret, set_secret

# Persisted hints from the last successful 200 response (org-wide bucket).
REMAINING_TOKENS_SECRET = "groq_ratelimit_remaining_tokens"
RESET_TOKENS_SECRET = "groq_ratelimit_reset_tokens"
REMAINING_REQUESTS_SECRET = "groq_ratelimit_remaining_requests"
RESET_REQUESTS_SECRET = "groq_ratelimit_reset_requests"
RECORDED_AT_SECRET = "groq_ratelimit_recorded_at"

# Preemptively pause when remaining tokens drop below this floor
PREEMPTIVE_TOKEN_FLOOR = 500


@dataclass
class QuotaSignal:
    kind: str  # ok | rate_limited | quota_exhausted | revoked | unavailable | preempt
    message: str
    retry_after: float | None = None
    remaining_tokens: int | None = None
    remaining_requests: int | None = None


def _header(headers: Mapping[str, str] | None, *names: str) -> str | None:
    if not headers:
        return None
    lower = {str(k).lower(): v for k, v in headers.items()}
    for name in names:
        val = lower.get(name.lower())
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    return None


def _as_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def _as_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def parse_rate_limit_headers(headers: Mapping[str, str] | None) -> dict[str, Any]:
    """Read Groq x-ratelimit-* headers from any response (especially 200)."""
    remaining_tokens = _as_int(
        _header(
            headers,
            "x-ratelimit-remaining-tokens",
            "x-ratelimit-remaining-tokens-minute",
        )
    )
    reset_tokens = _as_float(
        _header(
            headers,
            "x-ratelimit-reset-tokens",
            "x-ratelimit-reset-tokens-minute",
        )
    )
    remaining_requests = _as_int(
        _header(
            headers,
            "x-ratelimit-remaining-requests",
            "x-ratelimit-remaining-requests-minute",
        )
    )
    reset_requests = _as_float(
        _header(
            headers,
            "x-ratelimit-reset-requests",
            "x-ratelimit-reset-requests-minute",
        )
    )
    retry_after = _as_float(_header(headers, "retry-after"))
    return {
        "remaining_tokens": remaining_tokens,
        "reset_tokens": reset_tokens,
        "remaining_requests": remaining_requests,
        "reset_requests": reset_requests,
        "retry_after": retry_after,
    }


def record_rate_limit_headers(headers: Mapping[str, str] | None) -> dict[str, Any]:
    """Persist last-seen Groq rate-limit snapshot for preemptive UI throttle."""
    parsed = parse_rate_limit_headers(headers)
    if parsed.get("remaining_tokens") is not None:
        set_secret(REMAINING_TOKENS_SECRET, str(parsed["remaining_tokens"]))
    if parsed.get("reset_tokens") is not None:
        set_secret(RESET_TOKENS_SECRET, str(parsed["reset_tokens"]))
    if parsed.get("remaining_requests") is not None:
        set_secret(REMAINING_REQUESTS_SECRET, str(parsed["remaining_requests"]))
    if parsed.get("reset_requests") is not None:
        set_secret(RESET_REQUESTS_SECRET, str(parsed["reset_requests"]))
    set_secret(RECORDED_AT_SECRET, str(int(time.time())))
    return parsed


def current_quota_snapshot() -> dict[str, Any]:
    def _i(name: str) -> int | None:
        raw = get_secret(name)
        return _as_int(raw)

    def _f(name: str) -> float | None:
        raw = get_secret(name)
        return _as_float(raw)

    return {
        "remaining_tokens": _i(REMAINING_TOKENS_SECRET),
        "reset_tokens": _f(RESET_TOKENS_SECRET),
        "remaining_requests": _i(REMAINING_REQUESTS_SECRET),
        "reset_requests": _f(RESET_REQUESTS_SECRET),
        "recorded_at": _i(RECORDED_AT_SECRET),
    }


def should_preempt() -> QuotaSignal | None:
    """If the last 200 showed near-empty token budget, pause before the next call."""
    snap = current_quota_snapshot()
    rem = snap.get("remaining_tokens")
    if rem is None:
        return None
    if rem > PREEMPTIVE_TOKEN_FLOOR:
        return None
    wait = snap.get("reset_tokens") or 5.0
    return QuotaSignal(
        kind="preempt",
        message=(
            f"Groq org token budget is low ({rem} remaining). "
            f"Waiting ~{int(wait)}s before the next polish to avoid a hard 429."
        ),
        retry_after=float(wait),
        remaining_tokens=int(rem),
        remaining_requests=snap.get("remaining_requests"),
    )


def interpret_http_status(
    status_code: int, headers: Mapping[str, str] | None = None
) -> QuotaSignal:
    parsed = parse_rate_limit_headers(headers)
    if status_code == 429:
        wait = parsed.get("retry_after") or parsed.get("reset_tokens") or 5.0
        return QuotaSignal(
            kind="rate_limited",
            message=(
                "Groq rate limit reached on your organization (shared across keys). "
                f"Wait ~{int(wait)}s and retry, or use Connect instant AI / built-in draft."
            ),
            retry_after=float(wait),
            remaining_tokens=parsed.get("remaining_tokens"),
            remaining_requests=parsed.get("remaining_requests"),
        )
    if status_code in (401, 403):
        return QuotaSignal(
            kind="revoked",
            message="GroqCloud rejected your key. It may have been revoked — reconnect.",
        )
    if status_code == 413:
        return QuotaSignal(
            kind="quota_exhausted",
            message="Request too large for the current Groq allowance. Shorten the draft and retry.",
        )
    if status_code >= 500:
        return QuotaSignal(
            kind="unavailable",
            message="GroqCloud is temporarily unavailable. Try again or use the built-in draft.",
        )
    if status_code >= 400:
        return QuotaSignal(
            kind="unavailable",
            message=f"Groq HTTP {status_code}",
        )
    return QuotaSignal(
        kind="ok",
        message="",
        remaining_tokens=parsed.get("remaining_tokens"),
        remaining_requests=parsed.get("remaining_requests"),
    )


def record_rate_limit_hint() -> str:
    snap = current_quota_snapshot()
    rem = snap.get("remaining_tokens")
    base = (
        "Groq free-tier limits are org-wide (not per API key). "
        "We read remaining-token headers after each success so we can pause before a 429."
    )
    if rem is not None:
        return f"{base} Last seen remaining tokens: {rem}."
    return base
