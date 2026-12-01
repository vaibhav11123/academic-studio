"""Gate 1: exclusions file, widened import, outbox enqueue, workspace discover."""

from __future__ import annotations

from pathlib import Path

from studio.mail.outbox import enqueue_approved_send
from studio.sheet_import import commit_import, suggest_mapping
from studio.summer_loader import load_exclusions
from studio.services import academic as svc


def test_load_exclusions_from_file(tmp_path: Path, monkeypatch):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "exclusions.txt").write_text("# comment\nAda Example\n\n", encoding="utf-8")
    monkeypatch.setattr("studio.summer_loader.bundled_data_dir", lambda: bundled)
    names = load_exclusions()
    assert "Ada Example" in names


def test_suggest_mapping_wider_faculty_headers():
    headers = [
        "Person name",
        "University",
        "Institutional Email",
        "Research interests",
        "ORCID ID",
        "Funding",
        "Deadline",
    ]
    m = suggest_mapping(headers)
    assert m["name"] == "Person name"
    assert m["affiliation"] == "University"
    assert m["email"] == "Institutional Email"
    assert m["topics"] == "Research interests"
    assert m["orcid"] == "ORCID ID"
    assert m["funding"] == "Funding"
    assert m["deadline"] == "Deadline"


def test_commit_import_stores_extra_fields(conn):
    mapping = {
        "name": "Name",
        "affiliation": "Uni",
        "email": "Email",
        "topics": "Topics",
        "funding": "Funding",
        "status": "Status",
    }
    rows = [
        {
            "Name": "Pat Example",
            "Uni": "Demo U",
            "Email": "pat@demo.edu",
            "Topics": "compilers",
            "Funding": "stated-yes",
            "Status": "stated-yes",
        }
    ]
    n = commit_import(conn, rows, mapping)
    assert n == 1
    opp = conn.execute(
        "SELECT funding, status, note FROM opportunity WHERE origin='import' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert opp["funding"] == "stated-yes"
    assert opp["status"] == "stated-yes"
    assert "topics:compilers" in (opp["note"] or "")


def test_enqueue_approved_send(conn):
    opp = conn.execute("SELECT id FROM opportunity LIMIT 1").fetchone()
    assert opp is not None
    cur = conn.execute(
        """
        INSERT INTO draft(opportunity_id, recipient, subject, body, content_hash, approved_hash)
        VALUES (?, 'a@x.edu', 'Hi', 'Body', 'h1', 'h1')
        """,
        (opp["id"],),
    )
    draft_id = cur.lastrowid
    intent = enqueue_approved_send(conn, draft_id, provider="smtp")
    assert intent > 0


def test_workspace_discover_sees_import(data_dir, conn, monkeypatch):
    commit_import(
        conn,
        [{"Name": "Workspace Prof", "Uni": "W U", "Email": "w@u.edu"}],
        {"name": "Name", "affiliation": "Uni", "email": "Email"},
    )
    conn.commit()
    monkeypatch.setenv("STUDIO_DATA_DIR", str(data_dir))
    out = svc.discover_researchers("Workspace")
    assert out["ok"]
    assert "workspace" in out.get("sources", []) or any(
        "Workspace" in (r.get("name") or "") for r in out.get("results", [])
    )
