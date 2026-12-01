"""AcademicProvider Protocol — capability flags + adapter methods."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work


@runtime_checkable
class AcademicProvider(Protocol):
    name: str
    supports_resolve_author: bool
    supports_list_works: bool
    supports_list_funding: bool
    supports_related_authors: bool

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        ...

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        ...

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        ...

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        ...
