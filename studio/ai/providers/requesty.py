"""Requesty — secondary free LLM adapter (no card; ~200 req/day) for CI overflow."""

from __future__ import annotations

import requests

from studio.ai.types import (
    ConnectionResult,
    EvidenceBoundRequest,
    ModelInfo,
    ProviderStatus,
    RewriteResult,
)
from studio.secrets_store import delete_secret, get_secret, set_secret

PROVIDER_ID = "requesty"
KEY_SECRET = "ai_requesty_key"
CHAT_URL = "https://router.requesty.ai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-4o-mini"  # Requesty routes; free pool varies


class RequestyProvider:
    id = PROVIDER_ID
    display_name = "Requesty"
    blurb = (
        "Optional free overflow (~200 req/day, no card). Paste a Requesty key — "
        "secondary to Groq / OpenRouter."
    )
    auth_kind = "guided_key"
    priority = 71
    recommended = False
    advanced = True
    card_title = "Requesty (overflow)"
    card_subtitle = "Free daily requests"

    def get_status(self) -> ProviderStatus:
        key = get_secret(KEY_SECRET)
        return ProviderStatus(
            id=self.id,
            connected=bool(key),
            label=self.display_name,
            detail=(
                "Requesty ready for overflow polish."
                if key
                else "Optional: paste a Requesty API key for extra free daily calls."
            ),
            auth_kind="guided_key",
            account_hint=(f"…{key[-4:]}" if key and len(key) >= 4 else ""),
            models=self.list_models() if key else [],
            can_rewrite=bool(key),
            commercial_note="Free tier ~200 requests/day; no card required.",
        )

    def connect_start(self, callback_base: str) -> ConnectionResult:
        return ConnectionResult(
            ok=False,
            provider_id=self.id,
            message="Paste a Requesty API key.",
            redirect_url="https://www.requesty.ai/",
            needs_paste_code=True,
            extra={"paste_kind": "api_key"},
        )

    def connect_finish(self, **kwargs) -> ConnectionResult:
        key = (kwargs.get("api_key") or kwargs.get("code") or "").strip()
        if not key:
            return ConnectionResult(
                ok=False, provider_id=self.id, message="Paste a Requesty API key."
            )
        set_secret(KEY_SECRET, key)
        return ConnectionResult(
            ok=True, provider_id=self.id, message="Requesty API key saved."
        )

    def disconnect(self) -> None:
        delete_secret(KEY_SECRET)

    def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(id=DEFAULT_MODEL, label="Requesty free router", free=True)]

    def rewrite(self, request: EvidenceBoundRequest) -> RewriteResult:
        key = get_secret(KEY_SECRET)
        if not key:
            return RewriteResult(
                ok=False, error="Requesty not connected", provider_id=self.id
            )
        prompt = (
            "Rephrase this research outreach letter without inventing claims.\n\n"
            f"{request.body}"
        )
        try:
            resp = requests.post(
                CHAT_URL,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": DEFAULT_MODEL,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You rewrite academic letters. Do not invent publications, "
                                "funding, or skills."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.3,
                },
                timeout=60,
            )
        except requests.RequestException as exc:
            return RewriteResult(
                ok=False, error=f"Requesty unreachable ({exc})", provider_id=self.id
            )
        if resp.status_code in (402, 403):
            return RewriteResult(
                ok=False,
                error=f"Requesty HTTP {resp.status_code} — not retrying.",
                provider_id=self.id,
            )
        if resp.status_code >= 400:
            return RewriteResult(
                ok=False,
                error=f"Requesty HTTP {resp.status_code}",
                provider_id=self.id,
            )
        try:
            data = resp.json()
            body = data["choices"][0]["message"]["content"].strip()
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return RewriteResult(
                ok=False, error="Unexpected Requesty response", provider_id=self.id
            )
        return RewriteResult(
            ok=True,
            subject=request.subject,
            body=body,
            provider_id=self.id,
            model=DEFAULT_MODEL,
        )
