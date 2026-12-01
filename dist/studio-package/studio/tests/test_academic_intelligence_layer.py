"""P0 academic intelligence layer: contribution, lookalike, reply, follow-ups, strategy."""

from __future__ import annotations

from studio.academic.ingest import upsert_publication, write_research_edges
from studio.academic.prepare_tools import prepare_pack
from studio.academic.types import RelatedEdge, Work
from studio.drafting.fallback import deterministic_compose
from studio.drafting.schemas import EvidenceItem
from studio.drafting.strategy import select_strategy
from studio.intelligence.contribution import suggest_contributions
from studio.intelligence.followups import compose_value_followup, followup_plan, should_suspend_sequence
from studio.intelligence.lookalike import lookalike_researchers
from studio.intelligence.reply_actions import classify_reply
from studio.intelligence.strategies import STRATEGY_CATALOG


def _seed(conn, name: str, title: str, abstract: str):
    cur = conn.execute(
        "INSERT INTO researcher(display_name, origin) VALUES (?, 'test')", (name,)
    )
    rid = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO affiliation(researcher_id, institution, is_current) VALUES (?, ?, 1)",
        (rid, "Example University"),
    )
    upsert_publication(
        conn,
        rid,
        Work(
            title=title,
            year=2024,
            abstract=abstract,
            doi=f"10.example/{rid}",
            source="test",
            url=f"https://example.edu/p/{rid}",
        ),
    )
    return rid


def test_contribution_suggestions_are_evidence_bound(conn):
    rid = _seed(
        conn,
        "Systems PI",
        "Efficient Expert Routing for MoE Models",
        "mixture of experts routing gpu kernels performance",
    )
    facts = [
        {"kind": "project", "body": "Built fused MoE GPU kernels for routing", "confirmed": 1},
        {"kind": "skill", "body": "CUDA and performance benchmarking", "confirmed": 1},
    ]
    out = suggest_contributions(conn, rid, facts, limit=3)
    assert out["ok"]
    assert out["contributions"]
    top = out["contributions"][0]
    assert "MoE" in top["paper_title"] or "Expert" in top["paper_title"]
    assert top["student_fact"]
    assert top["promise_level"] == "inquiry"
    assert "promise" in out["guardrail"].lower() or "not promise" in out["guardrail"].lower()


def test_lookalike_uses_edges_and_semantics(conn):
    a = _seed(
        conn,
        "Ada Routing",
        "Mixture-of-Experts Routing",
        "moe routing expert systems gpu",
    )
    b = _seed(
        conn,
        "Bea Experts",
        "Sparse Expert Models",
        "mixture of experts sparse routing",
    )
    _seed(
        conn,
        " unrelated History",
        "Medieval Archives",
        "manuscripts paleography",
    )
    write_research_edges(
        conn,
        a,
        [
            RelatedEdge(
                from_id=str(a),
                to_id=str(b),
                kind="coauthor",
                related_name="Bea Experts",
                label="Bea Experts",
                source="test",
                weight=0.9,
            )
        ],
    )
    out = lookalike_researchers(conn, a, limit=5)
    assert out["ok"]
    names = [m["display_name"] for m in out["matches"]]
    assert "Bea Experts" in names
    assert names[0] == "Bea Experts" or out["matches"][0]["score"] > 0


def test_reply_classifier_intents():
    docs = classify_reply("Could you send me your transcript and a short research proposal?")
    assert docs.intent == "documents_requested"
    assert any(a.kind == "prepare_documents" for a in docs.actions)

    interview = classify_reply("Would you be available next Tuesday for a Zoom call?")
    assert interview.intent == "interview_requested"

    referral = classify_reply(
        "I'm not taking students, but my colleague works on a similar problem."
    )
    assert referral.intent == "referral"
    assert referral.suspend_followups

    stop = classify_reply("Please do not contact me again.")
    assert stop.intent == "do_not_contact"
    assert should_suspend_sequence(stop.summary) or stop.suspend_followups


def test_followup_is_not_generic_nudge():
    evidence = [
        EvidenceItem(
            id="s1",
            statement="Built a tokenizer for code",
            kind="student_project",
        ),
        EvidenceItem(
            id="f1",
            statement="Attention patterns",
            source="Attention patterns in MoE routing",
            url="https://example.edu/p/1",
            kind="faculty_publication",
        ),
    ]
    draft = compose_value_followup(
        researcher_name="Ada Example",
        recipient="ada@ex.edu",
        approach_id="new_research_relevance",
        evidence=evidence,
    )
    assert "just checking" not in draft["body"].lower()
    assert "Attention" in draft["body"] or "MoE" in draft["body"] or "routing" in draft["body"].lower()
    plan = followup_plan(has_new_project=True, has_new_paper_link=True)
    assert len(plan) >= 4
    assert STRATEGY_CATALOG


def test_strategy_templates_cover_contribution_and_reproduction():
    evidence = [
        EvidenceItem(id="s1", statement="CUDA MoE kernels", kind="student_project"),
        EvidenceItem(
            id="f1",
            statement="expert routing",
            source="efficient expert routing",
            kind="faculty_publication",
        ),
    ]
    for strategy in (
        "technical_contribution",
        "research_extension",
        "publication_led",
        "follow_up",
        "referral",
        "phd_inquiry",
    ):
        d = deterministic_compose(
            researcher_name="Ada Example",
            recipient="a@ex.edu",
            strategy=strategy,
            evidence=evidence,
        )
        assert d["body"]
        assert d["strategy"] == strategy
        assert "interested in your research and would like to explore internship" not in d[
            "body"
        ].lower()


def test_select_strategy_intent_overrides_to_referral():
    from studio.drafting.schemas import EvidenceItem, WritingPreferences

    s = select_strategy(
        [
            EvidenceItem(
                id="1",
                statement="gpu kernels",
                kind="student_skill",
                verified=True,
            )
        ],
        prefs=WritingPreferences(intent="referral"),
    )
    assert s == "referral"


def test_select_strategy_reproduction_emphasis():
    from studio.drafting.schemas import WritingPreferences

    evidence = [
        EvidenceItem(id="s1", statement="pytorch training runs", kind="student_project"),
        EvidenceItem(
            id="f1",
            statement="causal forests",
            source="Causal Forests",
            kind="faculty_publication",
        ),
    ]
    s = select_strategy(
        evidence,
        prefs=WritingPreferences(emphasis="reproduction"),
    )
    assert s == "research_extension"


def test_prepare_pack_includes_intelligence(conn):
    rid = _seed(
        conn,
        "Prep PI",
        "Graph Neural Networks for Molecules",
        "gnn molecules chemistry deep learning",
    )
    conn.execute(
        "INSERT INTO profile_fact(kind, body, confirmed) VALUES ('project', ?, 1)",
        ("Implemented a GNN for molecular property prediction",),
    )
    pack = prepare_pack(conn, rid)
    assert pack["contributions"]["ok"]
    assert "lookalikes" in pack
    assert pack["followup_plan"]
    assert pack["strategies"]


def test_tracker_classify_reply_route(client, conn):
    rid = _seed(conn, "Reply PI", "Topic Modeling", "lda topic models")
    conn.execute(
        "INSERT INTO opportunity(researcher_id, origin) VALUES (?, 'manual')", (rid,)
    )
    oid = conn.execute(
        "SELECT id FROM opportunity WHERE researcher_id=?", (rid,)
    ).fetchone()["id"]
    conn.execute(
        "INSERT INTO application(opportunity_id, channel, state) VALUES (?, 'email', 'sent')",
        (oid,),
    )
    app_id = conn.execute(
        "SELECT id FROM application WHERE opportunity_id=?", (oid,)
    ).fetchone()["id"]
    # client uses its own DB — seed via API path by writing into client data dir is hard;
    # hit JSON API instead
    r = client.get(
        "/api/intelligence/reply",
        params={"text": "Could you send your transcript?"},
    )
    assert r.status_code == 200
    assert r.json()["intent"] == "documents_requested"
    assert app_id  # seeded in fixture db for isolation sanity
