"""Live-dynamic matching weights (Part P).

Score:
  S(u,r) = w_t T + w_m M + w_e E + w_c C + w_f F + w_a A

Baseline weights are illustrative priors. They **update live** from:
  - profile evidence density (what the student can actually prove)
  - outcome signals (shortlist pins, draft approvals, application progress)
  - optional BYOAI / craft soft preferences (stored locally)

Eligibility and contact rules remain **hard gates** outside this score.
Funding term F is soft context only when catalog evidence exists — never invents openings.
Weights always renormalize to sum 1.0 and stay within safety clamps.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, fields
from typing import Any, Mapping

SETTINGS_KEY = "match_weights_v1"

# Part P illustrative priors
DEFAULT_WEIGHTS = {
    "topic": 0.25,  # T
    "method": 0.15,  # M
    "experience": 0.20,  # E
    "contribution": 0.15,  # C
    "funding_context": 0.10,  # F — soft; gates stay separate
    "opportunity": 0.15,  # A
}

# Legacy match_intel facet aliases → Part P map for UI continuity
LEGACY_ALIASES = {
    "topic": "topic",
    "publications": "method",  # pubs ≈ methodological/topic evidence in lab work
    "skills": "contribution",
    "experience": "experience",
}

MIN_W = 0.05
MAX_W = 0.45


@dataclass
class MatchWeights:
    topic: float = 0.25
    method: float = 0.15
    experience: float = 0.20
    contribution: float = 0.15
    funding_context: float = 0.10
    opportunity: float = 0.15
    version: int = 1
    updated_at: int = 0
    source: str = "prior"
    adaptations: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def components(self) -> dict[str, float]:
        return {
            "topic": self.topic,
            "method": self.method,
            "experience": self.experience,
            "contribution": self.contribution,
            "funding_context": self.funding_context,
            "opportunity": self.opportunity,
        }

    def normalized(self) -> "MatchWeights":
        comps = self.components()
        clamped = {k: max(MIN_W, min(MAX_W, float(v))) for k, v in comps.items()}
        s = sum(clamped.values()) or 1.0
        clamped = {k: v / s for k, v in clamped.items()}
        return MatchWeights(
            **clamped,
            version=self.version,
            updated_at=self.updated_at or int(time.time()),
            source=self.source,
            adaptations=self.adaptations,
        )


def default_weights() -> MatchWeights:
    return MatchWeights(**DEFAULT_WEIGHTS, updated_at=int(time.time()), source="prior").normalized()


def load_weights(conn=None) -> MatchWeights:
    if conn is None:
        return default_weights()
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (SETTINGS_KEY,)
    ).fetchone()
    if not row:
        return default_weights()
    try:
        data = json.loads(row["value"] if hasattr(row, "keys") else row[0])
        w = MatchWeights(
            topic=float(data.get("topic", DEFAULT_WEIGHTS["topic"])),
            method=float(data.get("method", DEFAULT_WEIGHTS["method"])),
            experience=float(data.get("experience", DEFAULT_WEIGHTS["experience"])),
            contribution=float(data.get("contribution", DEFAULT_WEIGHTS["contribution"])),
            funding_context=float(data.get("funding_context", DEFAULT_WEIGHTS["funding_context"])),
            opportunity=float(data.get("opportunity", DEFAULT_WEIGHTS["opportunity"])),
            version=int(data.get("version", 1)),
            updated_at=int(data.get("updated_at") or 0),
            source=str(data.get("source") or "stored"),
            adaptations=int(data.get("adaptations") or 0),
        )
        return w.normalized()
    except (TypeError, ValueError, json.JSONDecodeError):
        return default_weights()


def save_weights(conn, weights: MatchWeights) -> MatchWeights:
    w = weights.normalized()
    w.updated_at = int(time.time())
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SETTINGS_KEY, json.dumps(w.as_dict())),
    )
    return w


def _count_kinds(profile_facts: list[dict[str, Any]]) -> dict[str, int]:
    out = {"project": 0, "skill": 0, "interest": 0, "coursework": 0}
    for f in profile_facts:
        if not f.get("confirmed"):
            continue
        k = f.get("kind") or ""
        if k in out:
            out[k] += 1
    return out


def adapt_weights_live(
    conn=None,
    *,
    profile_facts: list[dict[str, Any]] | None = None,
    outcome_signals: Mapping[str, float] | None = None,
    persist: bool = True,
) -> MatchWeights:
    """Recompute weights from live evidence + outcomes.

    outcome_signals optional keys (0..1 strength):
      favor_topic, favor_method, favor_experience, favor_contribution,
      favor_funding_context, favor_opportunity
    """
    base = load_weights(conn) if conn is not None else default_weights()
    comps = dict(base.components())
    kinds = _count_kinds(profile_facts or [])

    # Profile-driven nudges: emphasize what the student can evidence.
    if kinds["interest"] + kinds["coursework"] >= 2:
        comps["topic"] *= 1.08
    if kinds["project"] >= 1:
        comps["experience"] *= 1.12
        comps["contribution"] *= 1.06
    else:
        # Thin research experience → don't over-weight E; lean on topic/skills
        comps["experience"] *= 0.85
        comps["topic"] *= 1.05
        comps["contribution"] *= 1.08
    if kinds["skill"] >= 2:
        comps["contribution"] *= 1.10
        comps["method"] *= 1.05
    if kinds["skill"] == 0:
        comps["contribution"] *= 0.9

    # Outcome-driven nudges (shortlist/approve/application feedback)
    signals = dict(outcome_signals or {})
    if conn is not None and not signals:
        signals = _infer_outcome_signals(conn)
    mapping = {
        "favor_topic": "topic",
        "favor_method": "method",
        "favor_experience": "experience",
        "favor_contribution": "contribution",
        "favor_funding_context": "funding_context",
        "favor_opportunity": "opportunity",
    }
    for sig, key in mapping.items():
        strength = float(signals.get(sig) or 0.0)
        if strength:
            # Soft multiplicative update; clamp later via normalized()
            comps[key] *= 1.0 + 0.25 * max(-1.0, min(1.0, strength))

    adapted = MatchWeights(
        **comps,
        version=base.version,
        updated_at=int(time.time()),
        source="live",
        adaptations=base.adaptations + 1,
    ).normalized()
    if persist and conn is not None:
        return save_weights(conn, adapted)
    return adapted


def _infer_outcome_signals(conn) -> dict[str, float]:
    """Derive weak live signals from local workspace state (no cloud telemetry required)."""
    signals = {
        "favor_topic": 0.0,
        "favor_method": 0.0,
        "favor_experience": 0.0,
        "favor_contribution": 0.0,
        "favor_funding_context": 0.0,
        "favor_opportunity": 0.0,
    }
    try:
        shortlisted = conn.execute("SELECT COUNT(*) AS c FROM shortlist_item").fetchone()["c"]
        drafted = conn.execute(
            "SELECT COUNT(*) AS c FROM draft WHERE approved_hash IS NOT NULL AND approved_hash = content_hash"
        ).fetchone()["c"]
        apps = conn.execute(
            "SELECT COUNT(*) AS c FROM application WHERE state NOT IN ('withdrawn', '')"
        ).fetchone()
        app_n = int(apps["c"]) if apps else 0
        # Students who shortlist/draft heavily → trust contribution + opportunity alignment more
        if shortlisted:
            signals["favor_opportunity"] += min(0.6, 0.15 * shortlisted)
            signals["favor_topic"] += min(0.4, 0.1 * shortlisted)
        if drafted:
            signals["favor_contribution"] += min(0.5, 0.2 * drafted)
            signals["favor_experience"] += min(0.4, 0.15 * drafted)
        if app_n:
            signals["favor_opportunity"] += min(0.5, 0.2 * app_n)
            funded = conn.execute(
                """
                SELECT COUNT(*) AS c FROM application a
                JOIN opportunity o ON o.id = a.opportunity_id
                WHERE o.funding IN ('stated-yes', 'yes')
                """
            ).fetchone()
            if funded and funded["c"]:
                signals["favor_funding_context"] += min(0.5, 0.25 * int(funded["c"]))
    except Exception:  # noqa: BLE001 — schema variants must not break scoring
        pass
    return signals


def record_match_feedback(
    conn,
    *,
    facet: str,
    direction: float,
) -> MatchWeights:
    """Explicit live feedback: facet in Part P keys or legacy aliases; direction -1..+1."""
    key = LEGACY_ALIASES.get(facet, facet)
    if key not in DEFAULT_WEIGHTS:
        raise ValueError(f"unknown facet: {facet}")
    sig_key = f"favor_{key}"
    signals = {sig_key: max(-1.0, min(1.0, float(direction)))}
    facts = [
        dict(r)
        for r in conn.execute(
            "SELECT kind, body, confirmed FROM profile_fact WHERE confirmed = 1"
        )
    ]
    return adapt_weights_live(conn, profile_facts=facts, outcome_signals=signals, persist=True)


def weighted_score(components: Mapping[str, float], weights: MatchWeights) -> float:
    """components keys: topic, method, experience, contribution, funding_context, opportunity (0..1)."""
    w = weights.normalized().components()
    total = 0.0
    for k, wt in w.items():
        total += wt * float(components.get(k) or 0.0)
    return max(0.0, min(1.0, total))
