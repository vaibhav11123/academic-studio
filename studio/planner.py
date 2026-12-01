"""Campaign planner — academic Studio queue always on; HR CSV queue opt-in only.

Does not rewrite sent-status columns on refresh. Academic queue is first-class
product: follow-ups and deadlines from applications/reminders in SQLite.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from studio.paths import REPO_ROOT

HR_CSV = REPO_ROOT / "data" / "processed" / "cold_email_outreach_all_cleaned_ranked.csv"

# Technical ceiling awareness for legacy HR planner UI only.
# Academic outreach enforces studio.mail.quotas.DEFAULT_DAILY_LIMIT (20), not this number.
PERSONAL_GMAIL_CAP = 400
WORKSPACE_CAP = 2000
WORKSPACE_TRIAL_CAP = 500

# Reminder kinds written by studio.reminders (keep in sync)
FOLLOWUP_KINDS = frozenset({"followup", "follow_up"})
DEADLINE_KINDS = frozenset({"deadline"})


def load_hr_dataframe(path: Path | None = None) -> pd.DataFrame:
    csv_path = path or HR_CSV
    if not csv_path.exists():
        return pd.DataFrame()
    df = pd.read_csv(csv_path)
    for col in [
        "Sent_Status",
        "Sent_Timestamp",
        "FollowUp_1_Status",
        "FollowUp_1_Timestamp",
        "FollowUp_2_Status",
        "FollowUp_2_Timestamp",
        "scheduled_again_at",
    ]:
        if col not in df.columns:
            df[col] = "" if "Timestamp" in col or col == "scheduled_again_at" else "PENDING"
    return df


def _parse_dt(value) -> datetime | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    try:
        return pd.to_datetime(text).to_pydatetime()
    except Exception:
        return None


def classify_hr(df: pd.DataFrame, stage: str, now: datetime | None = None) -> dict[str, pd.DataFrame]:
    now = now or datetime.now()
    if df.empty:
        empty = df.copy()
        return {"due": empty, "too_early": empty, "missed": empty, "failed": empty}

    if stage == "INITIAL_SEND":
        due = df[df["Sent_Status"] == "PENDING"].copy()
        failed = df[df["Sent_Status"].isin(["FAILED_OTHER", "FAILED_REFUSED"])].copy()
        return {
            "due": due,
            "too_early": df.iloc[0:0].copy(),
            "missed": df.iloc[0:0].copy(),
            "failed": failed,
        }

    if stage == "FOLLOW_UP_1":
        base = df[
            (df["Sent_Status"] == "SENT_SUCCESS")
            & (~df["FollowUp_1_Status"].isin(["SENT_SUCCESS", "FAILED_REFUSED"]))
        ].copy()
        base["Sent_DT"] = base["Sent_Timestamp"].apply(_parse_dt)
        base["Sched_DT"] = base["scheduled_again_at"].apply(_parse_dt)
        due_rows, early_rows, missed_rows = [], [], []
        for idx, row in base.iterrows():
            sent = row["Sent_DT"]
            if sent is None:
                continue
            days = (now - sent).days
            sched = row["Sched_DT"]
            if sched and sched <= now:
                due_rows.append(idx)
            elif 6 <= days <= 10:
                due_rows.append(idx)
            elif days < 6:
                early_rows.append(idx)
            else:
                missed_rows.append(idx)
        failed = df[df["FollowUp_1_Status"].isin(["FAILED_OTHER", "FAILED_REFUSED"])].copy()
        return {
            "due": base.loc[due_rows] if due_rows else base.iloc[0:0].copy(),
            "too_early": base.loc[early_rows] if early_rows else base.iloc[0:0].copy(),
            "missed": base.loc[missed_rows] if missed_rows else base.iloc[0:0].copy(),
            "failed": failed,
        }

    # FOLLOW_UP_2
    base = df[
        (df["FollowUp_1_Status"] == "SENT_SUCCESS")
        & (~df["FollowUp_2_Status"].isin(["SENT_SUCCESS", "FAILED_REFUSED"]))
    ].copy()
    base["Sent_DT"] = base["FollowUp_1_Timestamp"].apply(_parse_dt)
    due_rows, early_rows, missed_rows = [], [], []
    for idx, row in base.iterrows():
        sent = row["Sent_DT"]
        if sent is None:
            continue
        days = (now - sent).days
        if 6 <= days <= 10:
            due_rows.append(idx)
        elif days < 6:
            early_rows.append(idx)
        else:
            missed_rows.append(idx)
    failed = df[df["FollowUp_2_Status"].isin(["FAILED_OTHER", "FAILED_REFUSED"])].copy()
    return {
        "due": base.loc[due_rows] if due_rows else base.iloc[0:0].copy(),
        "too_early": base.loc[early_rows] if early_rows else base.iloc[0:0].copy(),
        "missed": base.loc[missed_rows] if missed_rows else base.iloc[0:0].copy(),
        "failed": failed,
    }


def sent_in_rolling_24h(df: pd.DataFrame, stage: str, now: datetime | None = None) -> int:
    now = now or datetime.now()
    if stage == "INITIAL_SEND":
        status_col, ts_col = "Sent_Status", "Sent_Timestamp"
    elif stage == "FOLLOW_UP_1":
        status_col, ts_col = "FollowUp_1_Status", "FollowUp_1_Timestamp"
    else:
        status_col, ts_col = "FollowUp_2_Status", "FollowUp_2_Timestamp"
    count = 0
    for _, row in df.iterrows():
        if row.get(status_col) != "SENT_SUCCESS":
            continue
        dt = _parse_dt(row.get(ts_col))
        if dt and now - dt <= timedelta(hours=24):
            count += 1
    return count


def schedule_again(csv_path: Path, index: int) -> None:
    """Write scheduled_again_at for a missed-window row. Does not send."""
    df = pd.read_csv(csv_path)
    if "scheduled_again_at" not in df.columns:
        df["scheduled_again_at"] = ""
    df.loc[index, "scheduled_again_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tmp = str(csv_path) + ".tmp"
    df.to_csv(tmp, index=False)
    Path(tmp).replace(csv_path)


def preview_row(row: dict[str, Any]) -> dict[str, str]:
    name = str(row.get("Name") or "").strip()
    first = name.split()[0] if name else "Hiring"
    if not name or name.lower() in {"nan", "n/a"}:
        salutation = "Hiring Team"
    else:
        salutation = first
    company = str(row.get("Company") or "")
    return {
        "recipient": str(row.get("Email") or ""),
        "salutation": salutation,
        "subject": f"Interest in opportunities at {company}" if company else "Research interest",
        "company": company,
        "title": str(row.get("Title") or ""),
        "score": str(row.get("HiringScore") or ""),
    }


def _parse_day(value) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def academic_queue(conn, *, stage: str = "FOLLOW_UP_1") -> dict[str, list]:
    """Studio campaign queue from applications + reminders (always on for customers).

    stage:
      INITIAL_SEND — ready drafts / applications not yet submitted
      FOLLOW_UP_1 / FOLLOW_UP_2 — submitted applications with follow-up or deadline reminders
    """
    # Keep reminder rows fresh before classifying
    try:
        from studio.reminders import sync_deadline_reminders

        sync_deadline_reminders(conn)
    except Exception:  # noqa: BLE001
        pass

    today = datetime.now().date()
    due: list[dict] = []
    early: list[dict] = []
    missed: list[dict] = []
    failed: list[dict] = []
    ready_to_arm: list[dict] = []

    if stage == "INITIAL_SEND":
        rows = conn.execute(
            """
            SELECT a.id AS application_id, a.state, a.deadline, a.opportunity_id,
                   a.updated_at, d.id AS draft_id, d.recipient, d.subject,
                   d.approved_hash, d.content_hash,
                   r.display_name AS researcher_name, aff.institution
            FROM application a
            JOIN opportunity o ON o.id = a.opportunity_id
            JOIN researcher r ON r.id = o.researcher_id
            LEFT JOIN affiliation aff ON aff.researcher_id = r.id AND aff.is_current = 1
            LEFT JOIN draft d ON d.opportunity_id = a.opportunity_id
            WHERE a.state IN ('drafted', 'preparing', 'ready')
            ORDER BY a.updated_at DESC
            """
        ).fetchall()
        for row in rows:
            item = dict(row)
            item["name"] = item.get("researcher_name") or item.get("recipient") or f"app-{item['application_id']}"
            item["company"] = item.get("institution") or ""
            item["href"] = f"/draft/{item['opportunity_id']}" if item.get("opportunity_id") else "/tracker"
            item["kind_label"] = "Ready to send" if item.get("state") == "ready" else "Preparing"
            approved = bool(
                item.get("approved_hash")
                and item.get("content_hash")
                and item["approved_hash"] == item["content_hash"]
            )
            if item.get("state") == "ready" and approved:
                due.append(item)
            else:
                early.append(item)
        return {
            "due": due,
            "too_early": early,
            "missed": missed,
            "failed": failed,
            "ready_to_arm": ready_to_arm,
        }

    # Follow-up stages — submitted applications
    rows = conn.execute(
        """
        SELECT a.id AS application_id, a.state, a.deadline, a.opportunity_id,
               a.updated_at, d.id AS draft_id, d.recipient, d.subject,
               rem.id AS reminder_id, rem.due_on, rem.kind AS reminder_kind,
               r.display_name AS researcher_name, aff.institution
        FROM application a
        JOIN opportunity o ON o.id = a.opportunity_id
        JOIN researcher r ON r.id = o.researcher_id
        LEFT JOIN affiliation aff ON aff.researcher_id = r.id AND aff.is_current = 1
        LEFT JOIN draft d ON d.opportunity_id = a.opportunity_id
        LEFT JOIN reminder rem ON rem.application_id = a.id AND rem.dismissed = 0
        WHERE a.state IN ('submitted_by_me', 'in_conversation', 'applied')
        ORDER BY CASE WHEN rem.due_on IS NULL THEN 1 ELSE 0 END, rem.due_on ASC, a.updated_at DESC
        """
    ).fetchall()

    seen_apps: set[int] = set()
    for row in rows:
        item = dict(row)
        app_id = int(item["application_id"])
        item["name"] = item.get("researcher_name") or item.get("recipient") or f"app-{app_id}"
        item["company"] = item.get("institution") or ""
        item["href"] = f"/opportunity/{item['opportunity_id']}" if item.get("opportunity_id") else "/tracker"
        kind = (item.get("reminder_kind") or "").lower()
        due_on = _parse_day(item.get("due_on"))
        updated = _parse_day(item.get("updated_at"))

        if kind in FOLLOWUP_KINDS or kind in DEADLINE_KINDS:
            item["kind_label"] = "Deadline" if kind in DEADLINE_KINDS else "Follow-up"
            if due_on is None:
                continue
            delta = (today - due_on).days
            if delta > 7:
                missed.append(item)
            elif due_on <= today:
                due.append(item)
            else:
                early.append(item)
            seen_apps.add(app_id)
        elif app_id not in seen_apps:
            # Submitted but no open reminder yet — suggest arming via tracker sync
            item["kind_label"] = "Awaiting follow-up window"
            if updated and (today - updated).days >= 10:
                missed.append(item)
            elif updated and (today - updated).days >= 6:
                due.append(item)
            else:
                ready_to_arm.append(item)
            seen_apps.add(app_id)

    return {
        "due": due,
        "too_early": early,
        "missed": missed,
        "failed": failed,
        "ready_to_arm": ready_to_arm,
    }


def academic_campaign_summary(conn) -> dict[str, int]:
    q = academic_queue(conn, stage="FOLLOW_UP_1")
    init = academic_queue(conn, stage="INITIAL_SEND")
    return {
        "due_followups": len(q.get("due") or []),
        "early_followups": len(q.get("too_early") or []),
        "missed_followups": len(q.get("missed") or []),
        "ready_to_send": len(init.get("due") or []),
        "preparing": len(init.get("too_early") or []),
    }
