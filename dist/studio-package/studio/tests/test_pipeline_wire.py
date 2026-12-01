"""Faculty / bridge CSV → Studio graph wiring (no live scrape, no SMTP send)."""

from __future__ import annotations

from pathlib import Path

from studio.pipeline_wire import (
    arm_approved_drafts,
    commit_rows_to_studio,
    detect_schema,
    import_csv_path,
    pipeline_status,
)


def test_detect_faculty_and_bridge_schemas():
    assert detect_schema(["NAME", "EMAIL ID", "COURSES / AREA"]) == "faculty"
    assert detect_schema(["company", "first_name", "last_name", "email", "linkedin_url"]) == "bridge"
    assert detect_schema(["Full Name", "University", "Email"]) in {"faculty", "generic"}


def test_commit_faculty_ruby_csv(conn, tmp_path: Path):
    rows = [
        {
            "NAME": "Ada Faculty",
            "EMAIL ID": "ada.faculty@mit.edu",
            "COURSES / AREA": "systems",
        },
        {
            "NAME": "Ben Faculty",
            "EMAIL ID": "ben.faculty@mit.edu",
            "COURSES / AREA": "HCI",
        },
    ]
    headers = list(rows[0].keys())
    result = commit_rows_to_studio(
        conn,
        rows,
        headers,
        schema="faculty",
        default_affiliation="MIT CSAIL",
        origin="faculty",
    )
    assert result["imported"] == 2
    assert result["origin"] == "faculty"
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM researcher WHERE origin = 'faculty'"
    ).fetchone()["c"]
    assert n >= 2


def test_commit_bridge_csv(conn):
    rows = [
        {
            "company": "Example Labs",
            "first_name": "Cara",
            "last_name": "Bridge",
            "role": "Director",
            "email": "cara.bridge@example.com",
            "linkedin_url": "https://www.linkedin.com/in/example",
        }
    ]
    headers = list(rows[0].keys())
    result = commit_rows_to_studio(conn, rows, headers, schema="bridge", origin="import")
    assert result["imported"] == 1
    row = conn.execute(
        "SELECT display_name, email, origin FROM researcher WHERE email = ?",
        ("cara.bridge@example.com",),
    ).fetchone()
    assert row["display_name"] == "Cara Bridge"
    assert row["origin"] == "import"
    aff = conn.execute(
        "SELECT institution FROM affiliation WHERE researcher_id IN "
        "(SELECT id FROM researcher WHERE email = ?)",
        ("cara.bridge@example.com",),
    ).fetchone()
    assert aff["institution"] == "Example Labs"


def test_import_csv_path_rejects_outside_repo(conn, tmp_path: Path):
    outside = tmp_path / "escape.csv"
    outside.write_text("NAME,EMAIL ID\nX,x@y.z\n", encoding="utf-8")
    try:
        import_csv_path(conn, outside, origin="faculty")
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "inside the repository" in str(exc)


def test_arm_approved_drafts_uses_outbox(conn):
    # Minimal approved draft
    cur = conn.execute(
        "INSERT INTO researcher(display_name, email, origin, stale) VALUES ('Z', 'z@u.edu', 'import', 0)"
    )
    rid = cur.lastrowid
    ocur = conn.execute(
        """
        INSERT INTO opportunity(
            researcher_id, kind, status, funding, eligibility, deadline,
            apply_url, email_invited, checked_at, origin, demo, note
        ) VALUES (?, 'unknown', 'unknown', 'unknown', 'unknown', NULL,
                  NULL, 'unknown', date('now'), 'import', 0, 't')
        """,
        (rid,),
    )
    oid = ocur.lastrowid
    body = "Hello"
    subject = "Hi"
    recipient = "z@u.edu"
    import hashlib

    content_hash = hashlib.sha256(f"{recipient}|{subject}|{body}".encode()).hexdigest()
    dcur = conn.execute(
        """
        INSERT INTO draft(opportunity_id, recipient, subject, body, content_hash, approved_hash)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (oid, recipient, subject, body, content_hash, content_hash),
    )
    draft_id = dcur.lastrowid
    conn.commit()
    result = arm_approved_drafts(conn, limit=5)
    assert result["armed"] >= 1
    intent = conn.execute(
        "SELECT draft_id FROM send_intent WHERE draft_id = ?",
        (draft_id,),
    ).fetchone()
    assert intent is not None


def test_pipeline_status_reports_wired():
    st = pipeline_status()
    assert st["wired"] is True
    assert "linkedin" in st["live_linkedin_scrape"].lower()
    assert "dry-run" in st["volume_smtp"].lower() or "planner" in st["volume_smtp"].lower()


def test_start_pipeline_section(client, monkeypatch):
    monkeypatch.delenv("STUDIO_ENABLE_LINKEDIN_SCRAPE", raising=False)
    r = client.get("/start")
    assert r.status_code == 200
    assert "Studio pipeline (wired)" in r.text
    assert 'action="/pipeline/import-faculty"' in r.text
    assert 'action="/pipeline/import-bridge"' in r.text
    # LinkedIn scrape UI is gated off by default
    assert "STUDIO_ENABLE_LINKEDIN_SCRAPE" in r.text
    assert 'action="/ops/linkedin-scrape"' not in r.text


def test_planner_arm_form(client):
    r = client.get("/planner")
    assert r.status_code == 200
    assert 'action="/planner/arm-approved"' in r.text
