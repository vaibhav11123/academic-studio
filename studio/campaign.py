"""Campaign dashboard — what the student should do next."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any


@dataclass
class NextAction:
    title: str
    href: str
    detail: str = ""
    priority: int = 50


@dataclass
class CampaignSnapshot:
    shortlisted: int = 0
    preparing: int = 0
    applied: int = 0
    responses: int = 0
    profile_ready: bool = False
    actions: list[NextAction] = field(default_factory=list)
    entities: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            **{k: v for k, v in asdict(self).items() if k != "actions"},
            "actions": [asdict(a) for a in self.actions],
        }


def build_campaign_snapshot(conn, *, profile_ready: bool) -> CampaignSnapshot:
    shortlisted = conn.execute("SELECT COUNT(*) AS c FROM shortlist_item").fetchone()["c"]
    apps = [
        dict(r)
        for r in conn.execute(
            """
            SELECT a.id, a.state, a.deadline, a.opportunity_id, r.display_name AS name
            FROM application a
            JOIN opportunity o ON o.id = a.opportunity_id
            JOIN researcher r ON r.id = o.researcher_id
            """
        )
    ]
    preparing = sum(1 for a in apps if a["state"] in {"drafted", "ready"})
    applied = sum(1 for a in apps if a["state"] == "submitted_by_me")
    responses = sum(1 for a in apps if a["state"] in {"replied", "interview"})

    shortlist_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.opportunity_id, r.display_name AS name
            FROM shortlist_item s
            JOIN opportunity o ON o.id = s.opportunity_id
            JOIN researcher r ON r.id = o.researcher_id
            ORDER BY s.rank_score DESC, s.id DESC
            LIMIT 3
            """
        )
    ]

    def _apps(states: set[str]) -> list[dict[str, Any]]:
        return [
            {
                "opportunity_id": a["opportunity_id"],
                "name": a["name"],
                "state": a["state"],
                "deadline": a.get("deadline"),
            }
            for a in apps
            if a["state"] in states
        ][:3]

    snap = CampaignSnapshot(
        shortlisted=int(shortlisted),
        preparing=preparing,
        applied=applied,
        responses=responses,
        profile_ready=profile_ready,
        entities={
            "shortlisted": shortlist_rows,
            "preparing": _apps({"drafted", "ready"}),
            "applied": _apps({"submitted_by_me"}),
            "responses": _apps({"replied", "interview"}),
        },
    )
    actions: list[NextAction] = []
    if not profile_ready:
        actions.append(
            NextAction(
                "Import or confirm your CV profile",
                "/profile",
                "Confirm at least one interest plus a project, skill, or coursework line.",
                priority=10,
            )
        )
        actions.append(
            NextAction(
                "Explore without a CV",
                "/directory",
                "Browse Discover or open Research landscape — a profile is optional to start.",
                priority=12,
            )
        )
        actions.append(
            NextAction(
                "Search the research landscape",
                "/research",
                "Topics, works, and institutions already on this device.",
                priority=14,
            )
        )
    if profile_ready and shortlisted == 0:
        actions.append(
            NextAction(
                "Discover matching professors",
                "/directory",
                "Search the catalog, then rebuild your shortlist.",
                priority=20,
            )
        )
        actions.append(
            NextAction(
                "Collect a faculty directory",
                "/start",
                "Expand the library from public university people pages (or import a CSV).",
                priority=21,
            )
        )
        actions.append(
            NextAction(
                "Rebuild research shortlist",
                "/shortlist",
                "Rank openings from your confirmed profile.",
                priority=25,
            )
        )
    try:
        monitors = conn.execute(
            "SELECT COUNT(*) AS c FROM monitor_target"
        ).fetchone()["c"]
    except Exception:  # noqa: BLE001
        monitors = 0
    if monitors:
        actions.append(
            NextAction(
                "Refresh monitors",
                "/connections",
                f"{monitors} watch target(s) — check connections or enrich researchers with consent.",
                priority=28,
            )
        )
    if shortlisted and preparing < min(5, shortlisted):
        actions.append(
            NextAction(
                f"Prepare applications from your shortlist ({shortlisted} ranked)",
                "/shortlist",
                "Open a faculty page and write an evidence-grounded letter.",
                priority=30,
            )
        )
        actions.append(
            NextAction(
                "Prepare materials for shortlisted researchers",
                "/shortlist",
                "Use Prepare pack on a researcher for reading roadmap and proposal outline.",
                priority=32,
            )
        )
    unfinished = [a for a in apps if a["state"] in {"drafted", "ready"}]
    if unfinished:
        actions.append(
            NextAction(
                f"Finish {len(unfinished)} unfinished application(s)",
                "/tracker",
                "Move drafts to ready, approve, and send or export .eml.",
                priority=35,
            )
        )
    today = date.today()
    soon = today + timedelta(days=14)
    due = []
    for a in apps:
        if not a.get("deadline"):
            continue
        try:
            d = date.fromisoformat(str(a["deadline"])[:10])
        except ValueError:
            continue
        if today <= d <= soon and a["state"] not in {"rejected", "stopped"}:
            due.append(a)
    if due:
        actions.append(
            NextAction(
                f"Review {len(due)} deadline(s) in the next 14 days",
                "/tracker",
                ", ".join(f"{a['name']} ({a['deadline']})" for a in due[:3]),
                priority=15,
            )
        )
    # Campaign planner — stitch due sends / follow-ups into next actions
    try:
        from studio.planner import academic_campaign_summary

        summary = academic_campaign_summary(conn)
    except Exception:  # noqa: BLE001
        summary = {}
    ready_to_send = int(summary.get("ready_to_send") or 0)
    due_followups = int(summary.get("due_followups") or 0)
    missed_followups = int(summary.get("missed_followups") or 0)
    if ready_to_send:
        actions.append(
            NextAction(
                f"Send {ready_to_send} approved letter(s)",
                "/planner?queue=academic&stage=INITIAL_SEND",
                "Open Campaign — approve each letter, then send from Mail or export .eml.",
                priority=18,
            )
        )
    if due_followups:
        actions.append(
            NextAction(
                f"Act on {due_followups} due follow-up(s)",
                "/planner?queue=academic&stage=FOLLOW_UP_1",
                "Campaign planner lists who is due a polite nudge.",
                priority=22,
            )
        )
    elif missed_followups:
        actions.append(
            NextAction(
                f"Review {missed_followups} missed follow-up window(s)",
                "/planner?queue=academic&stage=FOLLOW_UP_1",
                "Decide whether a late nudge still makes sense.",
                priority=38,
            )
        )
    else:
        follow = [a for a in apps if a["state"] == "submitted_by_me"]
        if follow:
            actions.append(
                NextAction(
                    f"Review {len(follow)} sent application(s) in Campaign",
                    "/planner?queue=academic&stage=FOLLOW_UP_1",
                    "Check whether a polite follow-up is appropriate.",
                    priority=40,
                )
            )
    if not any(a.href.startswith("/planner") for a in actions):
        actions.append(
            NextAction(
                "Open Campaign planner",
                "/planner",
                "Plan initial sends and follow-ups from your applications.",
                priority=55,
            )
        )
    # AI sits between Prepare and Campaign — surface when drafts exist
    try:
        from studio.ai_integral import ai_workspace_status

        ai = ai_workspace_status()
        drafted = sum(1 for a in apps if a["state"] in {"drafted", "ready"})
        if drafted and not ai.get("connected"):
            actions.append(
                NextAction(
                    "Optional: connect AI to polish evidenced lines",
                    "/ai",
                    "Built-in drafts stay offline. BYOAI only rephrases sentences that already cite your profile or papers.",
                    priority=42,
                )
            )
        elif drafted and ai.get("connected"):
            actions.append(
                NextAction(
                    f"Polish drafts with {ai.get('label') or 'AI'}",
                    "/drafts",
                    "Open a letter → Rewrite with AI (evidence-bound only).",
                    priority=36,
                )
            )
    except Exception:  # noqa: BLE001
        pass
    if not actions:
        actions.append(
            NextAction(
                "Explore without a CV",
                "/research",
                "Your workspace is ready — Discover researchers or search the landscape.",
                priority=90,
            )
        )
    actions.sort(key=lambda a: a.priority)
    snap.actions = actions[:6]
    return snap
