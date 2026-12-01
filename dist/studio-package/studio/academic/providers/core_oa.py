"""CORE OA API v3 — downloadUrl only (no fulltext sentinel)."""

from __future__ import annotations

import requests

from studio.academic.crossref import normalize_doi
from studio.academic.rate_limit import wait_host
from studio.secrets_store import get_secret

BASE = "https://api.core.ac.uk/v3"


def _headers() -> dict[str, str]:
    key = get_secret("core_api_key")
    h = {"User-Agent": "AcademicOutreachStudio/1.0"}
    if key:
        h["Authorization"] = f"Bearer {key}"
    return h


def download_url_for_doi(doi: str) -> str | None:
    d = normalize_doi(doi)
    if not d:
        return None
    url = f"{BASE}/search/works"
    wait_host(url)
    resp = requests.get(
        url,
        params={"q": f'doi:"{d}"', "limit": 1},
        headers=_headers(),
        timeout=25,
    )
    if resp.status_code >= 400:
        return None
    results = resp.json().get("results") or []
    if not results:
        return None
    item = results[0]
    # Prefer explicit downloadUrl; never invent fulltext from abstract
    dl = item.get("downloadUrl") or item.get("download_url")
    if dl and isinstance(dl, str) and dl.startswith("http"):
        return dl
    return None


def lookup_doi(doi: str) -> dict:
    d = normalize_doi(doi)
    if not d:
        return {"ok": False, "message": "Enter a DOI."}
    dl = download_url_for_doi(d)
    if not dl:
        return {"ok": False, "message": "No CORE downloadUrl for this DOI.", "doi": d}
    return {"ok": True, "doi": d, "downloadUrl": dl}
