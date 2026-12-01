"""Shared dataclasses for the academic intelligence engine."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Work:
    title: str
    year: int | None = None
    doi: str | None = None
    external_work_id: str | None = None
    url: str | None = None
    abstract: str | None = None
    venue: str | None = None
    cite_count: int | None = None
    oa_url: str | None = None
    source: str = ""


@dataclass
class AuthorHit:
    display_name: str
    external_id: str
    source: str
    affiliations: list[str] = field(default_factory=list)
    orcid: str | None = None
    score: float | None = None


@dataclass
class FundingAward:
    title: str
    funder: str
    award_id: str | None = None
    amount: float | None = None
    currency: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    pi_name: str | None = None
    abstract: str | None = None
    url: str | None = None
    source: str = ""


@dataclass
class RelatedEdge:
    from_id: str
    to_id: str
    kind: str
    weight: float | None = None
    label: str | None = None
    source: str = ""
    related_name: str | None = None


@dataclass
class ProviderError:
    provider: str
    code: str
    message: str
    retry_after: float | None = None


@dataclass
class EnrichResult:
    researcher_id: int
    ok: bool
    works_added: int = 0
    awards_added: int = 0
    edges_added: int = 0
    providers: dict[str, str] = field(default_factory=dict)
    errors: list[ProviderError] = field(default_factory=list)
    partial: bool = False
    topics: list[str] = field(default_factory=list)
