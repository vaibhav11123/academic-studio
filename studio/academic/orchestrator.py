"""Fan-out enrichment across academic providers with partial success."""

from __future__ import annotations

import sqlite3
import time
from typing import Iterable

from studio.academic.circuit import CircuitBreaker
from studio.academic.ingest import (
    attach_ids,
    update_researcher_enrichment,
    upsert_works,
    write_funding_awards,
    write_research_edges,
)
from studio.academic.providers import default_providers
from studio.academic.providers.core_oa import download_url_for_doi
from studio.academic.providers.openalex_provider import OpenAlexProvider
from studio.academic.providers.ror import resolve_affiliation
from studio.academic.providers.unpaywall import oa_url_for_doi
from studio.academic.types import EnrichResult, ProviderError, Work
from studio.openalex import OpenAlexError

_BREAKERS: dict[str, CircuitBreaker] = {}


def _breaker(name: str) -> CircuitBreaker:
    b = _BREAKERS.get(name)
    if b is None:
        b = CircuitBreaker(name=name, failure_threshold=5, cooldown_s=60.0)
        _BREAKERS[name] = b
    return b


def _external_ids(conn: sqlite3.Connection, researcher_id: int) -> dict[str, str]:
    rows = conn.execute(
        "SELECT source, external_id FROM researcher_id WHERE researcher_id = ?",
        (researcher_id,),
    ).fetchall()
    return {r["source"]: r["external_id"] for r in rows}


def _affiliation(conn: sqlite3.Connection, researcher_id: int) -> str | None:
    row = conn.execute(
        """
        SELECT institution FROM affiliation
        WHERE researcher_id = ? AND is_current = 1
        ORDER BY id DESC LIMIT 1
        """,
        (researcher_id,),
    ).fetchone()
    return row["institution"] if row else None


def enrich_researcher(
    conn: sqlite3.Connection,
    researcher_id: int,
    *,
    consent: bool,
    wall_clock_s: float = 45,
    providers: Iterable | None = None,
) -> EnrichResult:
    result = EnrichResult(researcher_id=researcher_id, ok=False)
    if not consent:
        result.errors.append(
            ProviderError("orchestrator", "consent_required", "Network enrichment requires consent")
        )
        result.providers["orchestrator"] = "blocked"
        update_researcher_enrichment(conn, researcher_id, status="blocked")
        return result

    row = conn.execute(
        "SELECT * FROM researcher WHERE id = ?", (researcher_id,)
    ).fetchone()
    if row is None:
        result.errors.append(
            ProviderError("orchestrator", "not_found", f"researcher {researcher_id} missing")
        )
        return result

    name = row["display_name"]
    affiliation = _affiliation(conn, researcher_id)
    ids = _external_ids(conn, researcher_id)
    deadline = time.monotonic() + max(1.0, wall_clock_s)
    adapters = list(providers) if providers is not None else default_providers()
    topics: list[str] = []
    works_buf: list[Work] = []

    # Optional ROR normalize for current affiliation
    if affiliation and time.monotonic() < deadline:
        try:
            ror = resolve_affiliation(affiliation)
            if ror and ror.get("ror_id"):
                attach_ids(conn, researcher_id, [("ror", str(ror["ror_id"]))])
                result.providers["ror"] = "ok"
            else:
                result.providers["ror"] = "empty"
        except Exception as exc:  # noqa: BLE001
            result.providers["ror"] = "error"
            result.errors.append(ProviderError("ror", "exception", str(exc)[:200]))

    for provider in adapters:
        if time.monotonic() >= deadline:
            result.providers[provider.name] = "timeout"
            result.partial = True
            continue
        br = _breaker(provider.name)
        if not br.allow():
            result.providers[provider.name] = "circuit_open"
            result.partial = True
            continue
        try:
            ext = ids.get(provider.name)
            if provider.supports_resolve_author and not ext:
                hits = provider.resolve_author(name, affiliation=affiliation)
                if hits:
                    ext = hits[0].external_id
                    attach_ids(conn, researcher_id, [(provider.name, ext)])
                    ids[provider.name] = ext
                    if hits[0].orcid:
                        attach_ids(conn, researcher_id, [("orcid", hits[0].orcid)])

            if provider.supports_list_works and ext and time.monotonic() < deadline:
                works = provider.list_works(ext, limit=25)
                works_buf.extend(works)
                result.works_added += upsert_works(conn, researcher_id, works)

            if provider.supports_list_funding and time.monotonic() < deadline:
                awards = provider.list_funding(name=name, orcid=ids.get("orcid"))
                result.awards_added += write_funding_awards(conn, researcher_id, awards)

            if provider.supports_related_authors and ext and time.monotonic() < deadline:
                # OpenCitations expects DOI; use works DOIs when provider is OC
                if provider.name == "opencitations":
                    dois = [
                        w.doi for w in works_buf if w.doi
                    ][:3]
                    edges = []
                    for d in dois:
                        edges.extend(provider.related_authors(d, limit=8))
                    result.edges_added += write_research_edges(conn, researcher_id, edges)
                else:
                    edges = provider.related_authors(ext, limit=10)
                    result.edges_added += write_research_edges(conn, researcher_id, edges)

            if isinstance(provider, OpenAlexProvider) and ext:
                topics.extend(provider.author_topics(ext))

            br.record_success()
            result.providers[provider.name] = "ok"
        except OpenAlexError as exc:
            # Don't trip the circuit for activation / new-account drip — student action
            if exc.error not in {"key_not_activated", "account_warming"}:
                br.record_failure()
            result.providers[provider.name] = exc.error
            result.errors.append(
                ProviderError(
                    provider.name,
                    exc.error,
                    (exc.student_hint or str(exc))[:240],
                )
            )
            result.partial = True
        except Exception as exc:  # noqa: BLE001
            br.record_failure()
            result.providers[provider.name] = "error"
            result.errors.append(
                ProviderError(provider.name, "exception", str(exc)[:200])
            )
            result.partial = True

    # OA link enrichment for works that have DOI but no oa_url
    if time.monotonic() < deadline:
        try:
            pub_cols = {
                r["name"] if hasattr(r, "keys") else r[1]
                for r in conn.execute("PRAGMA table_info(publication)").fetchall()
            }
            if "doi" in pub_cols and "oa_url" in pub_cols:
                rows = conn.execute(
                    """
                    SELECT id, doi FROM publication
                    WHERE researcher_id = ? AND doi IS NOT NULL
                      AND (oa_url IS NULL OR oa_url = '')
                    LIMIT 5
                    """,
                    (researcher_id,),
                ).fetchall()
                for prow in rows:
                    if time.monotonic() >= deadline:
                        break
                    doi = prow["doi"]
                    oa = oa_url_for_doi(doi) or download_url_for_doi(doi)
                    if oa:
                        conn.execute(
                            "UPDATE publication SET oa_url = ? WHERE id = ?",
                            (oa, prow["id"]),
                        )
                result.providers["oa"] = "ok"
        except Exception as exc:  # noqa: BLE001
            result.providers["oa"] = "error"
            result.errors.append(ProviderError("oa", "exception", str(exc)[:200]))

    ok_count = sum(1 for v in result.providers.values() if v == "ok")
    err_count = sum(1 for v in result.providers.values() if v == "error")
    result.ok = ok_count > 0
    result.partial = result.partial or (ok_count > 0 and err_count > 0)
    result.topics = topics[:20]
    status = "ok" if result.ok and not result.partial else ("partial" if result.ok else "failed")
    update_researcher_enrichment(
        conn, researcher_id, status=status, topics=result.topics or None
    )
    return result
