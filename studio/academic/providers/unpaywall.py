"""Unpaywall OA DOI lookup."""

from __future__ import annotations

import requests

from studio.academic.crossref import normalize_doi
from studio.academic.rate_limit import wait_host
from studio.secrets_store import get_secret

BASE = "https://api.unpaywall.org/v2"


def _email() -> str:
    return (
        get_secret("unpaywall_email")
        or get_secret("openalex_email")
        or "support@academic-outreach.studio"
    )


def oa_url_for_doi(doi: str) -> str | None:
    d = normalize_doi(doi)
    if not d:
        return None
    url = f"{BASE}/{d}"
    wait_host(url)
    resp = requests.get(url, params={"email": _email()}, timeout=20)
    if resp.status_code >= 400:
        return None
    data = resp.json()
    best = data.get("best_oa_location") or {}
    return best.get("url_for_pdf") or best.get("url") or data.get("doi_url")


def lookup(doi: str) -> dict:
    d = normalize_doi(doi)
    if not d:
        return {"ok": False, "message": "Enter a DOI."}
    url = f"{BASE}/{d}"
    wait_host(url)
    resp = requests.get(url, params={"email": _email()}, timeout=20)
    if resp.status_code == 404:
        return {"ok": False, "message": "DOI not in Unpaywall.", "doi": d}
    if resp.status_code >= 400:
        return {"ok": False, "message": f"Unpaywall HTTP {resp.status_code}", "doi": d}
    data = resp.json()
    best = data.get("best_oa_location") or {}
    return {
        "ok": True,
        "doi": d,
        "is_oa": bool(data.get("is_oa")),
        "oa_url": best.get("url_for_pdf") or best.get("url"),
        "oa_status": data.get("oa_status"),
        "title": data.get("title"),
        "year": data.get("year"),
    }
