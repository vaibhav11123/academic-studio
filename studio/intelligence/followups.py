"""Value-based follow-up plans — every follow-up must stand alone.

Generic “just checking in” is rejected. Timing is configurable; replies/declines
suspend the sequence (caller responsibility).
"""

from __future__ import annotations

from typing import Any

from studio.drafting.fallback import _clean_student_line, _content_hash, _student_name
from studio.drafting.schemas import EvidenceItem
from studio.intelligence.reply_actions import classify_reply


FOLLOWUP_APPROACHES = (
    {
        "id": "new_research_relevance",
        "label": "New research relevance",
        "provides": "A newly discovered connection to the professor's work",
        "default_day": 9,
    },
    {
        "id": "portfolio_evidence",
        "label": "Portfolio evidence",
        "provides": "A relevant completed project",
        "default_day": 9,
    },
    {
        "id": "technical_insight",
        "label": "Technical insight",
        "provides": "A substantive observation or question",
        "default_day": 10,
    },
    {
        "id": "lower_friction",
        "label": "Lower-friction inquiry",
        "provides": "A simpler question requiring less time",
        "default_day": 16,
    },
    {
        "id": "closing",
        "label": "Closing message",
        "provides": "Respectful conclusion without pressure",
        "default_day": 28,
    },
)


def followup_plan(
    *,
    has_new_project: bool = False,
    has_new_paper_link: bool = False,
    days_since_send: int | None = None,
) -> list[dict[str, Any]]:
    """Ordered follow-up approaches the student can schedule (not auto-sent)."""
    plan = []
    for i, approach in enumerate(FOLLOWUP_APPROACHES):
        item = dict(approach)
        item["step"] = i + 1
        item["enabled"] = True
        if approach["id"] == "portfolio_evidence" and not has_new_project:
            item["note"] = "Only use if you have a completed project to cite."
        if approach["id"] == "new_research_relevance" and not has_new_paper_link:
            item["note"] = "Only use if you found a concrete new paper connection."
        if days_since_send is not None:
            item["due_if_no_reply_after_days"] = approach["default_day"]
        plan.append(item)
    return plan


def compose_value_followup(
    *,
    researcher_name: str,
    recipient: str,
    approach_id: str,
    evidence: list[EvidenceItem],
    original_subject: str = "",
) -> dict[str, Any]:
    """Deterministic follow-up body that adds value; never a bare nudge."""
    first = researcher_name.split()[0] if researcher_name else "Professor"
    greeting = (
        f"Dear Professor {first}"
        if first.lower() not in {"professor", "dr", "dr."}
        else "Dear Professor"
    )
    student = [e for e in evidence if e.kind.startswith("student_")]
    faculty = [e for e in evidence if e.kind.startswith("faculty_")]
    signature = _student_name(evidence)
    student_line = _clean_student_line(
        student[0].statement if student else "", signature
    )
    faculty_line = faculty[0].source or faculty[0].statement if faculty else "your research"
    faculty_url = faculty[0].url if faculty else ""
    sig = f"\n\nBest regards,\n{signature}" if signature else "\n\nBest regards,"

    approach = approach_id or "lower_friction"
    if approach == "new_research_relevance" and faculty:
        subject = f"Follow-up — additional connection to {faculty_line[:50]}"
        body = (
            f"{greeting},\n\n"
            f"I wanted to share a more specific connection I noticed with {faculty_line}"
            f"{(' (' + faculty_url + ')') if faculty_url else ''}. "
            f"My work on {student_line} makes me especially interested in how your group approaches this area. "
            f"If a short conversation would be useful, I would be glad to follow your lead; "
            f"otherwise I will not take more of your time."
            f"{sig}"
        )
    elif approach == "portfolio_evidence" and student:
        subject = f"Follow-up — relevant project update"
        body = (
            f"{greeting},\n\n"
            f"Since my earlier note I completed work on {student_line}, which I believe relates to {faculty_line}. "
            f"I am sharing this only as evidence of preparation — not as a claim of fit. "
            f"Please let me know if this direction is relevant to openings in your group."
            f"{sig}"
        )
    elif approach == "technical_insight" and faculty:
        subject = f"Question on {faculty_line[:55]}"
        body = (
            f"{greeting},\n\n"
            f"While reading {faculty_line}, I had a concrete question about the approach. "
            f"My background in {student_line} is why this stood out. "
            f"If the question is useful I would appreciate any pointer; if not, please ignore this message."
            f"{sig}"
        )
    elif approach == "closing":
        subject = original_subject or f"Closing my inquiry — {faculty_line[:40]}"
        body = (
            f"{greeting},\n\n"
            f"I will close my inquiry regarding {faculty_line} so I do not add noise to your inbox. "
            f"Thank you for your time, and I wish your group continued success."
            f"{sig}"
        )
    else:
        subject = original_subject or f"Brief follow-up — {faculty_line[:50]}"
        body = (
            f"{greeting},\n\n"
            f"I am writing with a shorter question than my earlier note: "
            f"is your group accepting research inquiries this cycle related to {faculty_line}, "
            f"or is there a better contact? A one-line answer is enough."
            f"{sig}"
        )

    return {
        "recipient": recipient,
        "subject": subject[:180],
        "body": body,
        "content_hash": _content_hash(recipient, subject[:180], body),
        "strategy": "follow_up",
        "followup_approach": approach,
        "citations": [
            {
                "applicant": e.statement if e.kind.startswith("student_") else "",
                "source": e.source or e.statement,
                "url": e.url,
                "evidence_id": e.id,
            }
            for e in evidence[:6]
        ],
    }


def should_suspend_sequence(latest_reply_text: str | None) -> bool:
    if not latest_reply_text:
        return False
    c = classify_reply(latest_reply_text)
    return bool(c.suspend_followups)
