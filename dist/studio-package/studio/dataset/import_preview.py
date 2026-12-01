"""Studio-ready signed import preview (commerce path).

Verifies manifest shape and refuses unsigned/mismatched packages.
Does not embed commercial catalog bytes in OSS.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from studio.dataset.tiers import summarize_tiers


@dataclass
class ImportPreview:
    ok: bool
    edition: str
    row_count: int
    tier_summary: dict[str, Any]
    signature_ok: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def preview_package(
    rows: list[dict[str, Any]],
    *,
    edition: str,
    manifest_hash: str,
    signature: str,
    expected_public_stub: str = "demo-public",
) -> ImportPreview:
    """Preview import. Signature check is HMAC-stub for v1.0 path — real issuer keys stay private."""
    payload = json.dumps({"edition": edition, "n": len(rows)}, sort_keys=True).encode()
    digest = hashlib.sha256(payload).hexdigest()
    # Controlled stub: accept signature == sha256(manifest_hash + expected_public_stub)
    expected_sig = hashlib.sha256(f"{manifest_hash}:{expected_public_stub}".encode()).hexdigest()
    sig_ok = signature == expected_sig and bool(manifest_hash)
    tiers = summarize_tiers(rows)
    if not sig_ok:
        return ImportPreview(
            ok=False,
            edition=edition,
            row_count=len(rows),
            tier_summary=tiers,
            signature_ok=False,
            detail="Signature mismatch — refuse import (no catalog write).",
        )
    if digest and not rows:
        return ImportPreview(
            ok=False,
            edition=edition,
            row_count=0,
            tier_summary=tiers,
            signature_ok=True,
            detail="Empty package",
        )
    return ImportPreview(
        ok=True,
        edition=edition,
        row_count=len(rows),
        tier_summary=tiers,
        signature_ok=True,
        detail=f"Ready to import {len(rows)} rows · Tier A rate {tiers['tier_a_rate']}",
    )


def demo_signature(manifest_hash: str, public_stub: str = "demo-public") -> str:
    return hashlib.sha256(f"{manifest_hash}:{public_stub}".encode()).hexdigest()
