"""Part P live-dynamic matching weights."""

from __future__ import annotations

from studio.match_intel import explain_match
from studio.matching_weights import (
    adapt_weights_live,
    default_weights,
    load_weights,
    record_match_feedback,
    weighted_score,
)


def test_weights_sum_to_one_and_clamp():
    w = default_weights()
    s = sum(w.components().values())
    assert abs(s - 1.0) < 1e-6
    for v in w.components().values():
        assert 0.05 <= v <= 0.45


def test_profile_density_changes_weights_live():
    thin = adapt_weights_live(
        None,
        profile_facts=[{"kind": "interest", "body": "ml", "confirmed": True}],
        persist=False,
    )
    rich = adapt_weights_live(
        None,
        profile_facts=[
            {"kind": "interest", "body": "ml systems", "confirmed": True},
            {"kind": "interest", "body": "compilers", "confirmed": True},
            {"kind": "project", "body": "GPU kernel bench", "confirmed": True},
            {"kind": "skill", "body": "CUDA", "confirmed": True},
            {"kind": "skill", "body": "PyTorch", "confirmed": True},
        ],
        persist=False,
    )
    assert rich.experience > thin.experience
    assert rich.adaptations >= 1
    assert rich.source == "live"


def test_outcome_feedback_persists(conn):
    before = adapt_weights_live(conn, profile_facts=[], persist=True)
    after = record_match_feedback(conn, facet="contribution", direction=1.0)
    assert after.contribution >= before.contribution - 1e-9
    loaded = load_weights(conn)
    assert loaded.adaptations >= after.adaptations - 1
    assert abs(sum(loaded.components().values()) - 1.0) < 1e-6


def test_explain_match_exposes_live_weights(conn):
    conn.execute(
        "INSERT INTO profile_fact(kind, body, source, confirmed) VALUES ('project', 'Fused MoE kernels', 'typed', 1)"
    )
    conn.execute(
        "INSERT INTO profile_fact(kind, body, source, confirmed) VALUES ('skill', 'CUDA', 'typed', 1)"
    )
    conn.execute(
        "INSERT INTO profile_fact(kind, body, source, confirmed) VALUES ('interest', 'GPU scheduling', 'typed', 1)"
    )
    opp = dict(conn.execute("SELECT * FROM opportunity LIMIT 1").fetchone())
    pubs = [
        dict(p)
        for p in conn.execute(
            "SELECT title, year, url, abstract FROM publication WHERE researcher_id=?",
            (opp["researcher_id"],),
        )
    ]
    facts = [
        dict(r)
        for r in conn.execute(
            "SELECT kind, body, confirmed FROM profile_fact WHERE confirmed=1"
        )
    ]
    intel = explain_match(facts, opp, pubs, conn=conn, adapt=True)
    assert intel.weights
    assert "topic" in intel.weights
    assert intel.weights.get("source") in {"live", "stored", "prior"}
    assert "Live weights" in " ".join(intel.why)


def test_weighted_score_respects_weight_shift():
    comps = {
        "topic": 1.0,
        "method": 0.0,
        "experience": 0.0,
        "contribution": 0.0,
        "funding_context": 0.0,
        "opportunity": 0.0,
    }
    high_t = adapt_weights_live(
        None,
        profile_facts=[
            {"kind": "interest", "body": "a", "confirmed": True},
            {"kind": "interest", "body": "b", "confirmed": True},
            {"kind": "coursework", "body": "c", "confirmed": True},
        ],
        outcome_signals={"favor_topic": 1.0},
        persist=False,
    )
    low_t = adapt_weights_live(
        None,
        profile_facts=[{"kind": "project", "body": "p", "confirmed": True}],
        outcome_signals={"favor_topic": -1.0, "favor_experience": 1.0},
        persist=False,
    )
    assert weighted_score(comps, high_t) >= weighted_score(comps, low_t)
