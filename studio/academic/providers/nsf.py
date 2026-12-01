"""NSF Awards API."""

from __future__ import annotations

import requests

from studio.academic.rate_limit import wait_host
from studio.academic.types import AuthorHit, FundingAward, RelatedEdge, Work

BASE = "https://api.nsf.gov/services/v1/awards.json"


class NsfProvider:
    name = "nsf"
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
        wait_host(BASE)
        resp = requests.get(
            BASE,
            params={"pdPIName": name, "printFields": "id,title,fundsObligatedAmt,startDate,expDate,piFirstName,piLastName,abstractText,agency", "rpp": 25},
            timeout=30,
        )
        if resp.status_code >= 400:
            return []
        data = resp.json()
        response = data.get("response") or data
        awards_raw = response.get("award") or []
        if isinstance(awards_raw, dict):
            awards_raw = [awards_raw]
        out: list[FundingAward] = []
        for a in awards_raw:
            title = a.get("title") or ""
            if not title:
                continue
            amount = None
            try:
                amount = float(a.get("fundsObligatedAmt") or 0) or None
            except (TypeError, ValueError):
                amount = None
            pi = " ".join(
                x for x in [a.get("piFirstName"), a.get("piLastName")] if x
            ).strip() or None
            aid = str(a.get("id") or "") or None
            out.append(
                FundingAward(
                    title=title,
                    funder=a.get("agency") or "NSF",
                    award_id=aid,
                    amount=amount,
                    currency="USD",
                    start_date=a.get("startDate"),
                    end_date=a.get("expDate"),
                    pi_name=pi,
                    abstract=(a.get("abstractText") or "")[:500] or None,
                    url=f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={aid}" if aid else None,
                    source=self.name,
                )
            )
        return out

    def related_authors(
        self, author_external_id: str, *, limit: int = 10
    ) -> list[RelatedEdge]:
        return []
