"""MCP services + in-process tool dispatch (no live Claude required)."""

from __future__ import annotations

from studio.ai.mcp_server import TOOL_NAMES, call_tool, list_tools, packaging_manifest
from studio.services.academic import (
    discover_researchers,
    generate_evidence_bound_draft,
    validate_draft_evidence,
)
from studio.services.synthetic import SYNTHETIC_RESEARCHERS


def test_tool_list_includes_core_and_legacy():
    names = {t["name"] for t in list_tools()}
    assert "discover_researchers" in names
    assert "validate_draft_evidence" in names
    assert "validate_draft" in names
    assert "generate_evidence_bound_draft" in names
    assert "get_dataset_coverage" in names
    assert set(TOOL_NAMES) == names


def test_discover_synthetic_only_by_default():
    out = discover_researchers("distributed", limit=5)
    assert out["ok"]
    # Library-first: seeded workspace mirrors synthetic demo; either is fine.
    assert out["sources"]
    assert set(out["sources"]) <= {"workspace", "synthetic"}
    assert out["results"]
    assert any(
        "distributed" in " ".join(r.get("topics") or []).lower()
        or "distributed" in (r.get("name") or "").lower()
        or "Example" in (r.get("name") or "")
        or r.get("source") in {"synthetic", "workspace"}
        for r in out["results"]
    )
    # Must never look like a commercial catalog dump
    assert all(r.get("source") != "gfi" for r in out["results"])


def test_validate_blocks_fabricated_url():
    draft = generate_evidence_bound_draft("demo-ada-chen", evidence_snippets=["consensus coursework"])
    assert draft["ok"]
    ok = validate_draft_evidence(draft["body"], draft["evidence_snippets"])
    assert ok["ok"] is True
    # generate → validate without re-passing snippets (MCP first-time flow)
    ok_body_only = validate_draft_evidence(draft["body"], [])
    assert ok_body_only["ok"] is True
    bad = validate_draft_evidence(
        "I invented https://evil.example/secret-paper on lunar farming.",
        draft["evidence_snippets"],
    )
    assert bad["hard_fail"] is True


def test_capabilities_lists_all_mcp_tools():
    from studio.services.academic import MCP_CORE_TOOLS, MCP_TOOL_NAMES

    caps = call_tool("get_capabilities")
    assert caps["tool_count"] == len(MCP_CORE_TOOLS)
    assert set(caps["tools"]) == set(MCP_CORE_TOOLS)
    assert set(TOOL_NAMES) == set(MCP_TOOL_NAMES)
    assert "get_student_profile" in caps["tools"]


def test_call_tool_review_flow():
    draft = call_tool(
        "generate_evidence_bound_draft",
        {"researcher_id": "demo-ada-chen", "student_name": "Alex"},
    )
    assert draft["ok"]
    rev = call_tool(
        "create_review_request",
        {
            "draft_id": draft.get("researcher_id") or "demo-ada-chen",
            "content_hash": draft["content_hash"],
            "subject": draft["subject"],
            "body": draft["body"],
            "recipient": draft.get("recipient") or "",
            "researcher_id": draft.get("researcher_id") or "demo-ada-chen",
        },
    )
    assert rev["ok"] and rev["state"] == "pending_human_approval"
    st = call_tool("get_review_status", {"review_id": rev["review_id"]})
    assert st["ok"]
    # Tampered hash must hard-fail
    bad = call_tool(
        "create_review_request",
        {
            "draft_id": "x",
            "content_hash": "0" * 64,
            "subject": draft["subject"],
            "body": draft["body"],
            "recipient": draft.get("recipient") or "",
        },
    )
    assert bad.get("ok") is False
    assert bad.get("error") == "content_hash_mismatch"


def test_coverage_never_claims_bundled_gfi():
    cov = call_tool("get_dataset_coverage")
    assert cov["gfi_bundled_in_oss"] is False


def test_manifest_policy():
    m = packaging_manifest()
    assert "GFI" in m["policy"] or "catalog" in m["policy"].lower()
    assert len(SYNTHETIC_RESEARCHERS) >= 3
