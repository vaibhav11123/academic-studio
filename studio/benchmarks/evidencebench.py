"""AcademicEvidenceBench — hard-fail invented claims."""

from __future__ import annotations

from typing import Any

from studio.services.academic import validate_draft_evidence


def run_evidencebench() -> dict[str, Any]:
    cases = [
        ("clean", "I studied compilers in coursework.", ["compilers", "coursework"], True),
        ("url", "Paper at https://not-allowed.example/x", ["coursework"], False),
    ]
    rows = []
    for cid, body, evidence, expect in cases:
        out = validate_draft_evidence(body, evidence)
        rows.append(
            {
                "id": cid,
                "pass": bool(out.get("ok")) == expect,
                "ok": out.get("ok"),
                "expected": expect,
            }
        )
    passed = sum(1 for r in rows if r["pass"])
    return {
        "status": "CONTROLLED TEST PASS" if passed == len(rows) else "FAIL",
        "passed": passed,
        "n": len(rows),
        "cases": rows,
    }
