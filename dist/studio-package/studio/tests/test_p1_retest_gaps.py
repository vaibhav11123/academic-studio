"""Retest gaps after PR #25: bg import, live token revoke, studio-schema restore."""

from __future__ import annotations

import json
import sqlite3
import time
import zipfile
from pathlib import Path

import pytest

from studio.backup import restore_backup, validate_studio_database
from studio.db import connect, migrate
from studio.sheet_import import commit_import


def test_foreign_sqlite_backup_rejected_keeps_live_db(tmp_path: Path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    live = workspace / "studio.sqlite"
    conn = sqlite3.connect(str(live))
    migrate(conn)
    conn.execute(
        "INSERT INTO researcher(display_name, email, origin, stale) VALUES ('Keep', NULL, 'import', 0)"
    )
    conn.commit()
    conn.close()
    before = live.read_bytes()

    foreign = tmp_path / "foreign.sqlite"
    fconn = sqlite3.connect(str(foreign))
    fconn.execute("CREATE TABLE notes(id INTEGER PRIMARY KEY, body TEXT)")
    fconn.execute("INSERT INTO notes(body) VALUES ('hello')")
    fconn.commit()
    fconn.close()

    zpath = tmp_path / "foreign.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("manifest.json", '{"format":"academic-studio-backup-v1"}')
        zf.write(foreign, arcname="studio.sqlite")

    with pytest.raises(ValueError, match="Not an Academic Studio database"):
        restore_backup(zpath, workspace)

    assert live.read_bytes() == before
    validate_studio_database(live)


def test_bearer_rotate_revokes_without_restart(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_FORCE_LOCAL_SECRETS", "1")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ASTUDIO_MCP_BEARER", raising=False)

    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from studio.ai.remote_http import bearer_middleware, ensure_bearer_token

    async def mcp_ok(_request):
        return JSONResponse({"ok": True})

    inner = Starlette(routes=[Route("/mcp", mcp_ok, methods=["POST"])])
    old = ensure_bearer_token(rotate=True)
    # Live middleware: no pinned token — must re-read store each request.
    app = bearer_middleware(inner, token=None)
    client = TestClient(app)

    ok = client.post("/mcp", headers={"Authorization": f"Bearer {old}"}, json={})
    assert ok.status_code == 200

    new = ensure_bearer_token(rotate=True)
    assert new != old
    revoked = client.post("/mcp", headers={"Authorization": f"Bearer {old}"}, json={})
    assert revoked.status_code == 401
    still = client.post("/mcp", headers={"Authorization": f"Bearer {new}"}, json={})
    assert still.status_code == 200


def test_import_confirm_enqueues_background_job(client, data_dir: Path):
    # Seed IMPORT_CACHE via /import upload path would be heavy; call handler deps directly.
    from studio import app as app_mod
    from studio.jobs import get_job

    import_id = "testimp01"
    rows = [
        {"Name": f"Person {i}", "University": "Demo U", "Email": f"p{i}@ex.edu"}
        for i in range(120)
    ]
    app_mod.IMPORT_CACHE[import_id] = {
        "headers": ["Name", "University", "Email"],
        "rows": rows,
        "mapping": {"name": "Name", "affiliation": "University", "email": "Email"},
    }
    r = client.post(
        "/import/confirm",
        data={
            "page_token": client.page_token,
            "import_id": import_id,
            "name_col": "Name",
            "affiliation_col": "University",
            "email_col": "Email",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "/job/" in (r.headers.get("location") or "")
    job_id = int((r.headers["location"].rstrip("/").split("/")[-1]))

    # Wait for worker to finish (in-process).
    deadline = time.time() + 30
    status = None
    while time.time() < deadline:
        conn = connect()
        try:
            job = get_job(conn, job_id)
            status = job["status"] if job else None
            progress = int(job["progress"] or 0) if job else 0
        finally:
            conn.close()
        if status in {"done", "failed", "cancelled"}:
            break
        time.sleep(0.1)
    assert status == "done", status
    assert progress == 100
    assert import_id not in app_mod.IMPORT_CACHE
    staging = list((data_dir / "import_jobs").glob("*.json"))
    assert staging == []
    conn = connect()
    try:
        n = conn.execute("SELECT COUNT(*) AS c FROM researcher WHERE origin='import'").fetchone()["c"]
    finally:
        conn.close()
    assert n >= 120


def test_commit_import_reports_progress(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    marks: list[int] = []
    conn = connect()
    migrate(conn)
    rows = [
        {"Name": f"P{i}", "University": "U", "Email": f"p{i}@e.edu"} for i in range(50)
    ]
    n = commit_import(
        conn,
        rows,
        {"name": "Name", "affiliation": "University", "email": "Email"},
        progress=marks.append,
    )
    conn.close()
    assert n == 50
    assert marks[0] >= 1
    assert marks[-1] == 100
    assert any(m >= 50 for m in marks)
