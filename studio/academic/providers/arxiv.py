"""arXiv Atom API — etiquette ≤1 request / 3 seconds."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import requests

from studio.academic.rate_limit import wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work

BASE = "https://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"


class ArxivProvider:
    name = "arxiv"
    supports_resolve_author = True
    supports_list_works = True
    supports_list_funding = False
    supports_related_authors = False

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        # arXiv has no stable author ids; use search query as synthetic id
        return [
            AuthorHit(
                display_name=name,
                external_id=f"au:{name}",
                source=self.name,
            )
        ]

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        query = author_external_id
        if query.startswith("au:"):
            query = query[3:]
        wait_host(BASE)
        resp = requests.get(
            BASE,
            params={
                "search_query": f'au:"{query}"',
                "start": 0,
                "max_results": min(25, max(1, limit)),
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            },
            timeout=30,
        )
        if resp.status_code >= 400:
            return []
        return _parse_atom(resp.text, self.name)

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        return []

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        return []


def _parse_atom(xml_text: str, source: str) -> list[Work]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    works: list[Work] = []
    for entry in root.findall(f"{ATOM}entry"):
        title = (entry.findtext(f"{ATOM}title") or "").strip().replace("\n", " ")
        if not title:
            continue
        published = entry.findtext(f"{ATOM}published") or ""
        year = None
        if len(published) >= 4 and published[:4].isdigit():
            year = int(published[:4])
        aid = entry.findtext(f"{ATOM}id") or ""
        abstract = (entry.findtext(f"{ATOM}summary") or "").strip()[:400] or None
        doi = None
        for link in entry.findall(f"{ATOM}link"):
            if link.attrib.get("title") == "doi":
                doi = (link.attrib.get("href") or "").split("doi.org/")[-1]
        works.append(
            Work(
                title=title,
                year=year,
                doi=doi,
                external_work_id=aid.rstrip("/").split("/")[-1] or None,
                url=aid or None,
                abstract=abstract,
                venue="arXiv",
                source=source,
            )
        )
    return works
