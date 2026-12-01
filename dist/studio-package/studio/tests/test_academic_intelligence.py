"""Multi-persona value tests for academic intelligence + workspace product."""

from __future__ import annotations

from studio.academic.ingest import upsert_publication, write_funding_awards
from studio.academic.landscape import reading_roadmap, search_local_landscape
from studio.academic.prepare_tools import prepare_pack, skill_gaps_for_opportunity
from studio.academic.types import FundingAward, Work
from studio.connections.registry import spec_by_id
from studio.match_intel import explain_match
from studio.matching import rebuild_shortlist


def _seed_researcher(conn, name: str = "Ada Example"):
    cur = conn.execute(
        "INSERT INTO researcher(display_name, origin) VALUES (?, 'test')", (name,)
    )
    rid = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO affiliation(researcher_id, institution, is_current) VALUES (?, ?, 1)",
        (rid, "Example University"),
    )
    conn.execute(
        """
        INSERT INTO opportunity(researcher_id, kind, status, funding, eligibility, note)
        VALUES (?, 'phd', 'unknown', 'unknown', 'unknown', 'causal inference econometrics')
        """,
        (rid,),
    )
    oid = int(conn.execute("SELECT id FROM opportunity WHERE researcher_id=?", (rid,)).fetchone()["id"])
    return rid, oid


def test_connections_no_unavailable_release_badges_for_s2_grok():
    assert spec_by_id("semanticscholar").production_status != "unavailable"
    assert spec_by_id("grok").production_status != "unavailable"


def test_no_cv_explorer_landscape(conn):
    rid, _oid = _seed_researcher(conn, "Elena Historian")
    upsert_publication(
        conn,
        rid,
        Work(
            title="Archives and Digital Memory",
            year=2022,
            abstract="humanities archives digital memory",
            doi="10.example/hum.1",
            source="test",
            url="https://example.edu/p/hum",
        ),
    )
    landscape = search_local_landscape(conn, "archives digital memory")
    assert landscape["works"]
    assert any("Archives" in (w.get("title") or "") for w in landscape["works"])
    roadmap = reading_roadmap(conn, "archives")
    assert roadmap
    assert roadmap[0]["provenance"] == "local_catalog"


def test_phd_mode_match_cites_enriched_evidence(conn):
    rid, oid = _seed_researcher(conn)
    upsert_publication(
        conn,
        rid,
        Work(
            title="Causal Forests for Policy Evaluation",
            year=2023,
            abstract="causal inference econometrics policy",
            doi="10.example/econ.2",
            source="openalex",
            venue="Econometrica",
            url="https://example.edu/p/econ",
        ),
    )
    write_funding_awards(
        conn,
        rid,
        [
            FundingAward(
                title="NSF Award Example",
                funder="NSF",
                award_id="TEST-1",
                source="nsf",
                url="https://example.gov/award/1",
            )
        ],
    )
    conn.execute(
        "UPDATE applicant SET mode='phd', degree_level='master', funding_need='need_funded' WHERE id=1"
    )
    for kind, body in [
        ("interest", "causal inference in development economics"),
        ("skill", "R and econometrics"),
        ("project", "Replicated a difference-in-differences study on labor markets"),
        ("coursework", "Graduate econometrics"),
    ]:
        conn.execute(
            "INSERT INTO profile_fact(kind, body, confirmed, source) VALUES (?, ?, 1, 'test')",
            (kind, body),
        )
    rebuild_shortlist(conn)
    row = conn.execute(
        "SELECT rank_explanation FROM shortlist_item WHERE opportunity_id=?", (oid,)
    ).fetchone()
    assert row
    import json

    payload = json.loads(row["rank_explanation"])
    intel = payload["intel"]
    assert intel["overall"] > 0
    joined = " ".join(intel.get("why") or [])
    assert "Causal Forests" in joined or "publication" in joined.lower()
    assert "vacanc" in (intel.get("funding_note") or "").lower() or "Grant" in (
        intel.get("funding_note") or ""
    )


def test_internship_mode_kind_gap(conn):
    rid, oid = _seed_researcher(conn)
    conn.execute("UPDATE opportunity SET kind='phd' WHERE id=?", (oid,))
    upsert_publication(
        conn,
        rid,
        Work(title="GPU Kernels", year=2024, abstract="CUDA kernels", url="https://ex.edu/g", source="test"),
    )
    conn.execute("UPDATE applicant SET mode='internship' WHERE id=1")
    conn.execute(
        "INSERT INTO profile_fact(kind, body, confirmed, source) VALUES ('interest', 'GPU systems', 1, 't')"
    )
    conn.execute(
        "INSERT INTO profile_fact(kind, body, confirmed, source) VALUES ('project', 'Wrote a CUDA kernel', 1, 't')"
    )
    opp = dict(conn.execute("SELECT * FROM opportunity WHERE id=?", (oid,)).fetchone())
    pubs = [dict(p) for p in conn.execute("SELECT * FROM publication WHERE researcher_id=?", (rid,))]
    facts = [dict(f) for f in conn.execute("SELECT kind, body, confirmed FROM profile_fact")]
    intel = explain_match(facts, opp, pubs, applicant_mode="internship")
    assert any("phd" in g.lower() for g in intel.gaps)


def test_prepare_pack_and_skill_gaps(conn):
    rid, oid = _seed_researcher(conn)
    upsert_publication(
        conn,
        rid,
        Work(title="Lab Methods", year=2021, abstract="methods", url="https://ex.edu/m", source="test"),
    )
    conn.execute(
        "INSERT INTO profile_fact(kind, body, confirmed, source) VALUES ('interest', 'methods', 1, 't')"
    )
    pack = prepare_pack(conn, rid, "methods")
    assert pack["interview"]["ok"]
    assert "vacancy_disclaimer" in pack["interview"]
    gaps = skill_gaps_for_opportunity(
        conn,
        oid,
        [dict(f) for f in conn.execute("SELECT kind, body, confirmed FROM profile_fact")],
    )
    assert gaps["ok"]


def test_workspace_nav_and_research_routes(client):
    r = client.get("/directory")
    assert r.status_code == 200
    assert "Discover" in r.text
    r2 = client.get("/research")
    assert r2.status_code == 200
    r3 = client.get("/funding")
    assert r3.status_code == 200
    assert "Grant" in r3.text or "funding" in r3.text.lower() or "Funding" in r3.text
    r4 = client.get("/explore")
    assert r4.status_code in {200, 302, 303}
    r5 = client.get("/connections")
    assert r5.status_code == 200
    assert "Semantic Scholar" in r5.text
    # Research adapters must stay connectable; CX may still gate Gmail/Outlook.
    s2 = r5.text.find("Semantic Scholar")
    assert s2 >= 0
    s2_card = r5.text[max(0, s2 - 280) : s2 + 480]
    assert "Not available in this release" not in s2_card


def test_enrich_requires_consent(conn):
    from studio.academic import enrich_researcher

    rid, _ = _seed_researcher(conn)
    result = enrich_researcher(conn, rid, consent=False)
    assert result.ok is False
    assert any(e.code == "consent_required" for e in result.errors)
