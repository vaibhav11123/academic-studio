"""OpenAlex adapter — wraps studio.openalex; fetches works at per-page 25."""

from __future__ import annotations

from typing import Any

import requests

from studio.academic.rate_limit import honor_retry_after, wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work
from studio.openalex import (
    BASE,
    OpenAlexError,
    _headers,
    classify_openalex_http,
    get_works_for_author,
)
from studio.secrets_store import get_secret


def _raise_or_empty(resp: requests.Response, url: str) -> None:
    """Classify OpenAlex errors; raise OpenAlexError for activation/warming so UI can hint."""
    if resp.status_code < 400:
        return
    classified = classify_openalex_http(
        resp.status_code, resp.text, dict(resp.headers)
    )
    if classified.get("retry_after"):
        honor_retry_after(url, float(classified["retry_after"]))
    # Surface activation / warming to callers; ordinary 4xx/5xx stay empty lists
    if classified.get("error") in {"key_not_activated", "account_warming", "rate_limited"}:
        raise OpenAlexError(classified)


class OpenAlexProvider:
    name = "openalex"
    supports_resolve_author = True
    supports_list_works = True
    supports_list_funding = True
    supports_related_authors = True

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        url = f"{BASE}/authors"
        params: dict[str, Any] = {"search": name, "per-page": 5}
        if affiliation:
            params["filter"] = f"last_known_institutions.display_name.search:{affiliation}"
        wait_host(url)
        resp = requests.get(url, params=params, headers=_headers(), timeout=30)
        _raise_or_empty(resp, url)
        if resp.status_code >= 400:
            return []
        hits: list[AuthorHit] = []
        for a in resp.json().get("results") or []:
            insts = a.get("last_known_institutions") or []
            aff = [i.get("display_name") or "" for i in insts if i.get("display_name")]
            oid = (a.get("id") or "").rstrip("/").split("/")[-1]
            hits.append(
                AuthorHit(
                    display_name=a.get("display_name") or name,
                    external_id=oid or (a.get("id") or ""),
                    source=self.name,
                    affiliations=aff,
                    orcid=(a.get("orcid") or "").rstrip("/").split("/")[-1] or None,
                )
            )
        return hits

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        aid = author_external_id
        if not aid.startswith("http"):
            aid = f"https://openalex.org/{aid}"
        url = f"{BASE}/works"
        params = {
            "filter": f"authorships.author.id:{aid}",
            "per-page": min(25, max(1, limit)),
        }
        wait_host(url)
        resp = requests.get(url, params=params, headers=_headers(), timeout=30)
        if resp.status_code == 429 or resp.status_code == 403:
            _raise_or_empty(resp, url)
            # If classify did not raise (unexpected), fall back to thin client
            thin = get_works_for_author(aid)
            if not thin.get("ok"):
                if thin.get("error") in {
                    "key_not_activated",
                    "account_warming",
                    "rate_limited",
                }:
                    raise OpenAlexError(thin)
                return []
            return [
                Work(
                    title=w.get("title") or "",
                    year=w.get("year"),
                    url=w.get("url"),
                    abstract=w.get("abstract"),
                    source=self.name,
                )
                for w in thin.get("works") or []
            ]
        if resp.status_code >= 400:
            return []
        works: list[Work] = []
        for w in resp.json().get("results") or []:
            title = w.get("title") or w.get("display_name") or ""
            if not title:
                continue
            primary = w.get("primary_location") or {}
            source = primary.get("source") or {}
            inv = w.get("abstract_inverted_index") or {}
            abstract = ""
            if inv:
                pairs = [(i, word) for word, idxs in inv.items() for i in idxs]
                abstract = " ".join(word for _, word in sorted(pairs))[:400]
            doi = w.get("doi") or ""
            if doi.startswith("https://doi.org/"):
                doi = doi.split("doi.org/", 1)[1]
            works.append(
                Work(
                    title=title,
                    year=w.get("publication_year"),
                    doi=doi or None,
                    external_work_id=(w.get("id") or "").rstrip("/").split("/")[-1] or None,
                    url=primary.get("landing_page_url") or w.get("id"),
                    abstract=abstract or None,
                    venue=source.get("display_name"),
                    cite_count=w.get("cited_by_count"),
                    oa_url=(w.get("open_access") or {}).get("oa_url"),
                    source=self.name,
                )
            )
        return works[:limit]

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        return []

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        aid = author_external_id
        if not aid.startswith("http"):
            aid = f"https://openalex.org/{aid}"
        url = f"{BASE}/authors/{aid}"
        wait_host(url)
        resp = requests.get(url, headers=_headers(), timeout=30)
        if resp.status_code >= 400:
            _raise_or_empty(resp, url)
            return []
        data = resp.json()
        edges: list[RelatedEdge] = []
        for c in (data.get("counts_by_year") or [])[:0]:
            _ = c
        # coauthors via related concepts not direct — use works coauthors lightly
        works_url = f"{BASE}/works"
        params = {
            "filter": f"authorships.author.id:{aid}",
            "per-page": 5,
            "select": "authorships",
        }
        wait_host(works_url)
        wresp = requests.get(works_url, params=params, headers=_headers(), timeout=30)
        if wresp.status_code >= 400:
            _raise_or_empty(wresp, works_url)
            return edges
        seen: set[str] = set()
        for w in wresp.json().get("results") or []:
            for auth in w.get("authorships") or []:
                author = auth.get("author") or {}
                oid = (author.get("id") or "").rstrip("/").split("/")[-1]
                if not oid or oid in seen or oid in aid:
                    continue
                seen.add(oid)
                edges.append(
                    RelatedEdge(
                        from_id=author_external_id,
                        to_id=oid,
                        kind="coauthor",
                        related_name=author.get("display_name"),
                        label=author.get("display_name"),
                        source=self.name,
                    )
                )
                if len(edges) >= limit:
                    return edges
        return edges

    def author_topics(self, author_external_id: str) -> list[str]:
        aid = author_external_id
        if not aid.startswith("http"):
            aid = f"https://openalex.org/{aid}"
        url = f"{BASE}/authors/{aid}"
        wait_host(url)
        resp = requests.get(url, headers=_headers(), timeout=30)
        if resp.status_code >= 400:
            _raise_or_empty(resp, url)
            return []
        topics = []
        for t in resp.json().get("topics") or []:
            name = t.get("display_name")
            if name:
                topics.append(name)
        return topics[:12]


def polite_email() -> str | None:
    return get_secret("openalex_email") or get_secret("unpaywall_email")
