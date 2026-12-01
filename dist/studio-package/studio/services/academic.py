"""Academic intelligence services shared by MCP and desktop.

Free path: synthetic demo + BYO + optional OpenAlex internet enrich.
Premium GFI catalog is never embedded; coverage reports only whether a
local licensed import is present.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any

from studio.drafts import content_hash, has_hard_evidence_violation, save_or_update_draft
from studio.paths import app_data_dir
from studio.services.synthetic import find_synthetic, get_synthetic

# Core tools advertised to assistants (aliases listed separately).
MCP_CORE_TOOLS: list[str] = [
    "discover_researchers",
    "get_professor_brief",
    "assess_research_fit",
    "generate_evidence_bound_draft",
    "validate_draft_evidence",
    "create_review_request",
    "get_review_status",
    "get_student_profile",
    "list_shortlist",
    "get_campaign_snapshot",
    "get_dataset_coverage",
    "get_capabilities",
    "get_health",
]

MCP_ALIASES: dict[str, str] = {
    "search_professors": "discover_researchers",
    "get_professor_profile": "get_professor_brief",
    "validate_draft": "validate_draft_evidence",
    "save_draft": "create_review_request",
}

# Keep in sync with studio.ai.mcp_server.TOOL_NAMES (core + aliases).
MCP_TOOL_NAMES: list[str] = list(MCP_CORE_TOOLS) + list(MCP_ALIASES.keys())

_NOTE_TOPICS_RE = re.compile(
    r"(?i)(?:^|[;\s])topics?\s*:\s*(.+?)(?=(?:;\s*(?:title|dept|profile|origin)\s*:)|$)"
)
_NOTE_PROFILE_RE = re.compile(
    r"(?i)(?:^|[;\s])profile\s*:\s*(\S+)"
)
_NOTE_TITLE_RE = re.compile(
    r"(?i)(?:^|[;\s])title\s*:\s*(.+?)(?=(?:;\s*(?:topics?|dept|profile)\s*:)|$)"
)
_NOTE_DEPT_RE = re.compile(
    r"(?i)(?:^|[;\s])dept\s*:\s*(.+?)(?=(?:;\s*(?:topics?|title|profile)\s*:)|$)"
)


def _review_store_path():
    return app_data_dir() / "review_requests.json"


def _load_reviews() -> dict[str, dict[str, Any]]:
    path = _review_store_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_reviews(data: dict[str, dict[str, Any]]) -> None:
    path = _review_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def parse_opportunity_note(note: str | None) -> dict[str, Any]:
    """Split importer note blobs into topics / profile / title / dept / clean text."""
    raw = (note or "").strip()
    if not raw:
        return {
            "topics": [],
            "profile_url": "",
            "title": "",
            "department": "",
            "clean_note": "",
        }
    topics: list[str] = []
    m = _NOTE_TOPICS_RE.search(raw)
    if m:
        topics = [
            t.strip(" .;")
            for t in re.split(r"[,;/|]", m.group(1))
            if t.strip(" .;")
        ]
    # Synthetic seed form: "… Topics: a, b, c"
    if not topics:
        m2 = re.search(r"(?i)topics?\s*:\s*(.+)$", raw)
        if m2:
            topics = [
                t.strip(" .;")
                for t in re.split(r"[,;/|]", m2.group(1))
                if t.strip(" .;")
            ]
    profile_url = ""
    pm = _NOTE_PROFILE_RE.search(raw)
    if pm:
        profile_url = pm.group(1).strip(" .;")
    title = ""
    tm = _NOTE_TITLE_RE.search(raw)
    if tm:
        title = tm.group(1).strip(" .;")
    department = ""
    dm = _NOTE_DEPT_RE.search(raw)
    if dm:
        department = dm.group(1).strip(" .;")
    # Drop labeled machine fields from prose shown to models / letters.
    clean = raw
    for pat in (_NOTE_TOPICS_RE, _NOTE_PROFILE_RE, _NOTE_TITLE_RE, _NOTE_DEPT_RE):
        clean = pat.sub("", clean)
    clean = re.sub(r"(?i)\btopics?\s*:\s*.+$", "", clean)
    clean = re.sub(r"\s*;\s*;\s*", "; ", clean).strip(" ;")
    return {
        "topics": topics,
        "profile_url": profile_url,
        "title": title,
        "department": department,
        "clean_note": clean,
    }


def get_health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "academic-studio",
        "version": "0.1.0",
        "ts": int(time.time()),
    }


def get_capabilities() -> dict[str, Any]:
    return {
        "tools": list(MCP_CORE_TOOLS),
        "aliases": dict(MCP_ALIASES),
        "tool_count": len(MCP_CORE_TOOLS),
        "all_tool_names": list(MCP_TOOL_NAMES),
        "transports": ["stdio", "streamable_http"],
        "data_paths": {
            "synthetic": True,
            "workspace_sqlite": True,
            "openalex_enrich": True,
            "gfi_catalog_bundled": False,
            "gfi_import_when_licensed": True,
        },
        "safety": {
            "unrestricted_send": False,
            "raw_credentials": False,
            "arbitrary_sql": False,
        },
        "demo_note": (
            "OSS default library is the shared synthetic set (Ada/Ben/Cara Example) "
            "plus any BYO/faculty imports in STUDIO_DATA_DIR. "
            "IDs are workspace:<sqlite_id>; demo-* aliases resolve to the same rows when seeded."
        ),
    }


def get_dataset_coverage() -> dict[str, Any]:
    """Commercial honesty: OSS never bundles GFI; report local import if any."""
    licensed = False
    tier_counts: dict[str, int] = {}
    try:
        from studio.dataset.gfi import local_import_status  # type: ignore

        st = local_import_status()
        licensed = bool(st.get("licensed"))
        tier_counts = dict(st.get("tier_counts") or {})
    except Exception:  # noqa: BLE001
        pass
    return {
        "gfi_bundled_in_oss": False,
        "licensed_local_import": licensed,
        "tier_counts": tier_counts,
        "free_path": "synthetic_demo + BYO + OpenAlex internet enrich",
        "paid_path": "purchase GFI → signed Studio-ready import",
    }


def _list_valid_researcher_ids(limit: int = 25) -> list[str]:
    """IDs assistants can pass to brief/fit/draft tools."""
    ids: list[str] = []
    try:
        from studio.db import connect

        conn = connect()
        try:
            rows = conn.execute(
                """
                SELECT r.id,
                       (SELECT external_id FROM researcher_id ri
                        WHERE ri.researcher_id = r.id AND ri.source = 'synthetic'
                        LIMIT 1) AS demo_id
                FROM researcher r
                WHERE r.origin IN ('bundled', 'import', 'faculty')
                ORDER BY r.id
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            for r in rows:
                ids.append(f"workspace:{r['id']}")
                if r["demo_id"]:
                    ids.append(str(r["demo_id"]))
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    if not ids:
        ids = [s["id"] for s in find_synthetic("", limit=limit)]
    # Preserve order, unique
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out[:limit]


def _not_found(researcher_id: str) -> dict[str, Any]:
    return {
        "ok": False,
        "error": "not_found",
        "researcher_id": researcher_id,
        "hint": (
            "Use workspace:<id> from discover_researchers, or a demo-* id. "
            "OpenAlex URLs are enrich-only and are not library ids."
        ),
        "valid_ids": _list_valid_researcher_ids(),
    }


def _workspace_row_to_researcher(r: Any, *, pubs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    parsed = parse_opportunity_note(r["note"] if "note" in r.keys() else None)
    topics = list(parsed["topics"])
    demo_id = None
    try:
        demo_id = r["demo_id"] if "demo_id" in r.keys() else None
    except Exception:  # noqa: BLE001
        demo_id = None
    aliases = [f"workspace:{r['id']}"]
    if demo_id:
        aliases.append(str(demo_id))
    return {
        "id": f"workspace:{r['id']}",
        "aliases": aliases,
        "demo_id": demo_id,
        "name": r["display_name"],
        "institution": (r["institution"] if "institution" in r.keys() else None) or "",
        "email": r["email"] or "",
        "topics": topics,
        "publications": pubs or [],
        "origin": r["origin"],
        "note": parsed["clean_note"],
        "profile_url": parsed["profile_url"],
        "title": parsed["title"],
        "department": parsed["department"],
        "source": "workspace",
    }


def _workspace_discover(query: str, limit: int) -> list[dict[str, Any]]:
    """Read bundled/import/faculty from Studio SQLite (same DB as the web app)."""
    try:
        from studio.db import connect

        conn = connect()
        try:
            q = (query or "").strip()
            origin_filter = "r.origin IN ('bundled', 'import', 'faculty')"
            base_select = f"""
                SELECT r.id, r.display_name, r.email, r.origin,
                       (SELECT institution FROM affiliation a
                        WHERE a.researcher_id = r.id AND a.is_current = 1
                        LIMIT 1) AS institution,
                       (SELECT note FROM opportunity o
                        WHERE o.researcher_id = r.id
                        ORDER BY o.id DESC LIMIT 1) AS note,
                       (SELECT external_id FROM researcher_id ri
                        WHERE ri.researcher_id = r.id AND ri.source = 'synthetic'
                        LIMIT 1) AS demo_id
                FROM researcher r
                WHERE {origin_filter}
            """
            if q:
                like = f"%{q}%"
                rows = conn.execute(
                    base_select
                    + """
                      AND (
                        r.display_name LIKE ? OR IFNULL(r.email, '') LIKE ?
                        OR IFNULL((SELECT institution FROM affiliation a
                                   WHERE a.researcher_id = r.id AND a.is_current = 1
                                   LIMIT 1), '') LIKE ?
                        OR IFNULL((SELECT note FROM opportunity o
                                   WHERE o.researcher_id = r.id
                                   ORDER BY o.id DESC LIMIT 1), '') LIKE ?
                        OR IFNULL((SELECT external_id FROM researcher_id ri
                                   WHERE ri.researcher_id = r.id AND ri.source = 'synthetic'
                                   LIMIT 1), '') LIKE ?
                      )
                    ORDER BY r.id
                    LIMIT ?
                    """,
                    (like, like, like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    base_select + " ORDER BY r.id LIMIT ?",
                    (limit,),
                ).fetchall()
            return [_workspace_row_to_researcher(r) for r in rows]
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return []


def _load_publications(conn, researcher_pk: int) -> list[dict[str, Any]]:
    pubs = conn.execute(
        """
        SELECT title, year, url, abstract
        FROM publication
        WHERE researcher_id = ?
        ORDER BY id DESC
        LIMIT 5
        """,
        (researcher_pk,),
    ).fetchall()
    return [
        {
            "title": p["title"] or "",
            "year": p["year"],
            "url": p["url"] or "",
            "abstract": p["abstract"] or "",
        }
        for p in pubs
    ]


def _workspace_brief(researcher_id: str) -> dict[str, Any] | None:
    """Resolve workspace:<id>, bare sqlite id, or synthetic demo-* alias."""
    rid = (researcher_id or "").strip()
    if not rid:
        return None
    if rid.startswith("https://") or rid.startswith("http://") or "openalex.org" in rid.lower():
        return None
    try:
        from studio.db import connect

        conn = connect()
        try:
            pk: int | None = None
            if rid.startswith("workspace:"):
                raw = rid.split(":", 1)[1]
                if raw.isdigit():
                    pk = int(raw)
            elif rid.isdigit():
                pk = int(rid)
            else:
                row = conn.execute(
                    """
                    SELECT researcher_id AS id FROM researcher_id
                    WHERE source = 'synthetic' AND external_id = ?
                    LIMIT 1
                    """,
                    (rid,),
                ).fetchone()
                if row:
                    pk = int(row["id"])
                else:
                    # Match seeded professor_key bundled:demo-*
                    row = conn.execute(
                        """
                        SELECT id FROM researcher
                        WHERE professor_key = ? OR lower(email) = lower(?)
                        LIMIT 1
                        """,
                        (f"bundled:{rid}".lower(), rid),
                    ).fetchone()
                    if row:
                        pk = int(row["id"])
            if pk is None:
                return None
            r = conn.execute(
                """
                SELECT r.id, r.display_name, r.email, r.origin,
                       (SELECT institution FROM affiliation a
                        WHERE a.researcher_id = r.id AND a.is_current = 1
                        LIMIT 1) AS institution,
                       (SELECT note FROM opportunity o
                        WHERE o.researcher_id = r.id
                        ORDER BY o.id DESC LIMIT 1) AS note,
                       (SELECT external_id FROM researcher_id ri
                        WHERE ri.researcher_id = r.id AND ri.source = 'synthetic'
                        LIMIT 1) AS demo_id
                FROM researcher r WHERE r.id = ?
                """,
                (pk,),
            ).fetchone()
            if not r:
                return None
            pubs = _load_publications(conn, pk)
            return _workspace_row_to_researcher(r, pubs=pubs)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return None


def resolve_researcher(researcher_id: str) -> dict[str, Any] | None:
    """Single resolver: workspace library first, then pure synthetic fallback."""
    ws = _workspace_brief(researcher_id)
    if ws:
        return ws
    # Only fall back to in-memory synthetic when workspace has no matching row.
    syn = get_synthetic(researcher_id)
    if syn:
        return syn
    return None


def discover_researchers(
    query: str = "",
    *,
    limit: int = 10,
    use_openalex: bool = False,
) -> dict[str, Any]:
    """Discover researchers: workspace library first, then synthetic, optional OpenAlex."""
    workspace = _workspace_discover(query, limit=limit)
    sources: list[str] = []
    results: list[dict[str, Any]] = []
    if workspace:
        results.extend(workspace)
        sources.append("workspace")
    else:
        syn = find_synthetic(query, limit=limit)
        if syn:
            results.extend(syn)
            sources.append("synthetic")
    if not sources:
        results = find_synthetic(query, limit=limit)
        sources = ["synthetic"]
    if use_openalex and query.strip():
        try:
            oa = _openalex_author_search(query, limit=limit)
            if oa:
                # Tag OpenAlex rows so callers don't confuse them with library ids.
                for row in oa:
                    row["id_kind"] = "openalex"
                    row["library_id"] = None
                    row["note"] = (
                        "OpenAlex enrich result — import or shortlist before brief/draft. "
                        "Use workspace:* ids from the library for drafting."
                    )
                results = oa + results
                sources.append("openalex")
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": True,
                "results": results[:limit],
                "sources": sources,
                "openalex_error": str(exc)[:200],
                "id_format": "workspace:<sqlite_id> (demo-* aliases when seeded)",
            }
    return {
        "ok": True,
        "results": results[:limit],
        "sources": sources,
        "id_format": "workspace:<sqlite_id> (demo-* aliases when seeded)",
    }


def get_professor_brief(researcher_id: str) -> dict[str, Any]:
    row = resolve_researcher(researcher_id)
    if not row:
        return _not_found(researcher_id)
    topics = ", ".join(row.get("topics") or []) or "topics not listed"
    note = row.get("note") or ""
    if row.get("source") == "workspace":
        brief = (
            f"{row['name']} at {row['institution'] or 'unknown institution'} "
            f"works on {topics}."
        )
        if note:
            brief += f" {note}."
        brief += f" Origin={row.get('origin')}. Id={row.get('id')}."
    else:
        brief = (
            f"{row['name']} at {row['institution']} works on {topics}. "
            f"Demo profile for OSS — not GFI. Id={row.get('id')}."
        )
    return {"ok": True, "researcher": row, "brief": brief}


def assess_research_fit(
    researcher_id: str,
    student_topics: list[str] | None = None,
) -> dict[str, Any]:
    row = resolve_researcher(researcher_id)
    if not row:
        return _not_found(researcher_id)
    # Prefer confirmed student profile interests when caller omits topics.
    topics = [t.lower() for t in (student_topics or [])]
    if not topics:
        profile = get_student_profile()
        topics = [
            str(f.get("body") or "").lower()
            for f in (profile.get("facts") or [])
            if f.get("kind") == "interest" and f.get("confirmed")
        ]
    row_topics = list(row.get("topics") or [])
    hits = [t for t in row_topics if any(s in t.lower() or t.lower() in s for s in topics)]
    from studio.matching_weights import adapt_weights_live, weighted_score

    facts = [{"kind": "interest", "body": t, "confirmed": True} for t in topics]
    weights = adapt_weights_live(None, profile_facts=facts, persist=False)
    topic_s = min(1.0, 0.2 + 0.3 * len(hits)) if topics else 0.35
    components = {
        "topic": topic_s,
        "method": 0.2 if hits else 0.0,
        "experience": 0.15,
        "contribution": 0.2 if hits else 0.1,
        "funding_context": 0.25,
        "opportunity": 0.35,
    }
    score = weighted_score(components, weights)
    return {
        "ok": True,
        "researcher_id": row.get("id") or researcher_id,
        "fit_score": round(score, 3),
        "matched_topics": hits,
        "weights": weights.as_dict(),
        "note": "Part P live weights (uncalibrated facets). Eligibility/contact remain hard gates.",
        "source": row.get("source") or "synthetic",
    }


def _professor_greeting(name: str) -> str:
    parts = [p for p in (name or "").split() if p]
    skip = {"dr", "dr.", "prof", "prof.", "professor", "mr", "mr.", "ms", "ms.", "mrs", "mrs."}
    while parts and parts[0].lower().rstrip(".") in {s.rstrip(".") for s in skip}:
        parts = parts[1:]
    if not parts:
        return "Professor"
    return f"Professor {parts[-1]}"


def _load_confirmed_profile_bits() -> list[str]:
    try:
        from studio.db import connect

        conn = connect()
        try:
            rows = conn.execute(
                """
                SELECT kind, body FROM profile_fact
                WHERE confirmed = 1
                ORDER BY
                  CASE kind
                    WHEN 'project' THEN 0
                    WHEN 'coursework' THEN 1
                    WHEN 'skill' THEN 2
                    WHEN 'interest' THEN 3
                    ELSE 4
                  END,
                  id DESC
                LIMIT 8
                """
            ).fetchall()
            return [f"{r['kind']}: {r['body']}" for r in rows if r["body"]]
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return []


def generate_evidence_bound_draft(
    researcher_id: str,
    student_name: str = "Student",
    evidence_snippets: list[str] | None = None,
) -> dict[str, Any]:
    row = resolve_researcher(researcher_id)
    if not row:
        return _not_found(researcher_id)
    evidence = [s for s in (evidence_snippets or []) if s]
    pubs = row.get("publications") or []
    pub = pubs[0] if pubs else {}
    if pub.get("url"):
        evidence.append(pub["url"])
    if pub.get("title"):
        evidence.append(pub["title"])
    evidence.extend(row.get("topics") or [])
    # Prefer structured student profile over dumping opportunity notes.
    profile_bits = _load_confirmed_profile_bits()
    evidence.extend(profile_bits)
    if row.get("note"):
        # clean_note only — never raw "topics:" / "profile:" labels
        evidence.append(str(row["note"]))

    topics = list(row.get("topics") or [])
    topic0 = topics[0] if topics else "your research"
    # Keep subject short — avoid mid-word cuts from huge note fallbacks.
    subject = f"Interest in your work on {topic0}"
    if len(subject) > 90:
        subject = subject[:87].rsplit(" ", 1)[0] + "…"

    greeting = _professor_greeting(row.get("name") or "")
    background = ", ".join(
        (evidence_snippets or [])[:3]
        or [b.split(": ", 1)[-1] for b in profile_bits[:3]]
        or ["coursework in related topics"]
    )
    themes = ", ".join(topics[:3]) if topics else "your research themes"
    paper_line = ""
    if pub.get("title"):
        url_bit = f" ({pub['url']})" if pub.get("url") else ""
        paper_line = f' I recently read your paper "{pub["title"]}"{url_bit}.'

    body = (
        f"Dear {greeting},\n\n"
        f"I am {student_name}.{paper_line} "
        f"My background includes {background}. "
        f"I am especially interested in {themes}, which aligns with my preparation.\n\n"
        f"I would welcome guidance on whether openings might be available.\n\n"
        f"Sincerely,\n{student_name}\n"
    )
    recipient = row.get("email") or ""
    return {
        "ok": True,
        "researcher_id": row.get("id") or researcher_id,
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "content_hash": content_hash(recipient or "unknown@example.edu", subject, body),
        "evidence_snippets": evidence,
        "source": row.get("source") or "synthetic",
    }


def validate_draft_evidence(
    body: str,
    evidence_snippets: list[str] | None = None,
    *,
    researcher_id: str | None = None,
) -> dict[str, Any]:
    """Validate draft body against an evidence allowlist.

    When ``evidence_snippets`` is empty (common MCP generate→validate flow),
    auto-fill from the researcher's known publications/topics and the shared
    synthetic catalog so demo URLs cited by ``generate_evidence_bound_draft``
    are not false-blocked. Unknown URLs and fabricated prestige claims hard-fail.
    """
    from studio.services.synthetic import catalog_evidence_snippets

    allowed = [s for s in (evidence_snippets or []) if s]
    if researcher_id:
        row = resolve_researcher(researcher_id)
        if row:
            allowed.extend(row.get("topics") or [])
            allowed.append(row.get("name") or "")
            allowed.append(row.get("note") or "")
            for p in row.get("publications") or []:
                allowed.extend([p.get("title") or "", p.get("url") or "", p.get("abstract") or ""])
    allowed.extend(_load_confirmed_profile_bits())
    if not allowed:
        allowed.extend(catalog_evidence_snippets())
    allowed = [a for a in allowed if a]
    hard = has_hard_evidence_violation(body, allowed)
    invented_urls = []
    for url in re.findall(r"https?://\S+", body):
        cleaned = url.rstrip(").,")
        if not any(cleaned in (s or "") for s in allowed):
            invented_urls.append(cleaned)
    return {
        "ok": not hard and not invented_urls,
        "hard_fail": bool(hard or invented_urls),
        "invented_urls": invented_urls,
        "evidence_used": len(allowed),
        "detail": (
            "Draft blocked: unsupported claims or URLs."
            if (hard or invented_urls)
            else "Draft passes evidence checks."
        ),
    }


def get_student_profile() -> dict[str, Any]:
    """Confirmed + unconfirmed profile facts from the same SQLite as Studio web."""
    try:
        from studio.db import connect

        conn = connect()
        try:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, kind, body, source, confirmed, created_at FROM profile_fact ORDER BY id"
                ).fetchall()
            ]
            confirmed = [r for r in rows if r.get("confirmed")]
            return {
                "ok": True,
                "facts": rows,
                "confirmed_count": len(confirmed),
                "kinds": sorted({r.get("kind") or "" for r in rows if r.get("kind")}),
            }
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200], "facts": []}


def list_shortlist(*, limit: int = 20) -> dict[str, Any]:
    """Shortlist rows from Studio web /shortlist (same SQLite)."""
    try:
        from studio.db import connect

        conn = connect()
        try:
            rows = conn.execute(
                """
                SELECT s.opportunity_id, s.rank_score, s.rank_explanation, s.pinned,
                       r.id AS researcher_pk, r.display_name AS name, r.email,
                       (SELECT institution FROM affiliation a
                        WHERE a.researcher_id = r.id AND a.is_current = 1 LIMIT 1) AS institution
                FROM shortlist_item s
                JOIN opportunity o ON o.id = s.opportunity_id
                JOIN researcher r ON r.id = o.researcher_id
                ORDER BY s.pinned DESC, s.rank_score DESC, s.id DESC
                LIMIT ?
                """,
                (max(1, min(int(limit or 20), 100)),),
            ).fetchall()
            items = [
                {
                    "opportunity_id": int(r["opportunity_id"]),
                    "researcher_id": f"workspace:{r['researcher_pk']}",
                    "name": r["name"],
                    "institution": r["institution"] or "",
                    "email": r["email"] or "",
                    "rank_score": r["rank_score"],
                    "rank_explanation": r["rank_explanation"] or "",
                    "pinned": bool(r["pinned"]),
                }
                for r in rows
            ]
            return {"ok": True, "items": items, "count": len(items)}
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200], "items": []}


def get_campaign_snapshot() -> dict[str, Any]:
    """Campaign planner snapshot (same builder as Studio /planner)."""
    try:
        from studio.campaign import build_campaign_snapshot
        from studio.db import connect

        conn = connect()
        try:
            interests = conn.execute(
                "SELECT COUNT(*) AS c FROM profile_fact WHERE kind='interest' AND confirmed=1"
            ).fetchone()["c"]
            projects = conn.execute(
                "SELECT COUNT(*) AS c FROM profile_fact WHERE kind='project' AND confirmed=1"
            ).fetchone()["c"]
            ready = interests > 0 and projects > 0
            snap = build_campaign_snapshot(conn, profile_ready=ready)
            data = snap.to_dict() if hasattr(snap, "to_dict") else dict(snap)
            return {"ok": True, "campaign": data}
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200]}


def _sync_review_to_web_draft(
    *,
    researcher_id: str,
    recipient: str,
    subject: str,
    body: str,
    content_hash_value: str,
) -> dict[str, Any]:
    """Upsert into the web draft table so /drafts Approve works on MCP letters."""
    row = resolve_researcher(researcher_id) if researcher_id else None
    if not row or row.get("source") != "workspace":
        # Map pure synthetic demo-* into workspace when seed_mini ran.
        if researcher_id:
            row = _workspace_brief(researcher_id) or row
    if not row or not str(row.get("id", "")).startswith("workspace:"):
        return {"synced": False, "reason": "no_workspace_researcher"}
    pk = int(str(row["id"]).split(":", 1)[1])
    try:
        from studio.db import connect

        conn = connect()
        try:
            opp = conn.execute(
                """
                SELECT id FROM opportunity
                WHERE researcher_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (pk,),
            ).fetchone()
            if not opp:
                return {"synced": False, "reason": "no_opportunity"}
            opportunity_id = int(opp["id"])
            did = save_or_update_draft(
                conn,
                opportunity_id,
                {
                    "recipient": recipient or row.get("email") or "",
                    "subject": subject,
                    "body": body,
                    "content_hash": content_hash_value,
                },
            )
            conn.commit()
            return {
                "synced": True,
                "studio_draft_id": did,
                "opportunity_id": opportunity_id,
                "approve_url": f"/draft/{opportunity_id}",
            }
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        return {"synced": False, "reason": str(exc)[:160]}


def create_review_request(
    draft_id: str,
    content_hash_value: str,
    *,
    subject: str = "",
    body: str = "",
    recipient: str = "",
    researcher_id: str = "",
) -> dict[str, Any]:
    """Queue a human approval request and mirror it into Studio /drafts when possible.

    Content hash is mandatory when subject+body are provided — a mismatched /
    tampered hash is rejected (never silently accepted).
    """
    subject = subject or ""
    body = body or ""
    recipient = recipient or ""
    researcher_key = (researcher_id or "").strip() or (draft_id or "").strip()
    # Fill recipient from library when omitted so hash checks match generate_*.
    if not recipient and researcher_key:
        resolved = resolve_researcher(researcher_key)
        if resolved:
            recipient = resolved.get("email") or ""

    if subject and body:
        expected = content_hash(recipient or "unknown@example.edu", subject, body)
        if not content_hash_value or content_hash_value != expected:
            return {
                "ok": False,
                "error": "content_hash_mismatch",
                "expected": expected,
                "detail": (
                    "content_hash must be sha256(recipient\\nsubject\\nbody). "
                    "Re-run generate_evidence_bound_draft and pass its content_hash "
                    "and recipient unchanged."
                ),
            }
        content_hash_value = expected
    elif not content_hash_value:
        return {"ok": False, "error": "content_hash_required"}

    sync = {"synced": False}
    if subject and body:
        sync = _sync_review_to_web_draft(
            researcher_id=researcher_key,
            recipient=recipient,
            subject=subject,
            body=body,
            content_hash_value=content_hash_value,
        )

    rid = hashlib.sha256(
        f"{draft_id}:{content_hash_value}:{time.time()}".encode()
    ).hexdigest()[:16]
    store = _load_reviews()
    store[rid] = {
        "id": rid,
        "draft_id": draft_id,
        "researcher_id": researcher_key,
        "content_hash": content_hash_value,
        "subject": subject,
        "body": body,
        "recipient": recipient,
        "state": "pending_human_approval",
        "created_at": int(time.time()),
        "studio_draft_id": sync.get("studio_draft_id"),
        "opportunity_id": sync.get("opportunity_id"),
        "approve_url": sync.get("approve_url"),
        "synced_to_web": bool(sync.get("synced")),
    }
    _save_reviews(store)
    return {
        "ok": True,
        "review_id": rid,
        "state": "pending_human_approval",
        "synced_to_web": bool(sync.get("synced")),
        "approve_url": sync.get("approve_url"),
        "studio_draft_id": sync.get("studio_draft_id"),
        "opportunity_id": sync.get("opportunity_id"),
        "hint": (
            "Open Studio /drafts (or approve_url) and click Approve — "
            "the same content_hash is enforced there."
            if sync.get("synced")
            else "Review stored locally; pass a workspace researcher_id to show it on /drafts."
        ),
    }


def get_review_status(review_id: str) -> dict[str, Any]:
    store = _load_reviews()
    row = store.get(review_id)
    if not row:
        return {"ok": False, "error": "not_found"}
    # Reflect web Approve: if studio draft approved_hash matches content_hash, mark approved.
    studio_id = row.get("studio_draft_id")
    if studio_id and row.get("state") == "pending_human_approval":
        try:
            from studio.db import connect

            conn = connect()
            try:
                d = conn.execute(
                    "SELECT content_hash, approved_hash, subject, body, recipient FROM draft WHERE id=?",
                    (int(studio_id),),
                ).fetchone()
                if d and d["approved_hash"] and d["approved_hash"] == d["content_hash"]:
                    # Also ensure stored review hash still matches live body (anti-tamper).
                    live = content_hash(
                        d["recipient"] or "unknown@example.edu",
                        d["subject"] or "",
                        d["body"] or "",
                    )
                    if live == d["content_hash"] and (
                        not row.get("content_hash") or row["content_hash"] == live
                    ):
                        row["state"] = "approved"
                        store[review_id] = row
                        _save_reviews(store)
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "review": row}


def _openalex_author_search(query: str, limit: int = 5) -> list[dict[str, Any]]:
    import requests

    from studio.openalex import _headers

    resp = requests.get(
        "https://api.openalex.org/authors",
        params={"search": query, "per-page": min(limit, 10)},
        headers=_headers(),
        timeout=30,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"OpenAlex HTTP {resp.status_code}")
    out: list[dict[str, Any]] = []
    for a in resp.json().get("results", [])[:limit]:
        inst = ""
        for i in a.get("last_known_institutions") or []:
            inst = i.get("display_name") or inst
        oa_id = a.get("id") or ""
        out.append(
            {
                "id": oa_id,
                "id_kind": "openalex",
                "name": a.get("display_name") or "",
                "institution": inst,
                "email": "",
                "topics": [
                    t.get("display_name") or ""
                    for t in (a.get("topics") or [])[:5]
                    if isinstance(t, dict)
                ],
                "publications": [],
                "funding_hint": "unknown",
                "source": "openalex",
            }
        )
    return out


def dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
