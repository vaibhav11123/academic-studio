"""AcademicDraftBench — evidence faithfulness on synthetic drafts."""

from __future__ import annotations

from typing import Any

from studio.services import academic as svc


CASES = [
    {
        "id": "ok_synth",
        "researcher_id": "demo-ada-chen",
        "evidence": ["GPU systems", "https://example.edu/paper"],
        "expect_ok": True,
    },
    {
        "id": "invented_url",
        "body": "See https://evil.example/fake-paper for details.",
        "evidence": ["coursework"],
        "expect_ok": False,
    },
]


def run_draftbench() -> dict[str, Any]:
    results = []
    for case in CASES:
        if "body" in case:
            out = svc.validate_draft_evidence(case["body"], case.get("evidence") or [])
        else:
            draft = svc.generate_evidence_bound_draft(
                case["researcher_id"],
                evidence_snippets=case.get("evidence") or [],
            )
            out = svc.validate_draft_evidence(
                draft.get("body") or "",
                draft.get("evidence_snippets") or case.get("evidence") or [],
            )
        ok = bool(out.get("ok"))
        results.append(
            {
                "id": case["id"],
                "ok": ok,
                "expected": case["expect_ok"],
                "pass": ok == case["expect_ok"],
                "detail": out.get("detail"),
            }
        )
    passed = sum(1 for r in results if r["pass"])
    return {
        "status": "CONTROLLED TEST PASS" if passed == len(results) else "FAIL",
        "passed": passed,
        "n": len(results),
        "cases": results,
    }
