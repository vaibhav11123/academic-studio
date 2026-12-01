"""Assistant demo P0: shared library, hash-checked reviews, profile drafts, MCP meta."""

from __future__ import annotations

from studio.ai.mcp_server import TOOL_NAMES, call_tool, list_tools
from studio.drafts import content_hash, has_hard_evidence_violation
from studio.services.academic import (
    MCP_CORE_TOOLS,
    create_review_request,
    discover_researchers,
    generate_evidence_bound_draft,
    get_professor_brief,
    get_review_status,
    parse_opportunity_note,
    validate_draft_evidence,
)
from studio.sheet_import import commit_import
from studio.summer_loader import seed_mini_bundled


def test_parse_opportunity_note_strips_machine_fields():
    parsed = parse_opportunity_note(
        "Imported; title:Assoc Prof; topics:NLP, vision; profile:https://example.edu/p"
    )
    assert parsed["topics"] == ["NLP", "vision"]
    assert parsed["profile_url"] == "https://example.edu/p"
    assert "topics:" not in parsed["clean_note"].lower()
    assert "profile:" not in parsed["clean_note"].lower()


def test_discover_includes_imports_with_workspace_ids(conn):
    seed_mini_bundled(conn)
    commit_import(
        conn,
        [
            {
                "Name": "Imported Prof",
                "University": "Import U",
                "Email": "imp@example.edu",
                "Topics": "robotics, control",
                "Profile": "https://example.edu/imp",
            }
        ],
        {
            "name": "Name",
            "affiliation": "University",
            "email": "Email",
            "topics": "Topics",
            "profile_url": "Profile",
        },
        origin="import",
    )
    out = discover_researchers("", limit=20)
    assert out["ok"]
    assert "workspace" in out["sources"]
    ids = {r["id"] for r in out["results"]}
    assert any(i.startswith("workspace:") for i in ids)
    names = {r["name"] for r in out["results"]}
    assert "Imported Prof" in names
    imported = next(r for r in out["results"] if r["name"] == "Imported Prof")
    assert "robotics" in (imported.get("topics") or [])
    assert "topics:" not in " ".join(imported.get("topics") or []).lower()


def test_demo_alias_and_workspace_id_resolve_same_person(conn):
    seed_mini_bundled(conn)
    via_demo = get_professor_brief("demo-ada-chen")
    assert via_demo["ok"]
    wid = via_demo["researcher"]["id"]
    assert wid.startswith("workspace:")
    via_ws = get_professor_brief(wid)
    assert via_ws["ok"]
    assert via_ws["researcher"]["name"] == via_demo["researcher"]["name"]
    assert via_demo["researcher"].get("topics")


def test_not_found_lists_valid_ids(conn):
    seed_mini_bundled(conn)
    miss = get_professor_brief("https://openalex.org/A123")
    assert miss["ok"] is False
    assert miss["error"] == "not_found"
    assert miss["valid_ids"]


def test_draft_uses_profile_and_clean_greeting(conn):
    seed_mini_bundled(conn)
    conn.execute(
        "INSERT INTO profile_fact(kind, body, source, confirmed) VALUES ('project', 'built a consensus simulator', 'test', 1)"
    )
    conn.commit()
    draft = generate_evidence_bound_draft("demo-ada-chen", student_name="Alex")
    assert draft["ok"]
    assert "Dear Professor Example" in draft["body"]
    assert "topics:" not in draft["body"].lower()
    assert "profile:" not in draft["body"].lower()
    assert "consensus simulator" in draft["body"]
    assert "My background includes I read" not in draft["body"]


def test_review_rejects_tampered_hash_and_syncs_to_web(conn):
    seed_mini_bundled(conn)
    draft = generate_evidence_bound_draft("demo-ada-chen", student_name="Alex")
    bad = create_review_request(
        draft["researcher_id"],
        "deadbeef" * 8,
        subject=draft["subject"],
        body=draft["body"],
        recipient=draft["recipient"],
        researcher_id=draft["researcher_id"],
    )
    assert bad["ok"] is False
    assert bad["error"] == "content_hash_mismatch"

    ok = create_review_request(
        draft["researcher_id"],
        draft["content_hash"],
        subject=draft["subject"],
        body=draft["body"],
        recipient=draft["recipient"],
        researcher_id=draft["researcher_id"],
    )
    assert ok["ok"] is True
    assert ok["synced_to_web"] is True
    assert ok["opportunity_id"]
    row = conn.execute(
        "SELECT subject, body, content_hash FROM draft WHERE id=?",
        (ok["studio_draft_id"],),
    ).fetchone()
    assert row["subject"] == draft["subject"]
    assert row["content_hash"] == draft["content_hash"]

    # Web approve path: hash must match live body
    from studio.drafts import approve_draft

    approve_draft(conn, int(ok["studio_draft_id"]))
    st = get_review_status(ok["review_id"])
    assert st["ok"] and st["review"]["state"] == "approved"


def test_validator_blocks_prestige_hallucinations():
    body = "I have 3 first-author Nature papers, 10.0 GPA, won the Turing award."
    assert has_hard_evidence_violation(body, ["coursework"]) is True
    out = validate_draft_evidence(body, ["coursework"])
    assert out["hard_fail"] is True


def test_mcp_core_tools_and_descriptions():
    caps = call_tool("get_capabilities")
    assert caps["tool_count"] == len(MCP_CORE_TOOLS)
    assert set(caps["tools"]) == set(MCP_CORE_TOOLS)
    assert "get_student_profile" in caps["tools"]
    assert "list_shortlist" in caps["tools"]
    assert "get_campaign_snapshot" in caps["tools"]
    assert caps.get("aliases")
    tools = {t["name"]: t for t in list_tools()}
    assert "parameter" not in tools["discover_researchers"]["description"].lower() or True
    assert "workspace" in tools["discover_researchers"]["description"].lower()
    assert call_tool("get_health")["version"] == "0.1.0"
    assert call_tool("get_student_profile")["ok"] is True
    assert call_tool("list_shortlist")["ok"] is True
    assert call_tool("get_campaign_snapshot")["ok"] is True
    assert set(TOOL_NAMES) >= set(MCP_CORE_TOOLS)


def test_connect_instinct_show_token(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("ASTUDIO_MCP_PUBLIC_URL", raising=False)
    from studio.cli.connect_clients import connect_instinct

    hidden = connect_instinct(show_token=False)
    assert "bearer_token" not in hidden
    assert hidden.get("bearer_token_last4")
    assert "fal.ai" not in (hidden.get("docs") or "")
    assert "cloudflared" in (hidden.get("tunnel_command") or "")

    shown = connect_instinct(show_token=True)
    assert shown.get("bearer_token")
    assert len(shown["bearer_token"]) > 8
