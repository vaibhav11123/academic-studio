"""OpenRouter OAuth PKCE + optional pasted API key (same device-local storage)."""

from __future__ import annotations

from urllib.parse import quote

import requests

from studio.ai.oauth_pkce import (
    code_challenge_s256,
    new_code_verifier,
    new_state,
    openrouter_auth_url,
    openrouter_headless_auth_url,
)
from studio.ai.types import (
    ConnectionResult,
    EvidenceBoundRequest,
    ModelInfo,
    ProviderStatus,
    RewriteResult,
)
from studio.secrets_store import delete_secret, get_secret, set_secret

PROVIDER_ID = "openrouter"
KEY_SECRET = "ai_openrouter_key"
USER_SECRET = "ai_openrouter_user"
VERIFIER_SECRET = "ai_openrouter_pkce_verifier"
STATE_SECRET = "ai_openrouter_pkce_state"

# Prefer free auto-router; explicit :free ids fail closed if a model leaves free tier
DEFAULT_MODEL = "openrouter/free"
KEY_INFO_URL = "https://openrouter.ai/api/v1/key"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


def looks_like_openrouter_api_key(value: str) -> bool:
    """OpenRouter user keys are typically sk-or-… (also accept generic sk-…)."""
    raw = (value or "").strip()
    if len(raw) < 20:
        return False
    low = raw.lower()
    return low.startswith("sk-or-") or low.startswith("sk-")


def resolve_free_safe_model(model: str | None) -> str:
    """Keep unpaid rewrites on free routing unless the user opts into paid models.

    Retiring free models should fail (or fall through the free router) rather than
    silently billing — prefer `openrouter/free` or ids that end with `:free`.
    Set secret `ai_openrouter_allow_paid=1` to use a non-free model id as-is.
    """
    chosen = (model or "").strip() or DEFAULT_MODEL
    if chosen == DEFAULT_MODEL or chosen.endswith(":free"):
        return chosen
    if get_secret("ai_openrouter_allow_paid") == "1":
        return chosen
    return DEFAULT_MODEL


class OpenRouterProvider:
    id = PROVIDER_ID
    display_name = "Instant AI (OpenRouter)"
    blurb = "OpenRouter OAuth (PKCE) or paste an API key — credentials stay on this device."
    auth_kind = "oauth"
    priority = 2
    recommended = True
    card_title = "Connect instant AI"
    card_subtitle = "OpenRouter OAuth or paste a key"

    def get_status(self) -> ProviderStatus:
        key = get_secret(KEY_SECRET)
        user = get_secret(USER_SECRET) or ""
        hint = ""
        if key:
            hint = f"…{key[-4:]}" if len(key) >= 4 else "connected"
            if user:
                hint = f"{user} · key {hint}"
        return ProviderStatus(
            id=self.id,
            connected=bool(key),
            label=self.display_name,
            detail="Ready to rewrite with your OpenRouter allowance."
            if key
            else "Connect to use free models (limits apply) or your OpenRouter credits.",
            auth_kind="oauth",
            account_hint=hint,
            models=self.list_models() if key else [],
            can_rewrite=bool(key),
            commercial_note=(
                "Inference uses your OpenRouter account. Default route is openrouter/free "
                "(daily RPM/TPM caps). Free upstreams may log prompts — do not send secrets."
            ),
        )

    def connect_start(self, callback_base: str) -> ConnectionResult:
        verifier = new_code_verifier()
        challenge = code_challenge_s256(verifier)
        state = new_state()
        set_secret(VERIFIER_SECRET, verifier)
        set_secret(STATE_SECRET, state)
        callback = f"{callback_base.rstrip('/')}/ai/callback/openrouter"
        url = openrouter_auth_url(callback, challenge, state)
        return ConnectionResult(
            ok=True,
            provider_id=self.id,
            message="Open OpenRouter in your browser to authorize.",
            redirect_url=url,
        )

    def connect_headless_start(self) -> ConnectionResult:
        verifier = new_code_verifier()
        challenge = code_challenge_s256(verifier)
        set_secret(VERIFIER_SECRET, verifier)
        url = openrouter_headless_auth_url(challenge)
        return ConnectionResult(
            ok=True,
            provider_id=self.id,
            message="Authorize in the browser, then paste the code here.",
            redirect_url=url,
            needs_paste_code=True,
        )

    def _finish_with_pasted_key(self, key: str) -> ConnectionResult:
        key = (key or "").strip()
        if not key:
            return ConnectionResult(
                ok=False, provider_id=self.id, message="Paste an OpenRouter API key."
            )
        limits = fetch_key_limits(key)
        if not limits.get("ok"):
            err = limits.get("error") or "rejected"
            if str(err).startswith("http_"):
                return ConnectionResult(
                    ok=False,
                    provider_id=self.id,
                    message="OpenRouter rejected that API key. Check the key and try again.",
                )
            if err == "unreachable":
                return ConnectionResult(
                    ok=False,
                    provider_id=self.id,
                    message=f"Could not reach OpenRouter: {limits.get('message') or 'network error'}",
                )
            return ConnectionResult(
                ok=False,
                provider_id=self.id,
                message="OpenRouter did not accept that API key.",
            )
        set_secret(KEY_SECRET, key)
        delete_secret(VERIFIER_SECRET)
        delete_secret(STATE_SECRET)
        return ConnectionResult(
            ok=True,
            provider_id=self.id,
            message="OpenRouter connected with your API key. Credentials stay on this device.",
        )

    def connect_finish(self, **kwargs) -> ConnectionResult:
        api_key = (kwargs.get("api_key") or "").strip()
        code = (kwargs.get("code") or "").strip()
        state = (kwargs.get("state") or "").strip()

        # UI may put a pasted key in api_key (setup form) or mistakenly in code.
        if api_key:
            return self._finish_with_pasted_key(api_key)
        if looks_like_openrouter_api_key(code):
            return self._finish_with_pasted_key(code)

        if not code:
            return ConnectionResult(
                ok=False,
                provider_id=self.id,
                message="Paste an OpenRouter API key, or an OAuth authorization code.",
            )
        expected_state = get_secret(STATE_SECRET)
        if expected_state and state and state != expected_state:
            return ConnectionResult(ok=False, provider_id=self.id, message="OAuth state mismatch. Try again.")
        verifier = get_secret(VERIFIER_SECRET)
        if not verifier:
            return ConnectionResult(
                ok=False,
                provider_id=self.id,
                message=(
                    "No OAuth session in progress. Paste an OpenRouter API key instead, "
                    "or start Connect instant AI again for browser sign-in."
                ),
            )
        try:
            resp = requests.post(
                "https://openrouter.ai/api/v1/auth/keys",
                json={
                    "code": code,
                    "code_verifier": verifier,
                    "code_challenge_method": "S256",
                },
                timeout=30,
            )
        except requests.RequestException as exc:
            return ConnectionResult(ok=False, provider_id=self.id, message=f"Network error: {exc}")
        if resp.status_code >= 400:
            return ConnectionResult(
                ok=False,
                provider_id=self.id,
                message=f"OpenRouter refused the code ({resp.status_code}). Try again, or paste an API key.",
            )
        data = resp.json() if resp.content else {}
        key = data.get("key") or data.get("api_key")
        if not key:
            return ConnectionResult(ok=False, provider_id=self.id, message="No key returned by OpenRouter.")
        set_secret(KEY_SECRET, key)
        if data.get("user_id"):
            set_secret(USER_SECRET, str(data["user_id"]))
        delete_secret(VERIFIER_SECRET)
        delete_secret(STATE_SECRET)
        return ConnectionResult(
            ok=True,
            provider_id=self.id,
            message="Free AI connected. Credentials stay on this device.",
        )

    def disconnect(self) -> None:
        for name in (KEY_SECRET, USER_SECRET, VERIFIER_SECRET, STATE_SECRET):
            delete_secret(name)

    def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(id="openrouter/free", label="Free models (rotating)", free=True),
            ModelInfo(id="meta-llama/llama-3.2-3b-instruct:free", label="Llama 3.2 3B free", free=True),
            ModelInfo(id="google/gemma-2-9b-it:free", label="Gemma 2 9B free", free=True),
        ]

    def key_limits(self) -> dict:
        """GET /api/v1/key — exact remaining daily allowance before a batch."""
        return fetch_key_limits(get_secret(KEY_SECRET) or "")

    def rewrite(self, request: EvidenceBoundRequest) -> RewriteResult:
        import time

        key = get_secret(KEY_SECRET)
        if not key:
            return RewriteResult(ok=False, error="OpenRouter not connected", provider_id=self.id)

        # Preflight: failed upstream calls still burn :free daily quota — skip if empty
        limits = fetch_key_limits(key)
        if limits.get("ok") and limits.get("limit_remaining") is not None:
            remaining = limits["limit_remaining"]
            if remaining is not None and float(remaining) <= 0:
                return RewriteResult(
                    ok=False,
                    error=(
                        "OpenRouter free daily allowance is spent. "
                        "Try Groq or the built-in draft — do not retry (failed calls still count)."
                    ),
                    provider_id=self.id,
                )

        model = resolve_free_safe_model(get_secret("ai_openrouter_model"))
        evidence = "\n".join(f"- {s}" for s in request.evidence_snippets if s)
        prompt = (
            "Rephrase this research outreach letter. "
            "Only rephrase; do not add claims, names, papers, numbers, or URLs.\n\n"
            f"Evidence you may reference:\n{evidence}\n\n"
            f"Subject: {request.subject}\n\nBody:\n{request.body}"
        )
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You rephrase research emails. Never invent papers, names, "
                        "numbers, or URLs. Keep every existing URL verbatim."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://academic-outreach.studio",
            "X-Title": "Academic Outreach Studio",
        }

        def _once() -> RewriteResult | tuple[int, object]:
            try:
                resp = requests.post(CHAT_URL, headers=headers, json=payload, timeout=60)
            except requests.RequestException as exc:
                return RewriteResult(ok=False, error=str(exc), provider_id=self.id)
            return resp.status_code, resp

        # Attempt 1
        first = _once()
        if isinstance(first, RewriteResult):
            return first
        status, resp = first

        # Never retry 402 (negative balance) or 403 — each failure burns :free quota
        if status in (402, 403):
            msg = (
                "OpenRouter Payment Required — free models blocked until balance is topped up."
                if status == 402
                else "OpenRouter refused this request (403). Check your key or free-model access."
            )
            return RewriteResult(ok=False, error=msg, provider_id=self.id)

        if status == 429:
            # Cap retries to ONE attempt, then fall through for provider fallback
            retry_after = resp.headers.get("Retry-After")
            try:
                wait_s = min(float(retry_after), 8.0) if retry_after else 1.5
            except ValueError:
                wait_s = 1.5
            time.sleep(wait_s)
            second = _once()
            if isinstance(second, RewriteResult):
                return second
            status, resp = second
            if status == 429:
                return RewriteResult(
                    ok=False,
                    error=(
                        "OpenRouter rate limit. Falling back — do not hammer :free models "
                        "(failed retries still count toward the daily 50)."
                    ),
                    provider_id=self.id,
                )
            if status in (402, 403):
                return RewriteResult(
                    ok=False,
                    error=f"OpenRouter HTTP {status} after retry — not retrying further.",
                    provider_id=self.id,
                )

        if status >= 400:
            # One model fallback to openrouter/free if a named :free id vanished — not a retry loop
            if model != DEFAULT_MODEL and model.endswith(":free"):
                model = DEFAULT_MODEL
                payload["model"] = model
                fb = _once()
                if isinstance(fb, RewriteResult):
                    return fb
                status, resp = fb
                if status in (402, 403, 429) or status >= 400:
                    return RewriteResult(
                        ok=False,
                        error=f"OpenRouter HTTP {status}",
                        provider_id=self.id,
                    )
            else:
                return RewriteResult(
                    ok=False, error=f"OpenRouter HTTP {status}", provider_id=self.id
                )

        data = resp.json()
        try:
            body = data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError, AttributeError):
            return RewriteResult(
                ok=False, error="Unexpected OpenRouter response", provider_id=self.id
            )
        return RewriteResult(
            ok=True,
            subject=request.subject,
            body=body,
            provider_id=self.id,
            model=model,
        )


def fetch_key_limits(api_key: str) -> dict:
    """Read exact limit_remaining from OpenRouter before burning quota on a batch."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "missing_key"}
    try:
        resp = requests.get(
            KEY_INFO_URL,
            headers={"Authorization": f"Bearer {key}"},
            timeout=20,
        )
    except requests.RequestException as exc:
        return {"ok": False, "error": "unreachable", "message": str(exc)}
    if resp.status_code >= 400:
        return {"ok": False, "error": f"http_{resp.status_code}", "status": resp.status_code}
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "invalid_json", "message": str(exc)}
    # Shape: {"data": {"label": ..., "usage": ..., "limit": ..., "limit_remaining": ...}}
    payload = data.get("data") if isinstance(data, dict) else None
    if not isinstance(payload, dict):
        payload = data if isinstance(data, dict) else {}
    return {
        "ok": True,
        "limit": payload.get("limit"),
        "limit_remaining": payload.get("limit_remaining"),
        "usage": payload.get("usage"),
        "is_free_tier": payload.get("is_free_tier"),
        "raw": payload,
    }


def mask_for_logs(text: str) -> str:
    return quote(text[:0])  # never log bodies
