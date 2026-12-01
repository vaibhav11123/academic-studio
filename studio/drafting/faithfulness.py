"""Claim faithfulness judge — block invented academic claims before approve/send."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from studio.drafts import has_hard_evidence_violation


@dataclass
class FaithfulnessReport:
    ok: bool
    hard_fail: bool
    claims_checked: int = 0
    unsupported: list[str] = field(default_factory=list)
    invented_urls: list[str] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_CLAIM_PATTERNS = [
    re.compile(
        r"(?:I (?:studied|researched|worked on|published|discovered|invented|proved)|"
        r"your (?:paper|novel finding) (?:on|titled))\s+([^.!\n]{12,80})",
        re.I,
    ),
]


def judge_draft(body: str, evidence_snippets: list[str] | None = None) -> FaithfulnessReport:
    allowed = list(evidence_snippets or [])
    invented_urls: list[str] = []
    for url in re.findall(r"https?://\S+", body or ""):
        cleaned = url.rstrip(").,")
        if not any(cleaned in (s or "") for s in allowed):
            invented_urls.append(cleaned)

    unsupported: list[str] = []
    claims = 0
    allowed_l = " ".join(allowed).lower()
    for pat in _CLAIM_PATTERNS:
        for m in pat.finditer(body or ""):
            claims += 1
            claim = m.group(0).strip()
            tokens = [t for t in re.findall(r"[a-z0-9]{5,}", claim.lower())]
            if tokens and not any(t in allowed_l for t in tokens):
                unsupported.append(claim[:120])

    hard = bool(invented_urls) or bool(unsupported) or has_hard_evidence_violation(body or "", allowed)
    return FaithfulnessReport(
        ok=not hard,
        hard_fail=hard,
        claims_checked=claims,
        unsupported=unsupported,
        invented_urls=invented_urls,
        detail="Blocked: unsupported claims or URLs." if hard else "Faithfulness checks passed.",
    )
