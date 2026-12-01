"""Grok / xAI — student-owned API key or external handoff (no SuperGrok OAuth)."""

from __future__ import annotations

from typing import Any

import requests

from studio.ai.types import (
    ConnectionResult,
    EvidenceBoundRequest,
    ModelInfo,
    ProviderStatus,
    RewriteResult,
)
from studio.secrets_store import delete_secret, get_secret, set_secret

PROVIDER_ID = "grok"
KEY_SECRET = "ai_grok_key"
CHAT_URL = "https://api.x.ai/v1/chat/completions"


class GrokProvider:
    id = PROVIDER_ID
    display_name = "Grok"
    blurb = "Paste an xAI API key if you have one — or use Improve with your AI handoff."
    auth_kind = "guided_key"
    priority = 60
    recommended = False
    card_title = "Grok (xAI)"
    card_subtitle = "API key connect"
    advanced = True

    def get_status(self) -> ProviderStatus:
        key = get_secret(KEY_SECRET)
        return ProviderStatus(
            id=self.id,
            connected=bool(key),
            label=self.display_name,
            detail=(
                "xAI API key saved."
                if key
                else (
                    "Paste an xAI API key to rewrite with Grok, or use OpenRouter / "
                    "Improve with your AI. Consumer SuperGrok OAuth is not offered."
                )
            ),
            auth_kind="guided_key",
            account_hint=(f"…{key[-4:]}" if key and len(key) >= 4 else ""),
            models=[ModelInfo(id="grok-3-mini", label="Grok 3 mini")] if key else [],
            can_rewrite=bool(key),
            commercial_note="API key spend is on your xAI account.",
        )

    def connect_start(self, callback_base: str) -> ConnectionResult:
        return ConnectionResult(
            ok=False,
            provider_id=self.id,
            message="Paste an xAI API key to connect Grok.",
            redirect_url="https://console.x.ai/",
            needs_paste_code=True,
            extra={"paste_kind": "api_key"},
        )

    def connect_finish(self, **kwargs) -> ConnectionResult:
        key = (kwargs.get("api_key") or kwargs.get("code") or "").strip()
        if not key:
            return ConnectionResult(ok=False, provider_id=self.id, message="Paste an xAI API key.")
        set_secret(KEY_SECRET, key)
        return ConnectionResult(ok=True, provider_id=self.id, message="Grok API key saved.")

    def disconnect(self) -> None:
        delete_secret(KEY_SECRET)

    def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(id="grok-3-mini", label="Grok 3 mini")]

    def rewrite(self, request: EvidenceBoundRequest) -> RewriteResult:
        key = get_secret(KEY_SECRET)
        if not key:
            return RewriteResult(ok=False, error="Grok not connected", provider_id=self.id)
        model = "grok-3-mini"
        prompt = (
            "Rephrase this research outreach letter without adding claims, names, "
            "papers, numbers, or URLs.\n\n"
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
                    "model": model,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You rewrite academic letters. Use only facts in the user "
                                "message. Do not invent publications, funding, or skills."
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
                ok=False, error=f"Grok unreachable ({exc})", provider_id=self.id
            )
        if resp.status_code >= 400:
            return RewriteResult(
                ok=False,
                error=f"Grok HTTP {resp.status_code}: {resp.text[:200]}",
                provider_id=self.id,
            )
        data: dict[str, Any] = {}
        try:
            data = resp.json()
            body = data["choices"][0]["message"]["content"].strip()
        except Exception:  # noqa: BLE001
            return RewriteResult(
                ok=False, error="Unexpected Grok response", provider_id=self.id
            )
        return RewriteResult(
            ok=True, subject=request.subject, body=body, provider_id=self.id, model=model
        )
