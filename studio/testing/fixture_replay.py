"""Live-capture → fixture replay proxy for zero-quota stress tests.

Run one real end-to-end pass per provider to record HTTP responses (including
real 429 / 403 headers) into deterministic fixtures. Stress runners then replay
those fixtures with injected latency and probabilistic faults — no OpenRouter
50/day or OpenAlex $1/day burn.

Live smoke probes stay separate: 1 request per endpoint on ship commits.
Load/stress points at recorded fixtures only.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "live_capture"


@dataclass
class CapturedResponse:
    status: int
    headers: dict[str, str]
    body: Any
    url: str = ""
    elapsed_ms: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "headers": self.headers,
            "body": self.body,
            "url": self.url,
            "elapsed_ms": self.elapsed_ms,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CapturedResponse":
        return cls(
            status=int(data.get("status") or 200),
            headers={str(k): str(v) for k, v in (data.get("headers") or {}).items()},
            body=data.get("body"),
            url=str(data.get("url") or ""),
            elapsed_ms=float(data.get("elapsed_ms") or 0),
        )


@dataclass
class ReplayPolicy:
    """Artificial latency + probabilistic fault injection for stress runs."""

    latency_s: float = 0.0
    fault_rate: float = 0.0  # probability of injecting a 429
    fault_status: int = 429
    fault_body: dict[str, Any] = field(
        default_factory=lambda: {"error": "rate_limited", "reason": "injected"}
    )
    fault_headers: dict[str, str] = field(
        default_factory=lambda: {"Retry-After": "2"}
    )
    seed: int | None = None

    def maybe_fault(self, rng: random.Random) -> CapturedResponse | None:
        if self.fault_rate <= 0:
            return None
        if rng.random() < self.fault_rate:
            return CapturedResponse(
                status=self.fault_status,
                headers=dict(self.fault_headers),
                body=dict(self.fault_body),
                url="injected://fault",
            )
        return None


class ReplayTransport:
    """Drop-in replacement for a thin requests.get/post around recorded fixtures."""

    def __init__(
        self,
        fixtures: dict[str, CapturedResponse],
        *,
        policy: ReplayPolicy | None = None,
        default_key: str = "default",
    ) -> None:
        self.fixtures = fixtures
        self.policy = policy or ReplayPolicy()
        self.default_key = default_key
        self.rng = random.Random(self.policy.seed)
        self.calls: list[str] = []

    def _resolve(self, key: str) -> CapturedResponse:
        fault = self.policy.maybe_fault(self.rng)
        if fault is not None:
            return fault
        if key in self.fixtures:
            return self.fixtures[key]
        if self.default_key in self.fixtures:
            return self.fixtures[self.default_key]
        raise KeyError(f"No fixture for key={key!r}")

    def fetch(self, key: str) -> CapturedResponse:
        self.calls.append(key)
        if self.policy.latency_s > 0:
            time.sleep(self.policy.latency_s)
        return self._resolve(key)


def save_fixture(name: str, response: CapturedResponse, *, directory: Path | None = None) -> Path:
    directory = directory or FIXTURES_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    path.write_text(json.dumps(response.as_dict(), indent=2, ensure_ascii=False) + "\n")
    return path


def load_fixture(name: str, *, directory: Path | None = None) -> CapturedResponse:
    directory = directory or FIXTURES_DIR
    path = directory / f"{name}.json"
    data = json.loads(path.read_text())
    return CapturedResponse.from_dict(data)


def load_all_fixtures(*, directory: Path | None = None) -> dict[str, CapturedResponse]:
    directory = directory or FIXTURES_DIR
    out: dict[str, CapturedResponse] = {}
    if not directory.exists():
        return out
    for path in sorted(directory.glob("*.json")):
        out[path.stem] = CapturedResponse.from_dict(json.loads(path.read_text()))
    return out


def capture_from_requests_response(resp: Any, *, url: str = "") -> CapturedResponse:
    """Build a CapturedResponse from a live requests.Response (one-shot recording)."""
    headers = {str(k): str(v) for k, v in dict(getattr(resp, "headers", {}) or {}).items()}
    body: Any
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = getattr(resp, "text", "")[:8000]
    return CapturedResponse(
        status=int(getattr(resp, "status_code", 0) or 0),
        headers=headers,
        body=body,
        url=url or str(getattr(resp, "url", "") or ""),
        elapsed_ms=float(getattr(getattr(resp, "elapsed", None), "total_seconds", lambda: 0)() or 0)
        * 1000,
    )


def host_key(url: str) -> str:
    host = (urlparse(url).hostname or "unknown").replace(".", "_")
    path = (urlparse(url).path or "/").strip("/").replace("/", "_") or "root"
    return f"{host}__{path}"[:120]


def stress_run(
    transport: ReplayTransport,
    keys: list[str],
    *,
    workers: int = 1,
    on_result: Callable[[str, CapturedResponse], None] | None = None,
) -> dict[str, Any]:
    """Replay fixtures sequentially (or lightly threaded) and summarize outcomes.

    Keep workers low — this is for UI/progress resilience, not DDoS of real APIs.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results: list[CapturedResponse] = []
    started = time.monotonic()

    def _one(k: str) -> CapturedResponse:
        r = transport.fetch(k)
        if on_result:
            on_result(k, r)
        return r

    if workers <= 1:
        for k in keys:
            results.append(_one(k))
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_one, k) for k in keys]
            for fut in as_completed(futs):
                results.append(fut.result())

    elapsed = time.monotonic() - started
    by_status: dict[int, int] = {}
    for r in results:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    return {
        "count": len(results),
        "elapsed_s": round(elapsed, 3),
        "by_status": by_status,
        "calls": list(transport.calls),
    }
