"""Shared academic services used by MCP, desktop, and agents."""

from studio.services.academic import (
    assess_research_fit,
    create_review_request,
    discover_researchers,
    generate_evidence_bound_draft,
    get_capabilities,
    get_dataset_coverage,
    get_health,
    get_professor_brief,
    get_review_status,
    validate_draft_evidence,
)

__all__ = [
    "assess_research_fit",
    "create_review_request",
    "discover_researchers",
    "generate_evidence_bound_draft",
    "get_capabilities",
    "get_dataset_coverage",
    "get_health",
    "get_professor_brief",
    "get_review_status",
    "validate_draft_evidence",
]
