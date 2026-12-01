"""Public academic metadata adapters and intelligence engine."""

from studio.academic.crossref import lookup_doi
from studio.academic.opencitations import citations_for_doi
from studio.academic.orcid_local import lookup_orcid, search_name
from studio.academic.orchestrator import enrich_researcher
from studio.academic.types import (
    AuthorHit,
    EnrichResult,
    FundingAward,
    ProviderError,
    RelatedEdge,
    Work,
)

__all__ = [
    "lookup_doi",
    "citations_for_doi",
    "lookup_orcid",
    "search_name",
    "enrich_researcher",
    "Work",
    "AuthorHit",
    "FundingAward",
    "RelatedEdge",
    "ProviderError",
    "EnrichResult",
]
