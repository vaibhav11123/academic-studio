"""Per-host token bucket with Retry-After support."""

from __future__ import annotations

import threading
import time
from urllib.parse import urlparse


class TokenBucket:
    def __init__(self, rate: float, capacity: float | None = None) -> None:
        self.rate = max(rate, 0.01)
        self.capacity = capacity if capacity is not None else max(1.0, rate)
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self._lock = threading.Lock()
        self._retry_after_until = 0.0

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self.updated
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.updated = now

    def wait(self, tokens: float = 1.0) -> float:
        """Block until tokens available. Returns seconds slept."""
        slept = 0.0
        while True:
            with self._lock:
                now = time.monotonic()
                if now < self._retry_after_until:
                    delay = self._retry_after_until - now
                else:
                    self._refill()
                    if self.tokens >= tokens:
                        self.tokens -= tokens
                        return slept
                    delay = (tokens - self.tokens) / self.rate
            time.sleep(delay)
            slept += delay

    def honor_retry_after(self, seconds: float) -> None:
        with self._lock:
            self._retry_after_until = max(
                self._retry_after_until, time.monotonic() + max(0.0, seconds)
            )


_BUCKETS: dict[str, TokenBucket] = {}
_BUCKETS_LOCK = threading.Lock()

# Default rates (requests per second) by host.
# OpenAlex search/list needs sequential pacing (capacity 1) — parallel bursts
# 429 even below the documented per-second ceiling, and new keys drip $0.10/5min.
_DEFAULT_RATES: dict[str, float] = {
    "api.openalex.org": 1.0,
    "api.semanticscholar.org": 1.0,
    "sparql.dblp.org": 2.0,
    "api.ror.org": 2.0,
    "api.nsf.gov": 2.0,
    "api.reporter.nih.gov": 1.0,
    "api.openaire.eu": 2.0,
    "api.unpaywall.org": 2.0,
    "api.core.ac.uk": 1.0,
    "export.arxiv.org": 1.0 / 3.0,
    "api.crossref.org": 5.0,
    "api.opencitations.net": 2.0,
}


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def bucket_for(host_or_url: str, *, rate: float | None = None) -> TokenBucket:
    host = host_of(host_or_url) if "://" in host_or_url else host_or_url.lower()
    with _BUCKETS_LOCK:
        b = _BUCKETS.get(host)
        if b is None:
            r = rate if rate is not None else _DEFAULT_RATES.get(host, 2.0)
            # Capacity 1 forces one-in-flight sequential behaviour for OpenAlex
            cap = 1.0 if host == "api.openalex.org" else None
            b = TokenBucket(r, capacity=cap)
            _BUCKETS[host] = b
        return b


def wait_host(url: str, tokens: float = 1.0) -> float:
    return bucket_for(url).wait(tokens)


def honor_retry_after(url: str, seconds: float) -> None:
    bucket_for(url).honor_retry_after(seconds)


def parse_retry_after(header: str | None) -> float | None:
    if not header:
        return None
    try:
        return float(header.strip())
    except ValueError:
        return None


def sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)
