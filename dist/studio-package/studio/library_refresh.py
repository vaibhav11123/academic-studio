"""Refresh library from faculty collector and/or a Summer-compatible zip."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from studio.paths import bundled_data_dir
from studio.summer_loader import load_summer_zip


def summer_zip_candidates() -> list[Path]:
    paths = [
        Path(os.environ.get("SUMMER_ZIP", "")),
        Path.home() / "Downloads" / "Summer-2027-research-data-20261122.zip",
        bundled_data_dir() / "Summer-2027-research-data-20261122.zip",
    ]
    return [p for p in paths if p and str(p) != "."]


def reload_summer_zip(conn, zip_path: Path | None = None) -> dict[str, Any]:
    """Load the first available Summer zip (or an explicit path)."""
    if zip_path is not None:
        return load_summer_zip(conn, Path(zip_path))
    for candidate in summer_zip_candidates():
        if candidate.exists():
            return load_summer_zip(conn, candidate)
    raise FileNotFoundError(
        "No Summer zip found. Set SUMMER_ZIP or place the pack under studio/data/bundled/."
    )


def refresh_via_faculty_collect(
    school_id: str,
    *,
    openalex_fallback: Callable[[str | None], Any] | None = None,
    progress: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    """Re-collect one school using the in-app faculty collector (dedupes into SQLite)."""
    from studio.faculty import collect_school

    def _progress(pct: int) -> None:
        if progress:
            progress(pct)

    _progress(5)
    result = collect_school(school_id, openalex_fallback=openalex_fallback)
    _progress(100)
    if isinstance(result, dict):
        return result
    return {"ok": True, "result": result}


def schedule_refresh_job(
    conn,
    *,
    school_id: str | None = None,
    zip_path: str | None = None,
) -> Any:
    """Enqueue a library refresh job through the existing jobs system."""
    from studio.jobs import enqueue

    payload: dict[str, Any] = {}
    if school_id:
        payload["school_id"] = school_id
    if zip_path:
        payload["zip_path"] = zip_path
    return enqueue(conn, "library_refresh", payload)
