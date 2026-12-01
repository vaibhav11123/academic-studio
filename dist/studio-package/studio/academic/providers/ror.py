"""ROR organization lookup — affiliation matches with chosen:true only."""

from __future__ import annotations

from typing import Any

import requests

from studio.academic.rate_limit import wait_host

BASE = "https://api.ror.org/v2/organizations"


def resolve_affiliation(affiliation: str) -> dict[str, Any] | None:
    """Return the chosen ROR match for an affiliation string, or None."""
    text = (affiliation or "").strip()
    if not text:
        return None
    url = BASE
    wait_host(url)
    resp = requests.get(url, params={"affiliation": text}, timeout=20)
    if resp.status_code >= 400:
        return None
    items = resp.json().get("items") or []
    for item in items:
        if item.get("chosen") is True:
            org = item.get("organization") or item
            names = org.get("names") or []
            display = ""
            for n in names:
                if "ror_display" in (n.get("types") or []):
                    display = n.get("value") or ""
                    break
            if not display and names:
                display = names[0].get("value") or ""
            return {
                "ror_id": org.get("id") or item.get("id"),
                "name": display or text,
                "country": ((org.get("locations") or [{}])[0].get("geonames_details") or {}).get(
                    "country_code"
                ),
                "homepage": (org.get("links") or [None])[0],
                "score": item.get("score"),
                "raw": org,
            }
    return None


def search_organizations(query: str, *, limit: int = 5) -> list[dict[str, Any]]:
    wait_host(BASE)
    resp = requests.get(BASE, params={"query": query}, timeout=20)
    if resp.status_code >= 400:
        return []
    out = []
    for item in (resp.json().get("items") or [])[:limit]:
        names = item.get("names") or []
        display = ""
        for n in names:
            if "ror_display" in (n.get("types") or []):
                display = n.get("value") or ""
                break
        if not display and names:
            display = names[0].get("value") or ""
        out.append({"ror_id": item.get("id"), "name": display, "raw": item})
    return out
