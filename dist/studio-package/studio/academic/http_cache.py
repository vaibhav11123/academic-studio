"""SQLite HTTP response cache (ETag + TTL) for academic providers."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from typing import Any


def url_hash(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS academic_http_cache (
            url_hash TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            etag TEXT,
            body BLOB,
            status_code INTEGER,
            fetched_at REAL NOT NULL,
            expires_at REAL NOT NULL
        )
        """
    )


def get(
    conn: sqlite3.Connection,
    url: str,
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    ensure_table(conn)
    h = url_hash(url)
    row = conn.execute(
        "SELECT * FROM academic_http_cache WHERE url_hash = ?", (h,)
    ).fetchone()
    if row is None:
        return None
    data = dict(row)
    ts = now if now is not None else time.time()
    if data["expires_at"] < ts:
        return None
    return data


def set(
    conn: sqlite3.Connection,
    url: str,
    *,
    body: bytes | str | None,
    etag: str | None = None,
    status_code: int | None = None,
    ttl_s: float = 86400.0,
    now: float | None = None,
) -> None:
    ensure_table(conn)
    ts = now if now is not None else time.time()
    raw = body if isinstance(body, (bytes, type(None))) else body.encode("utf-8")
    conn.execute(
        """
        INSERT INTO academic_http_cache(url_hash, url, etag, body, status_code, fetched_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url_hash) DO UPDATE SET
            url = excluded.url,
            etag = excluded.etag,
            body = excluded.body,
            status_code = excluded.status_code,
            fetched_at = excluded.fetched_at,
            expires_at = excluded.expires_at
        """,
        (url_hash(url), url, etag, raw, status_code, ts, ts + ttl_s),
    )


def get_etag(conn: sqlite3.Connection, url: str) -> str | None:
    ensure_table(conn)
    row = conn.execute(
        "SELECT etag, expires_at FROM academic_http_cache WHERE url_hash = ?",
        (url_hash(url),),
    ).fetchone()
    if row is None:
        return None
    return row["etag"]


def invalidate(conn: sqlite3.Connection, url: str) -> None:
    ensure_table(conn)
    conn.execute(
        "DELETE FROM academic_http_cache WHERE url_hash = ?", (url_hash(url),)
    )
