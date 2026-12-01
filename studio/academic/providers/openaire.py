"""OpenAIRE Research Graph API."""

from __future__ import annotations

import requests

from studio.academic.rate_limit import wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work

BASE = "https://api.openaire.eu/graph"


class OpenaireProvider:
    name = "openaire"
    supports_resolve_author = True
    supports_list_works = False
    supports_list_funding = True
    supports_related_authors = False

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        url = f"{BASE}/researchProducts"
        wait_host(url)
        # Use search to surface author ids from product authorship when available
        resp = requests.get(
            url,
            params={"search": name, "type": "publication", "pageSize": 5},
            timeout=30,
        )
        if resp.status_code >= 400:
            return []
        hits: list[AuthorHit] = []
        seen: set[str] = set()
        for item in resp.json().get("results") or resp.json().get("researchProducts") or []:
            for a in item.get("authors") or []:
                aname = a.get("fullName") or a.get("name") or ""
                aid = str(a.get("id") or a.get("pid") or aname)
                if not aname or aid in seen:
                    continue
                if name.lower() not in aname.lower():
                    continue
                seen.add(aid)
                hits.append(
                    AuthorHit(
                        display_name=aname,
                        external_id=aid,
                        source=self.name,
                    )
                )
        return hits[:5]

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        return []

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        if not name:
            return []
        url = f"{BASE}/projects"
        wait_host(url)
        resp = requests.get(
            url,
            params={"search": name, "pageSize": 25},
            timeout=30,
        )
        if resp.status_code >= 400:
            # legacy fallback
            legacy = "https://api.openaire.eu/search/projects"
            wait_host(legacy)
            resp = requests.get(
                legacy,
                params={"keywords": name, "size": 25, "format": "json"},
                timeout=30,
            )
            if resp.status_code >= 400:
                return []
            return _parse_legacy_projects(resp.json(), self.name)
        out: list[FundingAward] = []
        for p in resp.json().get("results") or resp.json().get("projects") or []:
            title = p.get("title") or p.get("displayName") or ""
            if isinstance(title, dict):
                title = title.get("value") or title.get("en") or ""
            if not title:
                continue
            funder = ""
            funders = p.get("funders") or p.get("funding") or []
            if funders and isinstance(funders, list):
                f0 = funders[0]
                funder = f0.get("name") or f0.get("shortName") or ""
            out.append(
                FundingAward(
                    title=str(title),
                    funder=funder or "OpenAIRE",
                    award_id=str(p.get("id") or p.get("code") or "") or None,
                    start_date=p.get("startDate"),
                    end_date=p.get("endDate"),
                    abstract=(p.get("summary") or p.get("description") or "")[:500] or None,
                    url=p.get("websiteUrl") or p.get("url"),
                    source=self.name,
                )
            )
        return out

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        return []


def _parse_legacy_projects(data: dict, source: str) -> list[FundingAward]:
    results = (
        ((data.get("response") or {}).get("results") or {}).get("result") or []
    )
    if isinstance(results, dict):
        results = [results]
    out: list[FundingAward] = []
    for r in results:
        meta = ((r.get("metadata") or {}).get("oaf:entity") or {}).get("oaf:project") or {}
        title = meta.get("title") or ""
        if isinstance(title, dict):
            title = title.get("$") or title.get("content") or ""
        if not title:
            continue
        code = meta.get("code")
        if isinstance(code, dict):
            code = code.get("$")
        out.append(
            FundingAward(
                title=str(title),
                funder="OpenAIRE",
                award_id=str(code) if code else None,
                source=source,
            )
        )
    return out
