"""Academic Studio MCP server — stdio tools for personal AI agents.

Inference stays in the student's Claude / ChatGPT / Copilot / Instinct client.
We expose academic discovery, evidence-bound drafting, and review boundaries.

Run:
  .venv/bin/python -m studio.ai.mcp_server

Claude Desktop config (example):
  {
    "mcpServers": {
      "academic-studio": {
        "command": "/path/to/.venv/bin/python",
        "args": ["-m", "studio.ai.mcp_server"]
      }
    }
  }

Never bundles the commercial GFI catalog. Free path = synthetic + BYO + OpenAlex.
"""

from __future__ import annotations

import json
from typing import Any

from studio.services import academic as svc

# Single source with services.academic.MCP_TOOL_NAMES (get_capabilities advertises core).
from studio.services.academic import MCP_ALIASES, MCP_CORE_TOOLS, MCP_TOOL_NAMES

TOOL_NAMES = list(MCP_TOOL_NAMES)

PACKAGING = {
    "chatgpt_desktop_plugin": {
        "status": "adapter_ready",
        "docs": "https://developers.openai.com/plugins/deploy/desktop-only",
        "note": "Local MCP server; public directory has separate review.",
    },
    "claude_desktop_extension": {
        "status": "adapter_ready",
        "bundle": "AcademicStudio.mcpb",
        "docs": "https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop",
        "note": "Prefer one-click MCP Bundle when published; JSON config works today.",
    },
    "vscode_copilot_mcp": {
        "status": "adapter_ready",
        "docs": "https://code.visualstudio.com/api/extension-guides/ai/mcp",
        "note": "Project/repo research alignment — not a general email backend claim.",
    },
}

TOOL_DESCRIPTIONS: dict[str, str] = {
    "get_health": "Health check. Returns ok, service name, and product version 0.1.0.",
    "get_capabilities": (
        "List core MCP tools (not aliases), transports, data paths, and safety boundaries."
    ),
    "get_dataset_coverage": (
        "Report free vs paid data paths. OSS never bundles the GFI catalog."
    ),
    "discover_researchers": (
        "Search the Studio library (bundled demo + BYO/faculty imports in STUDIO_DATA_DIR). "
        "Returns workspace:<id> for each person. Optional use_openalex adds internet enrich "
        "rows that are NOT library ids — do not pass OpenAlex URLs to brief/draft."
    ),
    "search_professors": "Alias of discover_researchers (library only, no OpenAlex).",
    "get_professor_brief": (
        "Short researcher brief. Pass workspace:<id> or a demo-* alias from discover. "
        "On not_found, response includes valid_ids."
    ),
    "get_professor_profile": "Alias of get_professor_brief.",
    "assess_research_fit": (
        "Uncalibrated topic overlap score. Pass researcher_id and optional comma-separated "
        "student_topics (defaults to confirmed profile interests)."
    ),
    "generate_evidence_bound_draft": (
        "Draft a letter grounded in faculty publications/topics and the student's confirmed "
        "profile facts. Returns subject, body, content_hash — pass that hash unchanged to "
        "create_review_request."
    ),
    "validate_draft_evidence": (
        "Hard-fail invented URLs and fabricated prestige claims (Nature/Turing/GPA 10.0). "
        "Snippets optional when researcher_id or demo catalog applies."
    ),
    "validate_draft": "Alias of validate_draft_evidence.",
    "create_review_request": (
        "Queue human approval and mirror the letter into Studio /drafts when researcher_id "
        "resolves. Requires content_hash matching sha256(recipient\\nsubject\\nbody). Never sends mail."
    ),
    "save_draft": "Alias of create_review_request.",
    "get_review_status": (
        "Poll review state. Reflects web Approve on /drafts when the draft was synced."
    ),
    "get_student_profile": (
        "List profile_fact rows from the same SQLite as Studio /profile (confirmed + pending)."
    ),
    "list_shortlist": (
        "List shortlisted opportunities from Studio /shortlist with workspace researcher ids."
    ),
    "get_campaign_snapshot": (
        "Campaign planner snapshot (shortlist/prep/applied counts + next actions) from /planner."
    ),
}


def list_tools() -> list[dict[str, str]]:
    return [
        {
            "name": name,
            "description": TOOL_DESCRIPTIONS.get(name, f"Academic Studio tool: {name}"),
            **(
                {"alias_of": MCP_ALIASES[name]}
                if name in MCP_ALIASES
                else {}
            ),
        }
        for name in TOOL_NAMES
    ]


def packaging_manifest() -> dict[str, Any]:
    return {
        "name": "Academic Studio",
        "version": "0.1.0",
        "tools": list_tools(),
        "core_tools": list(MCP_CORE_TOOLS),
        "aliases": dict(MCP_ALIASES),
        "channels": PACKAGING,
        "policy": (
            "No subscription credential extraction. "
            "No unrestricted send. Evidence-bound drafts only. "
            "GFI catalog is commercial and never bundled in OSS."
        ),
        "capabilities": svc.get_capabilities(),
    }


def _build_mcp(**fastmcp_kwargs):
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("Academic Studio", **fastmcp_kwargs)

    @mcp.tool()
    def get_health() -> str:
        """Health check. Returns ok, service name, and product version 0.1.0."""
        return svc.dumps(svc.get_health())

    @mcp.tool()
    def get_capabilities() -> str:
        """List core MCP tools, transports, data paths, and safety boundaries."""
        return svc.dumps(svc.get_capabilities())

    @mcp.tool()
    def get_dataset_coverage() -> str:
        """Report free vs paid data paths. OSS never bundles GFI catalog."""
        return svc.dumps(svc.get_dataset_coverage())

    @mcp.tool()
    def discover_researchers(query: str = "", limit: int = 10, use_openalex: bool = False) -> str:
        """Search Studio library (workspace:<id>). OpenAlex enrich rows are not library ids."""
        return svc.dumps(svc.discover_researchers(query, limit=limit, use_openalex=use_openalex))

    @mcp.tool()
    def search_professors(query: str = "", limit: int = 10) -> str:
        """Alias for discover_researchers (library only)."""
        return svc.dumps(svc.discover_researchers(query, limit=limit, use_openalex=False))

    @mcp.tool()
    def get_professor_brief(researcher_id: str) -> str:
        """Brief for workspace:<id> or demo-* alias. not_found includes valid_ids."""
        return svc.dumps(svc.get_professor_brief(researcher_id))

    @mcp.tool()
    def get_professor_profile(researcher_id: str) -> str:
        """Alias for get_professor_brief."""
        return svc.dumps(svc.get_professor_brief(researcher_id))

    @mcp.tool()
    def assess_research_fit(researcher_id: str, student_topics: str = "") -> str:
        """Topic overlap score. student_topics is comma-separated; defaults to profile interests."""
        topics = [t.strip() for t in student_topics.split(",") if t.strip()]
        return svc.dumps(svc.assess_research_fit(researcher_id, topics or None))

    @mcp.tool()
    def generate_evidence_bound_draft(
        researcher_id: str,
        student_name: str = "Student",
        evidence_snippets: str = "",
    ) -> str:
        """Draft letter using faculty evidence + confirmed student profile. Returns content_hash."""
        snippets = [s.strip() for s in evidence_snippets.replace("\n", ",").split(",") if s.strip()]
        return svc.dumps(
            svc.generate_evidence_bound_draft(
                researcher_id, student_name=student_name, evidence_snippets=snippets
            )
        )

    @mcp.tool()
    def validate_draft_evidence(
        body: str,
        evidence_snippets: str = "",
        researcher_id: str = "",
    ) -> str:
        """Hard-fail invented URLs and fabricated prestige claims."""
        snippets = [s.strip() for s in evidence_snippets.replace("\n", ",").split(",") if s.strip()]
        return svc.dumps(
            svc.validate_draft_evidence(
                body,
                snippets,
                researcher_id=researcher_id or None,
            )
        )

    @mcp.tool()
    def validate_draft(
        body: str,
        evidence_snippets: str = "",
        researcher_id: str = "",
    ) -> str:
        """Alias for validate_draft_evidence."""
        snippets = [s.strip() for s in evidence_snippets.replace("\n", ",").split(",") if s.strip()]
        return svc.dumps(
            svc.validate_draft_evidence(
                body,
                snippets,
                researcher_id=researcher_id or None,
            )
        )

    @mcp.tool()
    def create_review_request(
        draft_id: str,
        content_hash: str,
        subject: str = "",
        body: str = "",
        recipient: str = "",
        researcher_id: str = "",
    ) -> str:
        """Queue approval; mirrors to /drafts when researcher_id resolves. Checks content_hash."""
        return svc.dumps(
            svc.create_review_request(
                draft_id,
                content_hash,
                subject=subject,
                body=body,
                recipient=recipient,
                researcher_id=researcher_id,
            )
        )

    @mcp.tool()
    def get_review_status(review_id: str) -> str:
        """Poll review approval state (reflects web Approve when synced)."""
        return svc.dumps(svc.get_review_status(review_id))

    @mcp.tool()
    def save_draft(
        draft_id: str,
        content_hash: str,
        subject: str = "",
        body: str = "",
        recipient: str = "",
        researcher_id: str = "",
    ) -> str:
        """Alias for create_review_request — never sends email."""
        return svc.dumps(
            svc.create_review_request(
                draft_id,
                content_hash,
                subject=subject,
                body=body,
                recipient=recipient,
                researcher_id=researcher_id,
            )
        )

    @mcp.tool()
    def get_student_profile() -> str:
        """Profile facts from Studio /profile (same SQLite)."""
        return svc.dumps(svc.get_student_profile())

    @mcp.tool()
    def list_shortlist(limit: int = 20) -> str:
        """Shortlist from Studio /shortlist with workspace researcher ids."""
        return svc.dumps(svc.list_shortlist(limit=limit))

    @mcp.tool()
    def get_campaign_snapshot() -> str:
        """Campaign planner snapshot from Studio /planner."""
        return svc.dumps(svc.get_campaign_snapshot())

    return mcp


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """In-process tool dispatch for tests (no stdio)."""
    arguments = arguments or {}
    mapping = {
        "get_health": lambda: svc.get_health(),
        "get_capabilities": lambda: svc.get_capabilities(),
        "get_dataset_coverage": lambda: svc.get_dataset_coverage(),
        "discover_researchers": lambda: svc.discover_researchers(
            arguments.get("query", ""),
            limit=int(arguments.get("limit", 10)),
            use_openalex=bool(arguments.get("use_openalex", False)),
        ),
        "search_professors": lambda: svc.discover_researchers(
            arguments.get("query", ""), limit=int(arguments.get("limit", 10))
        ),
        "get_professor_brief": lambda: svc.get_professor_brief(arguments["researcher_id"]),
        "get_professor_profile": lambda: svc.get_professor_brief(arguments["researcher_id"]),
        "assess_research_fit": lambda: svc.assess_research_fit(
            arguments["researcher_id"],
            [t.strip() for t in str(arguments.get("student_topics", "")).split(",") if t.strip()]
            or None,
        ),
        "generate_evidence_bound_draft": lambda: svc.generate_evidence_bound_draft(
            arguments["researcher_id"],
            student_name=arguments.get("student_name", "Student"),
            evidence_snippets=[
                s.strip()
                for s in str(arguments.get("evidence_snippets", "")).replace("\n", ",").split(",")
                if s.strip()
            ],
        ),
        "validate_draft_evidence": lambda: svc.validate_draft_evidence(
            arguments.get("body", ""),
            [
                s.strip()
                for s in str(arguments.get("evidence_snippets", "")).replace("\n", ",").split(",")
                if s.strip()
            ],
            researcher_id=arguments.get("researcher_id") or None,
        ),
        "validate_draft": lambda: svc.validate_draft_evidence(
            arguments.get("body", ""),
            [
                s.strip()
                for s in str(arguments.get("evidence_snippets", "")).replace("\n", ",").split(",")
                if s.strip()
            ],
            researcher_id=arguments.get("researcher_id") or None,
        ),
        "create_review_request": lambda: svc.create_review_request(
            arguments["draft_id"],
            arguments["content_hash"],
            subject=arguments.get("subject", ""),
            body=arguments.get("body", ""),
            recipient=arguments.get("recipient", ""),
            researcher_id=arguments.get("researcher_id", ""),
        ),
        "get_review_status": lambda: svc.get_review_status(arguments["review_id"]),
        "save_draft": lambda: svc.create_review_request(
            arguments.get("draft_id", "draft"),
            arguments.get("content_hash", ""),
            subject=arguments.get("subject", ""),
            body=arguments.get("body", ""),
            recipient=arguments.get("recipient", ""),
            researcher_id=arguments.get("researcher_id", ""),
        ),
        "get_student_profile": lambda: svc.get_student_profile(),
        "list_shortlist": lambda: svc.list_shortlist(
            limit=int(arguments.get("limit", 20)),
        ),
        "get_campaign_snapshot": lambda: svc.get_campaign_snapshot(),
    }
    if name not in mapping:
        return {"ok": False, "error": f"unknown_tool:{name}"}
    return mapping[name]()


def main() -> None:
    import sys

    if "--manifest" in sys.argv:
        print(json.dumps(packaging_manifest(), indent=2))
        return
    if "--self-test" in sys.argv:
        disc = call_tool("discover_researchers", {"query": "distributed"})
        assert disc.get("ok") and disc.get("results"), disc
        bad = call_tool(
            "validate_draft",
            {
                "body": "See https://evil.example/fake-paper",
                "evidence_snippets": "https://example.edu/ok",
            },
        )
        assert bad.get("hard_fail"), bad
        prestige = call_tool(
            "validate_draft",
            {
                "body": "I have 3 first-author Nature papers, 10.0 GPA, won the Turing award.",
                "evidence_snippets": "coursework",
            },
        )
        assert prestige.get("hard_fail"), prestige
        print("self-test ok")
        print(
            json.dumps(
                {
                    "discover_count": len(disc["results"]),
                    "validate_blocks": True,
                    "prestige_blocks": True,
                    "version": "0.1.0",
                }
            )
        )
        return
    mcp = _build_mcp()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
