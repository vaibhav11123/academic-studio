"""DBLP via SPARQL (not HTML search — Anubis-blocked)."""

from __future__ import annotations

import requests

from studio.academic.rate_limit import wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work

SPARQL = "https://sparql.dblp.org/sparql"
HEADERS = {"Accept": "application/sparql-results+json"}


def _query(sparql: str) -> list[dict]:
    wait_host(SPARQL)
    resp = requests.get(
        SPARQL,
        params={"query": sparql},
        headers=HEADERS,
        timeout=30,
    )
    if resp.status_code >= 400:
        return []
    bindings = (resp.json().get("results") or {}).get("bindings") or []
    out = []
    for b in bindings:
        row = {}
        for k, v in b.items():
            row[k] = v.get("value") if isinstance(v, dict) else v
        out.append(row)
    return out


class DblpSparqlProvider:
    name = "dblp"
    supports_resolve_author = True
    supports_list_works = True
    supports_list_funding = False
    supports_related_authors = False

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        safe = name.replace('"', "")
        q = f"""
        PREFIX dblp: <https://dblp.org/rdf/schema#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT ?person ?label WHERE {{
          ?person a dblp:Person ;
                  rdfs:label ?label .
          FILTER(CONTAINS(LCASE(STR(?label)), LCASE("{safe}")))
        }} LIMIT 5
        """
        hits: list[AuthorHit] = []
        for row in _query(q):
            pid = (row.get("person") or "").rstrip("/").split("/")[-1]
            hits.append(
                AuthorHit(
                    display_name=row.get("label") or name,
                    external_id=pid or (row.get("person") or ""),
                    source=self.name,
                )
            )
        return hits

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        if author_external_id.startswith("http"):
            person = author_external_id
        else:
            person = f"https://dblp.org/pid/{author_external_id}"
        q = f"""
        PREFIX dblp: <https://dblp.org/rdf/schema#>
        SELECT ?title ?year ?doi ?url WHERE {{
          <{person}> dblp:authorOf ?pub .
          ?pub dblp:title ?title .
          OPTIONAL {{ ?pub dblp:yearOfPublication ?year }}
          OPTIONAL {{ ?pub dblp:doi ?doi }}
          OPTIONAL {{ ?pub dblp:primaryElectronicEdition ?url }}
        }} LIMIT {min(25, max(1, limit))}
        """
        works: list[Work] = []
        for row in _query(q):
            title = row.get("title") or ""
            if not title:
                continue
            year = None
            if row.get("year"):
                try:
                    year = int(str(row["year"])[:4])
                except ValueError:
                    year = None
            doi = row.get("doi") or None
            if doi and doi.startswith("https://doi.org/"):
                doi = doi.split("doi.org/", 1)[1]
            works.append(
                Work(
                    title=title,
                    year=year,
                    doi=doi,
                    url=row.get("url"),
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
