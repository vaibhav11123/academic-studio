"""Workspace backup / restore (SQLite + attachments + drafts zip)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path

BACKUP_FORMAT = "academic-studio-backup-v1"


def create_backup(workspace: Path, dest_dir: Path | None = None) -> Path:
    dest_dir = dest_dir or (workspace / "backups")
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = dest_dir / f"studio-backup-{stamp}.zip"
    db_file = workspace / "studio.sqlite"
    meta = {
        "created_at": stamp,
        "format": BACKUP_FORMAT,
        "includes": ["studio.sqlite", "attachments/", "manifest.json"],
    }
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(meta, indent=2))
        if db_file.is_file():
            # Snapshot via SQLite backup API for consistency
            snap = dest_dir / f".snap-{stamp}.sqlite"
            src = sqlite3.connect(str(db_file))
            dst = sqlite3.connect(str(snap))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            zf.write(snap, arcname="studio.sqlite")
            snap.unlink(missing_ok=True)
        att = workspace / "attachments"
        if att.is_dir():
            for p in att.rglob("*"):
                if p.is_file():
                    zf.write(p, arcname=str(Path("attachments") / p.relative_to(att)))
    return out


def _safe_member_path(workspace: Path, member_name: str) -> Path:
    """Resolve a zip member under workspace; reject ZipSlip / absolute paths."""
    if member_name.startswith("/") or member_name.startswith("\\") or ".." in Path(member_name).parts:
        raise ValueError(f"Unsafe backup member path: {member_name}")
    target = (workspace / member_name).resolve()
    root = workspace.resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Unsafe backup member path: {member_name}") from exc
    return target


# Core tables that identify an Academic Studio workspace DB (SCHEMA_V1+).
STUDIO_REQUIRED_TABLES = (
    "schema_migrations",
    "applicant",
    "researcher",
    "opportunity",
    "job",
    "settings",
    "draft",
)


def validate_sqlite_file(path: Path) -> None:
    """Reject non-SQLite or integrity-failed databases before they replace live state."""
    if not path.is_file() or path.stat().st_size < 100:
        raise ValueError("Backup database is missing or empty")
    header = path.read_bytes()[:16]
    if not header.startswith(b"SQLite format 3"):
        raise ValueError("Backup database is not a valid SQLite file")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            raise ValueError(f"Backup database failed integrity check: {row[0] if row else 'unknown'}")
        conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchall()
    finally:
        conn.close()


def validate_studio_database(path: Path) -> None:
    """Require a real Academic Studio schema — plain SQLite integrity is not enough."""
    validate_sqlite_file(path)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        missing = [t for t in STUDIO_REQUIRED_TABLES if t not in names]
        if missing:
            raise ValueError(
                "Not an Academic Studio database (missing tables: "
                + ", ".join(missing)
                + ")"
            )
        ver_row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        ver = ver_row[0] if ver_row else None
        if ver is None or int(ver) < 1:
            raise ValueError("Not an Academic Studio database (schema_migrations empty)")
    finally:
        conn.close()


def _clear_sqlite_sidecars(db_file: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        Path(str(db_file) + suffix).unlink(missing_ok=True)


def try_recover_from_pre_restore(workspace: Path) -> Path | None:
    """If live DB is corrupt, restore the newest validated pre-restore copy."""
    db_file = workspace / "studio.sqlite"
    candidates = sorted(workspace.glob("studio.sqlite.pre-restore-*"), reverse=True)
    for cand in candidates:
        try:
            validate_studio_database(cand)
        except ValueError:
            continue
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        if db_file.exists():
            quarantine = workspace / f"studio.sqlite.corrupt-{stamp}"
            try:
                os.replace(db_file, quarantine)
            except OSError:
                shutil.copy2(db_file, quarantine)
                db_file.unlink(missing_ok=True)
        _clear_sqlite_sidecars(db_file)
        shutil.copy2(cand, db_file)
        return cand
    return None


def restore_backup(zip_path: Path, workspace: Path) -> None:
    """Validate the backup in a staging area, then swap with rollback on failure."""
    workspace.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    staging = workspace / f".restore-staging-{stamp}"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)

    db_file = workspace / "studio.sqlite"
    pre_restore: Path | None = None
    swapped = False

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt backup zip member: {bad}")
            names = zf.namelist()
            if "manifest.json" in names:
                try:
                    meta = json.loads(zf.read("manifest.json").decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError("Backup manifest.json is not valid JSON") from exc
                fmt = meta.get("format")
                if fmt and fmt != BACKUP_FORMAT:
                    raise ValueError(f"Unsupported backup format: {fmt}")

            db_name = "studio.sqlite" if "studio.sqlite" in names else (
                "studio.sqlite3" if "studio.sqlite3" in names else None
            )
            if db_name is None:
                raise ValueError("Backup missing studio.sqlite")

            # Reject ZipSlip before touching the live workspace.
            attachment_names = [
                n for n in names if n.startswith("attachments/") and not n.endswith("/")
            ]
            for name in attachment_names:
                _safe_member_path(workspace, name)

            staged_db = staging / "studio.sqlite"
            with zf.open(db_name) as src, open(staged_db, "wb") as dst:
                shutil.copyfileobj(src, dst)
            validate_studio_database(staged_db)

            for name in attachment_names:
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)

        if db_file.exists():
            pre_restore = workspace / f"studio.sqlite.pre-restore-{stamp}"
            shutil.copy2(db_file, pre_restore)

        _clear_sqlite_sidecars(db_file)
        os.replace(staged_db, db_file)
        swapped = True

        staged_att = staging / "attachments"
        if staged_att.is_dir():
            live_att = workspace / "attachments"
            live_att.mkdir(parents=True, exist_ok=True)
            for p in staged_att.rglob("*"):
                if not p.is_file():
                    continue
                rel = p.relative_to(staged_att)
                dest = _safe_member_path(workspace, str(Path("attachments") / rel))
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
    except Exception:
        if swapped and pre_restore is not None and pre_restore.is_file():
            try:
                _clear_sqlite_sidecars(db_file)
                os.replace(pre_restore, db_file)
            except OSError:
                try:
                    shutil.copy2(pre_restore, db_file)
                except OSError:
                    pass
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
