"""OpenCitations edges wrapping studio.academic.opencitations."""

from __future__ import annotations

from studio.academic.opencitations import citations_for_doi
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work


class OpenCitationsProvider:
    name = "opencitations"
    supports_resolve_author = False
    supports_list_works = False
    supports_list_funding = False
    supports_related_authors = True

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        return []

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        return []

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        return []

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        # author_external_id may be a DOI for this provider
        result = citations_for_doi(author_external_id)
        if not result.get("ok"):
            return []
        edges: list[RelatedEdge] = []
        doi = result.get("doi") or author_external_id
        for citing in result.get("citing") or []:
            edges.append(
                RelatedEdge(
                    from_id=doi,
                    to_id=citing,
                    kind="citation",
                    label=citing,
                    source=self.name,
                )
            )
            if len(edges) >= limit:
                return edges
        for cited in result.get("cited") or []:
            edges.append(
                RelatedEdge(
                    from_id=doi,
                    to_id=cited,
                    kind="citation",
                    label=cited,
                    source=self.name,
                )
            )
            if len(edges) >= limit:
                return edges
        return edges

    def edges_for_doi(self, doi: str, *, limit: int = 25) -> list[RelatedEdge]:
        return self.related_authors(doi, limit=limit)
