"""OpenAlex client — student-owned key, no shared secret."""

from __future__ import annotations

import time
from typing import Any

import requests

from studio.secrets_store import get_secret, set_secret

BASE = "https://api.openalex.org"
KEY_NAME = "openalex_api_key"


def request_api_key(email: str) -> dict[str, Any]:
    """POST /api-keys — student clicks activation email."""
    resp = requests.post(
        f"{BASE}/api-keys",
        json={"email": email, "agent": "AcademicOutreachStudio"},
        headers={"Idempotency-Key": f"studio-{email}-{int(time.time() // 3600)}"},
        timeout=30,
    )
    data = {}
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text}
    data["http_status"] = resp.status_code
    if resp.status_code == 201 and data.get("api_key"):
        set_secret(KEY_NAME, data["api_key"])
        set_secret("openalex_email", email)
        set_secret("openalex_status", data.get("status", "pending_activation"))
    return data


def save_pasted_key(key: str) -> None:
    set_secret(KEY_NAME, key.strip())
    set_secret("openalex_status", "active")


def _headers() -> dict[str, str]:
    """OpenAlex headers: free API key (Bearer) when activated; User-Agent for support contact.

    OpenAlex retired the polite mailto pool — a free key after email activation is the
    supported path. Keyless calls still work at a small daily budget.
    """
    email = get_secret("openalex_email") or get_secret("unpaywall_email") or ""
    mailto = email.strip() or "support@academic-outreach.studio"
    headers = {
        "User-Agent": f"AcademicOutreachStudio/1.0 (mailto:{mailto})",
    }
    key = get_secret(KEY_NAME)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def classify_openalex_http(status: int, body_text: str, headers: dict | None = None) -> dict[str, Any]:
    """Separate activation vs new-account drip vs ordinary rate limits."""
    headers = headers or {}
    text = body_text or ""
    lower = text.lower()
    retry = None
    try:
        retry = int(float(headers.get("Retry-After") or headers.get("retry-after") or 0)) or None
    except (TypeError, ValueError):
        retry = None
    reason = ""
    try:
        import json

        payload = json.loads(text) if text.strip().startswith("{") else {}
        reason = str(payload.get("reason") or payload.get("error") or "")
    except Exception:  # noqa: BLE001
        payload = {}
    if status == 403 and (
        "key_not_activated" in lower
        or "not_activated" in lower
        or "key_not_activated" in reason
    ):
        return {
            "error": "key_not_activated",
            "message": "OpenAlex emailed an activation link. Check your inbox, then retry.",
            "retry_after": None,
            "student_hint": "Activate your free OpenAlex key from email before live search works.",
        }
    if status == 429:
        # New-account slow-drip (~$0.10 / 5 min) vs ordinary per-second / daily budget
        drip = (
            "new_account" in lower
            or "first" in lower and "dollar" in lower
            or "0.10" in lower
            or reason in {"daily_budget", "new_account_pace"}
            or (retry is not None and retry >= 30)
        )
        wait = retry or (30 if drip else 5)
        if drip:
            return {
                "error": "account_warming",
                "message": f"Account warming up — retrying in {wait}s.",
                "retry_after": wait,
                "student_hint": (
                    "New OpenAlex keys spend the first dollar slowly. "
                    "Wait a moment; searches continue automatically."
                ),
            }
        return {
            "error": "rate_limited",
            "message": f"OpenAlex rate limited. Wait {wait}s.",
            "retry_after": wait,
            "student_hint": "Too many OpenAlex requests — wait, then try again.",
        }
    if status >= 400:
        return {
            "error": "http_error",
            "message": f"OpenAlex HTTP {status}",
            "retry_after": retry,
            "student_hint": "Live research search hit a temporary error. The local library still works.",
        }
    return {"error": None, "message": "", "retry_after": None, "student_hint": ""}


def get_works_for_author(author_id: str) -> dict[str, Any]:
    """Fetch works. Honors 429 Retry-After. Does not write on failure."""
    from studio.academic.rate_limit import honor_retry_after, wait_host

    url = f"{BASE}/works"
    params = {"filter": f"authorships.author.id:{author_id}", "per-page": 5}
    wait_host(url)
    resp = requests.get(url, params=params, headers=_headers(), timeout=30)
    if resp.status_code >= 400:
        classified = classify_openalex_http(
            resp.status_code, resp.text, dict(resp.headers)
        )
        if classified.get("retry_after"):
            honor_retry_after(url, float(classified["retry_after"]))
        return {
            "ok": False,
            "error": classified["error"],
            "message": classified["message"],
            "retry_after": classified.get("retry_after"),
            "student_hint": classified.get("student_hint") or "",
        }
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": "invalid_json",
            "message": f"OpenAlex returned unreadable JSON ({exc})",
        }
    if not isinstance(data, dict):
        return {"ok": False, "error": "unexpected_schema", "message": "OpenAlex payload was not an object"}
    works = []
    for w in data.get("results", []):
        title = w.get("title") or w.get("display_name") or ""
        year = w.get("publication_year")
        primary = w.get("primary_location") or {}
        url = primary.get("landing_page_url") or w.get("id")
        abstract = ""
        # OpenAlex inverted index abstract optional
        inv = w.get("abstract_inverted_index") or {}
        if inv:
            # reconstruct roughly
            pairs = []
            for word, idxs in inv.items():
                for i in idxs:
                    pairs.append((i, word))
            abstract = " ".join(w for _, w in sorted(pairs))[:400]
        works.append({"title": title, "year": year, "url": url, "abstract": abstract})
    return {"ok": True, "works": works}


class OpenAlexError(RuntimeError):
    """Raised for classified OpenAlex HTTP failures (activation vs warming vs rate)."""

    def __init__(self, classified: dict[str, Any]) -> None:
        self.classified = classified
        self.error = classified.get("error") or "http_error"
        self.retry_after = classified.get("retry_after")
        self.student_hint = classified.get("student_hint") or ""
        super().__init__(classified.get("message") or self.error)


def authors_for_institution(institution_id: str) -> list[dict[str, str]]:
    """List authors for an institution — strictly sequential (token bucket capacity 1)."""
    if not institution_id:
        return []
    from studio.academic.rate_limit import honor_retry_after, wait_host

    url = f"{BASE}/authors"
    params = {
        "filter": f"last_known_institutions.id:{institution_id}",
        "per-page": 25,
    }
    wait_host(url)
    resp = requests.get(url, params=params, headers=_headers(), timeout=30)
    if resp.status_code >= 400:
        classified = classify_openalex_http(
            resp.status_code, resp.text, dict(resp.headers)
        )
        if classified.get("retry_after"):
            honor_retry_after(url, float(classified["retry_after"]))
        raise OpenAlexError(classified)
    people = []
    for a in resp.json().get("results", []):
        people.append(
            {
                "name": a.get("display_name") or "",
                "email": "",
                "openalex_id": a.get("id") or "",
            }
        )
    return people


def get_entity(entity_path: str) -> dict[str, Any]:
    """Single-entity lookup (e.g. works/W…, authors/A…) — free, no search budget.

    Use for live network / concurrency smoke without burning the $1/day search budget.
    """
    from studio.academic.rate_limit import honor_retry_after, wait_host

    path = entity_path.lstrip("/")
    url = f"{BASE}/{path}"
    wait_host(url)
    resp = requests.get(url, headers=_headers(), timeout=30)
    if resp.status_code >= 400:
        classified = classify_openalex_http(
            resp.status_code, resp.text, dict(resp.headers)
        )
        if classified.get("retry_after"):
            honor_retry_after(url, float(classified["retry_after"]))
        return {"ok": False, **classified}
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "invalid_json", "message": str(exc)}
    return {"ok": True, "entity": data}
