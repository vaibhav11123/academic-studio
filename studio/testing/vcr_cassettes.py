"""VCR.py live-capture → cassette helpers (pytest-recording compatible).

Fixtures are only created from real HTTP responses (or from previously
live-captured JSON under tests/fixtures/live_capture/). Stress/load tests
replay cassettes offline — never burn OpenRouter 50/day or OpenAlex $1/day.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from studio.testing.fixture_replay import CapturedResponse, FIXTURES_DIR, load_all_fixtures

CASSETTES_DIR = Path(__file__).resolve().parents[1] / "tests" / "cassettes"


def _body_string(body: Any) -> str:
    if body is None:
        return ""
    if isinstance(body, (dict, list)):
        return json.dumps(body, ensure_ascii=False)
    return str(body)


def captured_to_vcr_interaction(captured: CapturedResponse) -> dict[str, Any]:
    """Convert one live-captured response into a VCR.py interaction dict."""
    headers = {k: [v] for k, v in (captured.headers or {}).items()}
    # Ensure Content-Type for JSON bodies
    if "Content-Type" not in headers and "content-type" not in {k.lower() for k in headers}:
        headers["Content-Type"] = ["application/json"]
    return {
        "request": {
            "method": "GET",
            "uri": captured.url or "https://example.invalid/",
            "body": None,
            "headers": {},
        },
        "response": {
            "status": {"code": int(captured.status), "message": "OK" if captured.status < 400 else "ERR"},
            "headers": headers,
            "body": {"string": _body_string(captured.body)},
        },
    }


def write_cassette_from_captures(
    name: str,
    captures: list[CapturedResponse],
    *,
    directory: Path | None = None,
) -> Path:
    directory = directory or CASSETTES_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.yaml"
    doc = {
        "version": 1,
        "interactions": [captured_to_vcr_interaction(c) for c in captures],
    }
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def sync_live_capture_fixtures_to_cassettes(
    *,
    source: Path | None = None,
    dest: Path | None = None,
) -> list[Path]:
    """Promote live_capture JSON (from a real pass) into VCR YAML cassettes."""
    source = source or FIXTURES_DIR
    dest = dest or CASSETTES_DIR
    fixtures = load_all_fixtures(directory=source)
    written: list[Path] = []
    for name, cap in fixtures.items():
        written.append(write_cassette_from_captures(name, [cap], directory=dest))
    # Combined research smoke cassette for multi-call replay
    research = [
        fixtures[k]
        for k in (
            "openalex_author_ok",
            "crossref_work_ok",
            "openalex_account_warming_429",
            "openalex_key_not_activated",
        )
        if k in fixtures
    ]
    if research:
        written.append(
            write_cassette_from_captures("research_live_smoke", research, directory=dest)
        )
    return written


def load_cassette(name: str, *, directory: Path | None = None) -> dict[str, Any]:
    directory = directory or CASSETTES_DIR
    path = directory / f"{name}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def cassette_statuses(name: str, *, directory: Path | None = None) -> list[int]:
    doc = load_cassette(name, directory=directory)
    out: list[int] = []
    for inter in doc.get("interactions") or []:
        code = ((inter.get("response") or {}).get("status") or {}).get("code")
        if code is not None:
            out.append(int(code))
    return out


def vcr_config() -> dict[str, Any]:
    """Shared VCR kwargs for pytest-recording / manual use_cassette."""
    return {
        "record_mode": "none",  # CI default: replay only; use --record-mode=once to capture
        "filter_headers": [
            "authorization",
            "x-api-key",
            "cookie",
            "set-cookie",
        ],
        "decode_compressed_response": True,
        "match_on": ["method", "scheme", "host", "port", "path", "query"],
    }
