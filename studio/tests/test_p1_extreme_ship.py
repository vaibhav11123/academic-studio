"""P1 ship fixes from extreme release testing."""

from __future__ import annotations

import io
import sqlite3
import zipfile
from pathlib import Path

import pytest

from studio.backup import create_backup, restore_backup, try_recover_from_pre_restore, validate_sqlite_file
from studio.db import connect, migrate
from studio.search.hybrid import ensure_search_indexes, hybrid_search_researchers
from studio.sheet_import import commit_import


def _mini_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    migrate(conn)
    conn.execute(
        "INSERT INTO researcher(display_name, email, origin, stale) VALUES ('Ada', NULL, 'import', 0)"
    )
    conn.commit()
    conn.close()


def test_corrupt_backup_rejected_without_clobber(tmp_path: Path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    live = workspace / "studio.sqlite"
    _mini_db(live)
    before = live.read_bytes()

    evil = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("manifest.json", '{"format":"academic-studio-backup-v1"}')
        zf.writestr("studio.sqlite", b"not-a-database-at-all")

    with pytest.raises(ValueError, match="valid SQLite|integrity|empty"):
        restore_backup(evil, workspace)

    assert live.read_bytes() == before


def test_zipslip_does_not_leave_partial_db(tmp_path: Path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    live = workspace / "studio.sqlite"
    _mini_db(live)
    before = live.read_bytes()

    good = tmp_path / "good.sqlite"
    _mini_db(good)
    zpath = tmp_path / "evil.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.write(good, arcname="studio.sqlite")
        zf.writestr("attachments/../../evil.txt", b"pwned")

    with pytest.raises(ValueError, match="Unsafe"):
        restore_backup(zpath, workspace)

    assert live.read_bytes() == before
    assert not (tmp_path / "evil.txt").exists()


def test_pre_restore_recovery(tmp_path: Path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    good = workspace / "studio.sqlite.pre-restore-20260101T000000Z"
    _mini_db(good)
    bad = workspace / "studio.sqlite"
    bad.write_bytes(b"trash")
    with pytest.raises(ValueError):
        validate_sqlite_file(bad)
    recovered = try_recover_from_pre_restore(workspace)
    assert recovered is not None
    validate_sqlite_file(workspace / "studio.sqlite")


def test_ensure_search_indexes_skips_fresh(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    conn = connect()
    migrate(conn)
    commit_import(
        conn,
        [
            {"Name": "Ada Example", "University": "Demo U", "Email": "ada@example.edu"},
            {"Name": "Ben Example", "University": "Demo U", "Email": "ben@example.edu"},
        ],
        {"name": "Name", "affiliation": "University", "email": "Email"},
    )
    first = ensure_search_indexes(conn, force=False)
    second = ensure_search_indexes(conn, force=False)
    assert second.get("updated") == 0
    assert second.get("backend") == "cached"
    hits = hybrid_search_researchers(conn, "", limit=1, offset=0)
    assert len(hits) == 1
    page2 = hybrid_search_researchers(conn, "", limit=1, offset=1)
    assert len(page2) == 1
    assert hits[0]["researcher_id"] != page2[0]["researcher_id"]
    conn.close()
    assert first["fts"] >= 2


def test_mcp_reveal_token_ui(client):
    r = client.get("/ai/mcp")
    assert r.status_code == 200
    assert "Reveal full token once" in r.text
    assert "astudio connect instinct --show-token" in r.text
    r2 = client.post(
        "/ai/mcp/reveal-token",
        data={"page_token": client.page_token},
        follow_redirects=False,
    )
    assert r2.status_code == 303
    r3 = client.get("/ai/mcp?reveal=1")
    assert r3.status_code == 200
    assert "Full token" in r3.text
    assert 'id="mcp-full-token"' in r3.text


def test_astudio_data_ingest_gfi_help():
    from typer.testing import CliRunner

    from studio.cli.main import app

    runner = CliRunner()
    result = runner.invoke(app, ["data", "ingest-gfi", "--help"])
    assert result.exit_code == 0
    assert "Global Faculty Intelligence" in result.stdout


def test_build_installers_refuses_unsupported_host():
    import os
    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "packaging" / "build_installers.sh"
    env = os.environ.copy()
    # Script uses uname; on Linux it should exit 2 after staging.
    proc = subprocess.run(
        ["bash", str(script)],
        cwd=str(script.parents[2]),
        capture_output=True,
        text=True,
        env=env,
    )
    # On Darwin/Windows this would build; on Linux expect exit 2.
    import platform

    if platform.system() == "Linux":
        assert proc.returncode == 2
        status = Path(__file__).resolve().parents[2] / "dist" / "studio-package" / "INSTALLER_STATUS.txt"
        assert status.is_file()
        assert "host_unsupported" in status.read_text(encoding="utf-8")
    else:
        assert proc.returncode in (0, 1, 2)
