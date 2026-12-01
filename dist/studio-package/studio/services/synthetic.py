"""Tiny synthetic demo researchers for OSS / MCP / CLI free path.

Single source of truth also used by `seed_mini_bundled` so the web app
and CLI show the same people. Never include real GFI catalog rows here.
"""

from __future__ import annotations

from typing import Any

SYNTHETIC_RESEARCHERS: list[dict[str, Any]] = [
    {
        "id": "demo-ada-chen",
        "name": "Ada Example",
        "institution": "Example University",
        "email": "ada.example@uni.edu",
        "topics": ["distributed systems", "consensus", "edge computing"],
        "publications": [
            {
                "title": "Reliable Edge Consensus under Partial Connectivity",
                "year": 2024,
                "url": "https://example.edu/papers/edge-consensus-2024",
                "abstract": "We study consensus under intermittent edge connectivity.",
            }
        ],
        "funding_hint": "unknown",
        "source": "synthetic",
    },
    {
        "id": "demo-ben-okafor",
        "name": "Ben Example",
        "institution": "Sample Institute",
        "email": "ben.example@uni.edu",
        "topics": ["computational biology", "protein folding", "machine learning"],
        "publications": [
            {
                "title": "Lightweight Models for Protein Contact Prediction",
                "year": 2023,
                "url": "https://example.edu/papers/protein-contact-2023",
                "abstract": "Contact prediction with compact neural models.",
            }
        ],
        "funding_hint": "stated-yes",
        "source": "synthetic",
    },
    {
        "id": "demo-cara-nguyen",
        "name": "Cara Example",
        "institution": "Demo University",
        "email": "cara.example@uni.edu",
        "topics": ["human-computer interaction", "accessibility", "education technology"],
        "publications": [
            {
                "title": "Accessible Lab Notebooks for Undergraduate Research",
                "year": 2025,
                "url": "https://example.edu/papers/accessible-lab-2025",
                "abstract": "Lab notebooks designed for accessibility.",
            }
        ],
        "funding_hint": "unknown",
        "source": "synthetic",
    },
]


def find_synthetic(query: str = "", limit: int = 10) -> list[dict[str, Any]]:
    q = (query or "").strip().lower()
    rows = SYNTHETIC_RESEARCHERS
    if q:
        rows = [
            r
            for r in rows
            if q in r["name"].lower()
            or q in r["institution"].lower()
            or any(q in t for t in r["topics"])
            or q in r["id"].lower()
        ]
    return [dict(r) for r in rows[: max(1, limit)]]


def get_synthetic(researcher_id: str) -> dict[str, Any] | None:
    for r in SYNTHETIC_RESEARCHERS:
        if r["id"] == researcher_id:
            return dict(r)
    return None


def catalog_evidence_snippets() -> list[str]:
    """Known demo publication URLs/titles/topics for draft validation allowlists."""
    bits: list[str] = []
    for r in SYNTHETIC_RESEARCHERS:
        bits.extend(r.get("topics") or [])
        bits.append(r.get("name") or "")
        bits.append(r.get("institution") or "")
        for p in r.get("publications") or []:
            bits.append(p.get("title") or "")
            bits.append(p.get("url") or "")
            bits.append(p.get("abstract") or "")
    return [b for b in bits if b]
