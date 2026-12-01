"""Thin runner so Studio can set stage / test mode without editing outreach/config.py."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run volume SMTP campaign from Studio")
    parser.add_argument(
        "--stage",
        default=os.environ.get("STUDIO_CAMPAIGN_STAGE") or "INITIAL_SEND",
        choices=["INITIAL_SEND", "FOLLOW_UP_1", "FOLLOW_UP_2"],
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--test-mode",
        action="store_true",
        help="Dry-run: preview messages, never open SMTP",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Production send (requires credentials + operator confirm in UI)",
    )
    args = parser.parse_args()

    env_test = (os.environ.get("STUDIO_CAMPAIGN_TEST_MODE") or "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if args.live:
        test_mode = False
    elif args.test_mode:
        test_mode = True
    else:
        test_mode = env_test

    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from outreach import config

    config.CAMPAIGN_STAGE = args.stage
    config.TEST_MODE = bool(test_mode)
    if os.environ.get("SENDER_EMAIL"):
        config.SENDER_EMAIL = os.environ["SENDER_EMAIL"]
    if os.environ.get("SENDER_PASSWORD"):
        config.SENDER_PASSWORD = os.environ["SENDER_PASSWORD"]

    from outreach.campaign import run_campaign

    run_campaign()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
