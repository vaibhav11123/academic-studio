"""Academic enrichment provider adapters."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from studio.academic.protocol import AcademicProvider


def default_providers() -> list[AcademicProvider]:
    from studio.academic.providers.arxiv import ArxivProvider
    from studio.academic.providers.crossref_provider import CrossrefProvider
    from studio.academic.providers.dblp_sparql import DblpSparqlProvider
    from studio.academic.providers.nih import NihProvider
    from studio.academic.providers.nsf import NsfProvider
    from studio.academic.providers.openaire import OpenaireProvider
    from studio.academic.providers.openalex_provider import OpenAlexProvider
    from studio.academic.providers.opencitations_provider import OpenCitationsProvider
    from studio.academic.providers.semanticscholar import SemanticScholarProvider

    return [
        OpenAlexProvider(),
        SemanticScholarProvider(),
        DblpSparqlProvider(),
        CrossrefProvider(),
        OpenCitationsProvider(),
        NsfProvider(),
        NihProvider(),
        OpenaireProvider(),
        ArxivProvider(),
    ]
