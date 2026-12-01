"""Studio ops: LinkedIn bridge scrape + volume SMTP campaign.

Volume SMTP is available from Campaign with an explicit confirm + dry-run default.
LinkedIn password scrape is opt-in via STUDIO_ENABLE_LINKEDIN_SCRAPE=1 (ToS risk).
Cloud agents should still only *trigger* these when the user asks.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from studio.paths import REPO_ROOT
from studio.secrets_store import get_secret, set_secret

Progress = Callable[[int], None]


def _env_flag(name: str, default: bool = False) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return default


def linkedin_scrape_enabled() -> bool:
    """LinkedIn credential scrape is off by default (platform ToS / account risk)."""
    return _env_flag("STUDIO_ENABLE_LINKEDIN_SCRAPE", default=False)


def volume_smtp_enabled() -> bool:
    """Volume SMTP queue is on when HR planner is on (confirm still required to send)."""
    raw = (os.environ.get("STUDIO_ENABLE_HR_PLANNER") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True


def save_linkedin_credentials(email: str, password: str) -> None:
    if not linkedin_scrape_enabled():
        raise RuntimeError(
            "LinkedIn scrape is disabled. Set STUDIO_ENABLE_LINKEDIN_SCRAPE=1 only if "
            "you accept LinkedIn’s terms and account-ban risk."
        )
    email = (email or "").strip()
    password = (password or "").strip()
    if not email or not password:
        raise ValueError("LinkedIn email and password are required")
    set_secret("LINKEDIN_EMAIL", email)
    set_secret("LINKEDIN_PASSWORD", password)


def save_smtp_credentials(email: str, password: str) -> None:
    email = (email or "").strip()
    password = (password or "").strip()
    if not email or not password:
        raise ValueError("Sender email and app password are required")
    set_secret("SENDER_EMAIL", email)
    set_secret("SENDER_PASSWORD", password)


def linkedin_creds_present() -> bool:
    return bool(
        (get_secret("LINKEDIN_EMAIL") or os.environ.get("LINKEDIN_EMAIL"))
        and (get_secret("LINKEDIN_PASSWORD") or os.environ.get("LINKEDIN_PASSWORD"))
    )


def smtp_creds_present() -> bool:
    email = get_secret("SENDER_EMAIL") or os.environ.get("SENDER_EMAIL")
    password = get_secret("SENDER_PASSWORD") or os.environ.get("SENDER_PASSWORD")
    if not email or not password:
        return False
    if password == "YOUR_GENERATED_APP_PASSWORD":
        return False
    return True


def _env_with_secrets(**extra: str) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("LINKEDIN_EMAIL", "LINKEDIN_PASSWORD", "SENDER_EMAIL", "SENDER_PASSWORD"):
        val = get_secret(key) or env.get(key)
        if val:
            env[key] = val
    for k, v in extra.items():
        if v is not None:
            env[k] = str(v)
    return env


def run_linkedin_scrape(
    *,
    company: str,
    progress: Progress | None = None,
    timeout_sec: int = 600,
) -> dict[str, Any]:
    """Run StaffSpy ingest for one company, then leave CSV for Studio import."""
    if not linkedin_scrape_enabled():
        raise RuntimeError(
            "LinkedIn scrape is disabled (STUDIO_ENABLE_LINKEDIN_SCRAPE). "
            "Password-based scraping violates LinkedIn’s terms — leave this off for public builds."
        )
    company = (company or "").strip()
    if not company:
        raise ValueError("Company name required")
    if not linkedin_creds_present():
        raise RuntimeError(
            "LinkedIn credentials missing — save them on Expand library or set LINKEDIN_EMAIL / LINKEDIN_PASSWORD"
        )
    script = REPO_ROOT / "scraper_bridge" / "staffspy_ingest.py"
    if not script.is_file():
        raise FileNotFoundError(str(script))
    if progress:
        progress(10)
    env = _env_with_secrets(
        SAFE_SINGLE_COMPANY_MODE="1",
        SAFE_COMPANY_NAME=company,
        PRODUCTION_MODE="0",
        STUDIO_SCRAPE_COMPANY=company,
    )
    py = Path(sys.executable)
    proc = subprocess.run(
        [str(py), str(script)],
        cwd=str(REPO_ROOT / "scraper_bridge"),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
    )
    if progress:
        progress(90)
    out = {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "company": company,
        "stdout_tail": (proc.stdout or "")[-2000:],
        "stderr_tail": (proc.stderr or "")[-2000:],
        "staging_csv": str(REPO_ROOT / "scraper_bridge" / "staffspy_new_leads_staging.csv"),
    }
    if proc.returncode != 0:
        raise RuntimeError(
            f"LinkedIn scrape failed (exit {proc.returncode}). "
            f"{(proc.stderr or proc.stdout or '')[-400:]}"
        )
    if progress:
        progress(100)
    return out


def run_volume_smtp(
    *,
    stage: str = "INITIAL_SEND",
    test_mode: bool = True,
    progress: Progress | None = None,
    timeout_sec: int = 900,
) -> dict[str, Any]:
    """Run outreach.campaign for the master CSV through Studio.

    ``test_mode=True`` (default) is a dry-run: no SMTP. Live sends require the
    planner confirm step to pass ``test_mode=False``.
    """
    stage = (stage or "INITIAL_SEND").strip()
    if stage not in {"INITIAL_SEND", "FOLLOW_UP_1", "FOLLOW_UP_2"}:
        raise ValueError(f"Unknown stage: {stage}")
    if not test_mode and not smtp_creds_present():
        raise RuntimeError(
            "SMTP credentials missing — save sender email/app password on Campaign "
            "or set SENDER_EMAIL / SENDER_PASSWORD"
        )
    if progress:
        progress(10)
    env = _env_with_secrets(
        CAMPAIGN_STAGE=stage,
        STUDIO_CAMPAIGN_STAGE=stage,
        STUDIO_CAMPAIGN_TEST_MODE="1" if test_mode else "0",
    )
    runner = REPO_ROOT / "studio" / "run_volume_campaign.py"
    py = Path(sys.executable)
    proc = subprocess.run(
        [str(py), str(runner), "--stage", stage]
        + (["--test-mode"] if test_mode else ["--live"]),
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
    )
    if progress:
        progress(95)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Volume SMTP failed (exit {proc.returncode}). "
            f"{(proc.stderr or proc.stdout or '')[-400:]}"
        )
    if progress:
        progress(100)
    return {
        "ok": True,
        "stage": stage,
        "test_mode": test_mode,
        "stdout_tail": (proc.stdout or "")[-2000:],
    }


def ops_status() -> dict[str, Any]:
    li_on = linkedin_scrape_enabled()
    smtp_on = volume_smtp_enabled()
    return {
        "linkedin_scrape": "available" if li_on else "disabled_tos",
        "volume_smtp": "available" if smtp_on else "disabled",
        "linkedin_creds": linkedin_creds_present(),
        "smtp_creds": smtp_creds_present(),
        "hr_planner": "always_on" if smtp_on else "off",
        "linkedin_scrape_enabled": li_on,
        "volume_smtp_enabled": smtp_on,
    }
