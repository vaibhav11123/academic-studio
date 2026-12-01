"""Semantic Scholar Graph API v1."""

from __future__ import annotations

from typing import Any

import requests

from studio.academic.rate_limit import honor_retry_after, parse_retry_after, wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work
from studio.secrets_store import get_secret

BASE = "https://api.semanticscholar.org/graph/v1"


def _headers() -> dict[str, str]:
    key = get_secret("semanticscholar_api_key")
    h = {"User-Agent": "AcademicOutreachStudio/1.0"}
    if key:
        h["x-api-key"] = key
    return h


class SemanticScholarProvider:
    name = "semanticscholar"
    supports_resolve_author = True
    supports_list_works = True
    supports_list_funding = False
    supports_related_authors = True

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        url = f"{BASE}/author/search"
        params: dict[str, Any] = {"query": name, "limit": 5, "fields": "name,affiliations,externalIds"}
        wait_host(url)
        resp = requests.get(url, params=params, headers=_headers(), timeout=30)
        if resp.status_code == 429:
            honor_retry_after(url, parse_retry_after(resp.headers.get("Retry-After")) or 1.0)
            return []
        if resp.status_code >= 400:
            return []
        hits: list[AuthorHit] = []
        for a in resp.json().get("data") or []:
            aff = a.get("affiliations") or []
            if affiliation and aff:
                if not any(affiliation.lower() in (x or "").lower() for x in aff):
                    continue
            ext = a.get("externalIds") or {}
            hits.append(
                AuthorHit(
                    display_name=a.get("name") or name,
                    external_id=str(a.get("authorId") or ""),
                    source=self.name,
                    affiliations=list(aff),
                    orcid=ext.get("ORCID"),
                )
            )
        return hits

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        url = f"{BASE}/author/{author_external_id}/papers"
        params = {
            "limit": min(25, max(1, limit)),
            "fields": "title,year,externalIds,url,abstract,venue,citationCount,openAccessPdf",
        }
        wait_host(url)
        resp = requests.get(url, params=params, headers=_headers(), timeout=30)
        if resp.status_code == 429:
            honor_retry_after(url, parse_retry_after(resp.headers.get("Retry-After")) or 1.0)
            return []
        if resp.status_code >= 400:
            return []
        works: list[Work] = []
        for p in resp.json().get("data") or []:
            title = p.get("title") or ""
            if not title:
                continue
            ext = p.get("externalIds") or {}
            oa = (p.get("openAccessPdf") or {}).get("url")
            works.append(
                Work(
                    title=title,
                    year=p.get("year"),
                    doi=ext.get("DOI"),
                    external_work_id=str(p.get("paperId") or "") or None,
                    url=p.get("url"),
                    abstract=(p.get("abstract") or "")[:400] or None,
                    venue=p.get("venue"),
                    cite_count=p.get("citationCount"),
                    oa_url=oa,
                    source=self.name,
                )
            )
        return works

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        return []

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        url = f"{BASE}/author/{author_external_id}"
        params = {"fields": "papers.authors"}
        wait_host(url)
        resp = requests.get(url, params=params, headers=_headers(), timeout=30)
        if resp.status_code >= 400:
            return []
        seen: set[str] = set()
        edges: list[RelatedEdge] = []
        for p in resp.json().get("papers") or []:
            for a in p.get("authors") or []:
                aid = str(a.get("authorId") or "")
                if not aid or aid == author_external_id or aid in seen:
                    continue
                seen.add(aid)
                edges.append(
                    RelatedEdge(
                        from_id=author_external_id,
                        to_id=aid,
                        kind="coauthor",
                        related_name=a.get("name"),
                        label=a.get("name"),
                        source=self.name,
                    )
                )
                if len(edges) >= limit:
                    return edges
        return edges
