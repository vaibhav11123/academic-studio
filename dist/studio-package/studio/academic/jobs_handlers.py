"""Job handlers for academic enrichment and monitors."""

from __future__ import annotations

from typing import Any, Callable

from studio.academic.orchestrator import enrich_researcher
from studio.db import connect
from studio.jobs import register_handler


Progress = Callable[[int], None]


def enrich_researcher_handler(payload: dict[str, Any], progress: Progress) -> Any:
    researcher_id = int(payload.get("researcher_id") or 0)
    consent = bool(payload.get("consent"))
    wall = float(payload.get("wall_clock_s") or 45)
    progress(5)
    conn = connect()
    try:
        result = enrich_researcher(
            conn, researcher_id, consent=consent, wall_clock_s=wall
        )
        progress(100)
        return {
            "researcher_id": result.researcher_id,
            "ok": result.ok,
            "partial": result.partial,
            "works_added": result.works_added,
            "awards_added": result.awards_added,
            "edges_added": result.edges_added,
            "providers": result.providers,
            "errors": [
                {"provider": e.provider, "code": e.code, "message": e.message}
                for e in result.errors
            ],
        }
    finally:
        conn.close()


def enrich_catalog_handler(payload: dict[str, Any], progress: Progress) -> Any:
    consent = bool(payload.get("consent"))
    limit = int(payload.get("limit") or 25)
    wall = float(payload.get("wall_clock_s") or 30)
    progress(5)
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT id FROM researcher
            ORDER BY
              CASE WHEN enrich_status IS NULL OR enrich_status = '' THEN 0 ELSE 1 END,
              id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    except Exception:
        rows = conn.execute(
            "SELECT id FROM researcher ORDER BY id LIMIT ?", (limit,)
        ).fetchall()
    done = 0
    results = []
    total = max(1, len(rows))
    try:
        for i, row in enumerate(rows):
            rid = int(row["id"])
            out = enrich_researcher(conn, rid, consent=consent, wall_clock_s=wall)
            results.append({"researcher_id": rid, "ok": out.ok, "providers": out.providers})
            done += 1
            progress(5 + int(90 * (i + 1) / total))
        progress(100)
        return {"enriched": done, "results": results}
    finally:
        conn.close()


def refresh_monitors_handler(payload: dict[str, Any], progress: Progress) -> Any:
    consent = bool(payload.get("consent"))
    wall = float(payload.get("wall_clock_s") or 30)
    progress(5)
    conn = connect()
    refreshed = 0
    skipped = 0
    try:
        try:
            targets = conn.execute(
                "SELECT * FROM monitor_target ORDER BY id LIMIT 50"
            ).fetchall()
        except Exception:
            targets = []
        total = max(1, len(targets))
        for i, t in enumerate(targets):
            kind = t["kind"] if "kind" in t.keys() else t[1]
            if kind == "researcher":
                rid = t["target_id"] if "target_id" in t.keys() else None
                if rid:
                    enrich_researcher(conn, int(rid), consent=consent, wall_clock_s=wall)
                    refreshed += 1
                    try:
                        conn.execute(
                            "UPDATE monitor_target SET last_checked_at = datetime('now') WHERE id = ?",
                            (t["id"],),
                        )
                    except Exception:
                        pass
                else:
                    skipped += 1
            else:
                # topic/institution/lab/funding monitors: mark checked without full enrich
                try:
                    conn.execute(
                        "UPDATE monitor_target SET last_checked_at = datetime('now') WHERE id = ?",
                        (t["id"],),
                    )
                    refreshed += 1
                except Exception:
                    skipped += 1
            progress(5 + int(90 * (i + 1) / total))
        progress(100)
        return {"refreshed": refreshed, "skipped": skipped}
    finally:
        conn.close()


def register_academic_handlers() -> None:
    register_handler("enrich_researcher", enrich_researcher_handler)
    register_handler("enrich_catalog", enrich_catalog_handler)
    register_handler("refresh_monitors", refresh_monitors_handler)
