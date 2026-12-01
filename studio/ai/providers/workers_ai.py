"""Cloudflare Workers AI — secondary free LLM (Neurons/day) for CI + overflow polish."""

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

PROVIDER_ID = "workers_ai"
TOKEN_SECRET = "ai_workers_ai_token"
ACCOUNT_SECRET = "ai_workers_ai_account"
DEFAULT_MODEL = "@cf/meta/llama-3.1-8b-instruct"


class WorkersAIProvider:
    id = PROVIDER_ID
    display_name = "Cloudflare Workers AI"
    blurb = (
        "Optional free-tier overflow (Neurons/day). Paste account id + API token — "
        "secondary to Groq / OpenRouter."
    )
    auth_kind = "guided_key"
    priority = 70
    recommended = False
    advanced = True
    card_title = "Workers AI (overflow)"
    card_subtitle = "Cloudflare free Neurons"

    def get_status(self) -> ProviderStatus:
        token = get_secret(TOKEN_SECRET)
        account = get_secret(ACCOUNT_SECRET) or ""
        connected = bool(token and account)
        return ProviderStatus(
            id=self.id,
            connected=connected,
            label=self.display_name,
            detail=(
                "Workers AI ready for overflow polish."
                if connected
                else "Optional: paste Cloudflare account id + API token for free Neurons."
            ),
            auth_kind="guided_key",
            account_hint=(f"acct …{account[-4:]}" if account and len(account) >= 4 else ""),
            models=self.list_models() if connected else [],
            can_rewrite=connected,
            commercial_note="Uses your Cloudflare Workers AI Neurons (free tier ~10k/day).",
        )

    def connect_start(self, callback_base: str) -> ConnectionResult:
        return ConnectionResult(
            ok=False,
            provider_id=self.id,
            message="Paste Cloudflare account id and API token.",
            redirect_url="https://developers.cloudflare.com/workers-ai/",
            needs_paste_code=True,
            extra={"paste_kind": "api_key", "needs_account_id": True},
        )

    def connect_finish(self, **kwargs) -> ConnectionResult:
        token = (kwargs.get("api_key") or kwargs.get("code") or "").strip()
        account = (kwargs.get("account_id") or kwargs.get("account") or "").strip()
        if not token or not account:
            return ConnectionResult(
                ok=False,
                provider_id=self.id,
                message="Need both Cloudflare account id and API token.",
            )
        set_secret(TOKEN_SECRET, token)
        set_secret(ACCOUNT_SECRET, account)
        return ConnectionResult(
            ok=True, provider_id=self.id, message="Workers AI credentials saved."
        )

    def disconnect(self) -> None:
        delete_secret(TOKEN_SECRET)
        delete_secret(ACCOUNT_SECRET)

    def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(id=DEFAULT_MODEL, label="Llama 3.1 8B (Workers AI)", free=True)]

    def rewrite(self, request: EvidenceBoundRequest) -> RewriteResult:
        token = get_secret(TOKEN_SECRET)
        account = get_secret(ACCOUNT_SECRET)
        if not token or not account:
            return RewriteResult(
                ok=False, error="Workers AI not connected", provider_id=self.id
            )
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{DEFAULT_MODEL}"
        )
        prompt = (
            "Rephrase this research outreach letter without inventing claims.\n\n"
            f"{request.body}"
        )
        try:
            resp = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json={"messages": [{"role": "user", "content": prompt}]},
                timeout=60,
            )
        except requests.RequestException as exc:
            return RewriteResult(
                ok=False, error=f"Workers AI unreachable ({exc})", provider_id=self.id
            )
        if resp.status_code >= 400:
            return RewriteResult(
                ok=False,
                error=f"Workers AI HTTP {resp.status_code}",
                provider_id=self.id,
            )
        try:
            data = resp.json()
            result = data.get("result") or data
            body = (
                (result.get("response") if isinstance(result, dict) else None)
                or (result.get("result") if isinstance(result, dict) else None)
                or ""
            )
            if isinstance(body, dict):
                body = body.get("response") or ""
            body = str(body).strip()
        except (ValueError, TypeError, AttributeError):
            return RewriteResult(
                ok=False, error="Unexpected Workers AI response", provider_id=self.id
            )
        if not body:
            return RewriteResult(
                ok=False, error="Empty Workers AI response", provider_id=self.id
            )
        return RewriteResult(
            ok=True,
            subject=request.subject,
            body=body,
            provider_id=self.id,
            model=DEFAULT_MODEL,
        )
