"""Reply intelligence — classify pasted faculty replies and extract next actions.

Does not auto-change application state. Student confirms every suggested action.
Works offline on pasted text (Gmail readonly sync remains opt-in / future).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ReplyAction:
    kind: str  # prepare_documents | schedule_interview | explore_referral | set_reminder | answer_questions | stop_outreach | clarify
    label: str
    detail: str
    urgency: str = "normal"  # low | normal | high
    extracted: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReplyClassification:
    intent: str
    confidence: float
    summary: str
    suggested_state: str | None
    actions: list[ReplyAction] = field(default_factory=list)
    suspend_followups: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "confidence": self.confidence,
            "summary": self.summary,
            "suggested_state": self.suggested_state,
            "suspend_followups": self.suspend_followups,
            "actions": [asdict(a) for a in self.actions],
        }


_DOC_RE = re.compile(
    r"\b(transcript|cv|resume|proposal|statement|writing sample|recommendation|portfolio|documents?)\b",
    re.I,
)
_INTERVIEW_RE = re.compile(
    r"\b(interview|meet|call|zoom|teams|availability|available|schedule|chat)\b",
    re.I,
)
_REFERRAL_RE = re.compile(
    r"\b(colleague|refer|another professor|my student|lab mate|suggest you contact|not taking)\b",
    re.I,
)
_FUTURE_RE = re.compile(
    r"\b(next (cycle|year|semester|term)|future|later|funding may|when funding|keep in touch)\b",
    re.I,
)
_DECLINE_RE = re.compile(
    r"\b(not accepting|no openings?|cannot take|unable to|unfortunately|decline|not a fit)\b",
    re.I,
)
_STOP_RE = re.compile(
    r"\b(do not contact|unsubscribe|remove me|stop emailing|please stop)\b",
    re.I,
)
_QUESTION_RE = re.compile(r"\?")
_DATE_RE = re.compile(
    r"\b((?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\b|\d{1,2}/\d{1,2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)",
    re.I,
)
_EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)


def classify_reply(text: str) -> ReplyClassification:
    body = (text or "").strip()
    if not body:
        return ReplyClassification(
            intent="empty",
            confidence=0.0,
            summary="Paste the faculty reply to extract next steps.",
            suggested_state=None,
        )

    actions: list[ReplyAction] = []
    low = body.lower()
    scores: dict[str, float] = {}

    if _STOP_RE.search(body):
        return ReplyClassification(
            intent="do_not_contact",
            confidence=0.95,
            summary="Recipient asked not to be contacted further.",
            suggested_state="stopped",
            suspend_followups=True,
            actions=[
                ReplyAction(
                    kind="stop_outreach",
                    label="Stop outreach sequence",
                    detail="Mark this relationship stopped and suppress further mail.",
                    urgency="high",
                )
            ],
        )

    if _DECLINE_RE.search(body):
        scores["decline"] = 0.85
    if _INTERVIEW_RE.search(body):
        scores["interview"] = scores.get("interview", 0) + 0.7
    if _DOC_RE.search(body):
        scores["documents"] = scores.get("documents", 0) + 0.65
    if _REFERRAL_RE.search(body):
        scores["referral"] = scores.get("referral", 0) + 0.7
    if _FUTURE_RE.search(body):
        scores["future"] = scores.get("future", 0) + 0.6
    if _QUESTION_RE.search(body) and "documents" not in scores:
        scores["questions"] = scores.get("questions", 0) + 0.45

    if not scores:
        scores["informational"] = 0.4

    intent = max(scores, key=scores.get)
    confidence = min(0.95, scores[intent])

    if intent == "decline":
        actions.append(
            ReplyAction(
                kind="stop_outreach",
                label="Record decline",
                detail="Update application state; optional polite close — no further follow-ups.",
                urgency="normal",
            )
        )
        return ReplyClassification(
            intent="decline",
            confidence=confidence,
            summary="Faculty declined or has no opening now.",
            suggested_state="rejected",
            suspend_followups=True,
            actions=actions,
        )

    if intent == "interview":
        when = _DATE_RE.findall(body)
        actions.append(
            ReplyAction(
                kind="schedule_interview",
                label="Check availability",
                detail="Confirm a meeting time and prepare an interview briefing.",
                urgency="high",
                extracted={"date_hints": when[:5]},
            )
        )
        return ReplyClassification(
            intent="interview_requested",
            confidence=confidence,
            summary="Faculty suggested a meeting or interview.",
            suggested_state="interview",
            suspend_followups=True,
            actions=actions,
        )

    if intent == "documents":
        docs = sorted({m.group(0).lower() for m in _DOC_RE.finditer(body)})
        actions.append(
            ReplyAction(
                kind="prepare_documents",
                label="Prepare documents",
                detail="Assemble the materials they asked for before replying.",
                urgency="high",
                extracted={"documents": docs},
            )
        )
        return ReplyClassification(
            intent="documents_requested",
            confidence=confidence,
            summary="Faculty asked for documents or materials.",
            suggested_state="replied",
            suspend_followups=True,
            actions=actions,
        )

    if intent == "referral":
        emails = _EMAIL_RE.findall(body)
        actions.append(
            ReplyAction(
                kind="explore_referral",
                label="Explore referred researcher",
                detail="Open lookalike/discovery for the colleague they named.",
                urgency="normal",
                extracted={"emails": emails},
            )
        )
        return ReplyClassification(
            intent="referral",
            confidence=confidence,
            summary="Faculty pointed to another researcher or is not taking students.",
            suggested_state="replied",
            suspend_followups=True,
            actions=actions,
        )

    if intent == "future":
        actions.append(
            ReplyAction(
                kind="set_reminder",
                label="Set reminder",
                detail="Park a future check-in when funding or cycle timing may change.",
                urgency="low",
            )
        )
        return ReplyClassification(
            intent="future_opportunity",
            confidence=confidence,
            summary="Possible future opening — not an immediate yes.",
            suggested_state="replied",
            suspend_followups=True,
            actions=actions,
        )

    if intent == "questions":
        actions.append(
            ReplyAction(
                kind="answer_questions",
                label="Answer their questions",
                detail="Draft a reply that answers each question with evidenced facts only.",
                urgency="high",
            )
        )
        return ReplyClassification(
            intent="questions",
            confidence=confidence,
            summary="Faculty asked questions — respond with evidenced answers.",
            suggested_state="replied",
            suspend_followups=True,
            actions=actions,
        )

    return ReplyClassification(
        intent="informational",
        confidence=confidence,
        summary="Reply noted — review manually for next steps.",
        suggested_state="replied",
        suspend_followups=False,
        actions=[
            ReplyAction(
                kind="clarify",
                label="Review reply",
                detail="No strong automatic action; keep the original email linked in notes.",
            )
        ],
    )
