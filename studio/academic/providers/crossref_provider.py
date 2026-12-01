"""Crossref provider wrapping studio.academic.crossref."""

from __future__ import annotations

import requests

from studio.academic.crossref import lookup_doi, normalize_doi
from studio.academic.rate_limit import wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work

BASE = "https://api.crossref.org"
UA = {"User-Agent": "AcademicOutreachStudio/1.0 (mailto:support@academic-outreach.studio)"}


class CrossrefProvider:
    name = "crossref"
    supports_resolve_author = True
    supports_list_works = True
    supports_list_funding = False
    supports_related_authors = False

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        url = f"{BASE}/works"
        params = {"query.author": name, "rows": 5}
        if affiliation:
            params["query.affiliation"] = affiliation
        wait_host(url)
        resp = requests.get(url, params=params, headers=UA, timeout=25)
        if resp.status_code >= 400:
            return []
        # Crossref works search does not return stable author ids; synthesize from name
        return [
            AuthorHit(
                display_name=name,
                external_id=f"name:{name}",
                source=self.name,
                affiliations=[affiliation] if affiliation else [],
            )
        ]

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        name = author_external_id
        if name.startswith("name:"):
            name = name[5:]
        url = f"{BASE}/works"
        wait_host(url)
        resp = requests.get(
            url,
            params={"query.author": name, "rows": min(25, max(1, limit))},
            headers=UA,
            timeout=25,
        )
        if resp.status_code >= 400:
            return []
        works: list[Work] = []
        for item in (resp.json().get("message") or {}).get("items") or []:
            titles = item.get("title") or []
            title = titles[0] if titles else ""
            if not title:
                continue
            year = None
            issued = (item.get("issued") or {}).get("date-parts") or []
            if issued and issued[0]:
                year = issued[0][0]
            doi = item.get("DOI")
            works.append(
                Work(
                    title=title,
                    year=year,
                    doi=doi,
                    external_work_id=doi,
                    url=item.get("URL") or (f"https://doi.org/{doi}" if doi else None),
                    venue=(item.get("container-title") or [None])[0],
                    cite_count=item.get("is-referenced-by-count"),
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
        return []

    def work_for_doi(self, doi: str) -> Work | None:
        result = lookup_doi(doi)
        if not result.get("ok"):
            return None
        return Work(
            title=result.get("title") or "",
            year=result.get("year"),
            doi=normalize_doi(doi),
            url=result.get("url"),
            venue=result.get("container"),
            source=self.name,
        )
