"""CAN-SPAM / cold-email compliance helpers for volume SMTP."""

from __future__ import annotations

import os
import re
from pathlib import Path

# Placeholders that must never ship on a live send.
_PLACEHOLDER_NEEDLES = (
    "Your Postal Address",
    "Your Name",
    "Your University",
    "https://example.com/unsubscribe",
    "example.com/unsubscribe",
)


def postal_address() -> str:
    return (os.environ.get("OUTREACH_POSTAL_ADDRESS") or "").strip()


def unsubscribe_url() -> str:
    return (os.environ.get("OUTREACH_UNSUBSCRIBE_URL") or "").strip()


def signature_name() -> str:
    return (os.environ.get("OUTREACH_SIGNATURE_NAME") or "").strip()


def compliance_ready_for_live_send() -> tuple[bool, str]:
    """Live SMTP requires real postal address + unsubscribe URL (not placeholders)."""
    postal = postal_address()
    unsub = unsubscribe_url()
    name = signature_name()
    if not postal or postal in {"Your Postal Address", "TBD", "TODO"}:
        return False, "Set OUTREACH_POSTAL_ADDRESS to a real physical mailing address before live send."
    if not unsub or "example.com" in unsub.lower():
        return False, "Set OUTREACH_UNSUBSCRIBE_URL to a working unsubscribe URL before live send."
    if not name or name in {"Your Name", "TBD"}:
        return False, "Set OUTREACH_SIGNATURE_NAME before live send."
    return True, ""


def body_has_placeholder_compliance(body: str) -> bool:
    text = body or ""
    return any(n.lower() in text.lower() for n in _PLACEHOLDER_NEEDLES)


def default_suppression_path() -> Path:
    env = (os.environ.get("OUTREACH_SUPPRESSION_LIST") or "").strip()
    if env:
        return Path(env).expanduser()
    root = Path(__file__).resolve().parents[1]
    return root / "data" / "processed" / "suppression_list.txt"


def load_suppression_emails(path: Path | None = None) -> set[str]:
    path = path or default_suppression_path()
    if not path.is_file():
        return set()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        # allow "email" or "email,reason"
        email = raw.split(",", 1)[0].strip().lower()
        if "@" in email:
            out.add(email)
    return out


def is_suppressed(email: str, suppressed: set[str] | None = None) -> bool:
    email = (email or "").strip().lower()
    if not email:
        return True
    bag = suppressed if suppressed is not None else load_suppression_emails()
    return email in bag


def append_suppression(email: str, *, reason: str = "unsubscribe", path: Path | None = None) -> None:
    path = path or default_suppression_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise ValueError("Valid email required")
    existing = load_suppression_emails(path)
    if email in existing:
        return
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{email},{reason}\n")


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def looks_like_email(value: str) -> bool:
    return bool(_EMAIL_RE.match((value or "").strip()))
