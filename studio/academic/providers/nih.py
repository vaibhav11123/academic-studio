"""NIH RePORTER projects API."""

from __future__ import annotations

import requests

from studio.academic.rate_limit import wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work

BASE = "https://api.reporter.nih.gov/v2/projects/search"


class NihProvider:
    name = "nih"
    supports_resolve_author = False
    supports_list_works = False
    supports_list_funding = True
    supports_related_authors = False

    def resolve_author(
        self, name: str, *, affiliation: str | None = None
    ) -> list[AuthorHit]:
        return []

    def list_works(self, author_external_id: str, *, limit: int = 25) -> list[Work]:
        return []

    def list_funding(
        self, *, name: str | None = None, orcid: str | None = None
    ) -> list[FundingAward]:
        if not name:
            return []
        payload = {
            "criteria": {"pi_names": [{"any_name": name}]},
            "offset": 0,
            "limit": 25,
        }
        wait_host(BASE)
        resp = requests.post(BASE, json=payload, timeout=30)
        if resp.status_code >= 400:
            return []
        out: list[FundingAward] = []
        for p in resp.json().get("results") or []:
            title = p.get("project_title") or ""
            if not title:
                continue
            amount = p.get("award_amount")
            try:
                amount_f = float(amount) if amount is not None else None
            except (TypeError, ValueError):
                amount_f = None
            pi_list = p.get("principal_investigators") or []
            pi_name = None
            if pi_list:
                first = pi_list[0]
                pi_name = " ".join(
                    x for x in [first.get("first_name"), first.get("last_name")] if x
                ).strip() or None
            appl = str(p.get("appl_id") or p.get("project_num") or "") or None
            out.append(
                FundingAward(
                    title=title,
                    funder=(p.get("agency_ic_fundings") or [{}])[0].get("name") or "NIH",
                    award_id=appl,
                    amount=amount_f,
                    currency="USD",
                    start_date=p.get("project_start_date"),
                    end_date=p.get("project_end_date"),
                    pi_name=pi_name,
                    abstract=(p.get("abstract_text") or "")[:500] or None,
                    url=p.get("project_detail_url"),
                    source=self.name,
                )
            )
        return out

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        return []
