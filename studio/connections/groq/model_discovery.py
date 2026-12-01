"""Discover and select Groq models for evidence-bound letter polish."""

from __future__ import annotations

from typing import Any

import requests

API_BASE = "https://api.groq.com/openai/v1"
MODELS_URL = f"{API_BASE}/models"
CHAT_URL = f"{API_BASE}/chat/completions"

# Free-tier-friendly chat models (late-2026). Prefer dynamically discovered ids;
# these are preference order only — never hard-fail if a string disappears.
PREFERRED_MODELS = (
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
)
DEFAULT_MODEL = PREFERRED_MODELS[0]


def pick_model(available: list[str]) -> str:
    avail = set(available)
    for mid in PREFERRED_MODELS:
        if mid in avail:
            return mid
    return available[0] if available else DEFAULT_MODEL


def describe_models(available: list[str], selected: str) -> list[dict]:
    out = [{"id": selected, "label": f"{selected} (selected)", "selected": True}]
    for mid in available:
        if mid == selected:
            continue
        if mid in PREFERRED_MODELS or len(out) < 6:
            out.append({"id": mid, "label": mid, "selected": False})
        if len(out) >= 6:
            break
    return out


def fetch_available_models(api_key: str, *, timeout: float = 20.0) -> dict[str, Any]:
    """GET /openai/v1/models — live discovery; never rely on hardcoded ids alone."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "missing_key", "models": []}
    try:
        resp = requests.get(
            MODELS_URL,
            headers={"Authorization": f"Bearer {key}"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        return {"ok": False, "error": "unreachable", "message": str(exc), "models": []}
    if resp.status_code >= 400:
        return {
            "ok": False,
            "error": f"http_{resp.status_code}",
            "message": f"Groq models HTTP {resp.status_code}",
            "models": [],
            "headers": dict(resp.headers),
        }
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "invalid_json", "message": str(exc), "models": []}
    models: list[str] = []
    for row in data.get("data") or []:
        mid = (row.get("id") or "").strip()
        if mid:
            models.append(mid)
    return {
        "ok": True,
        "models": models,
        "selected": pick_model(models),
        "headers": dict(resp.headers),
    }
