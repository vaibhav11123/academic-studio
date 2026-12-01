"""Academic intelligence layer — contribution, lookalike, strategy, reply, follow-ups.

Outreach is one surface of Academic Studio, not the product itself.
"""

from studio.intelligence.contribution import suggest_contributions
from studio.intelligence.followups import compose_value_followup, followup_plan
from studio.intelligence.lookalike import lookalike_researchers
from studio.intelligence.reply_actions import classify_reply
from studio.intelligence.strategies import STRATEGY_CATALOG, describe_strategy

__all__ = [
    "suggest_contributions",
    "lookalike_researchers",
    "classify_reply",
    "compose_value_followup",
    "followup_plan",
    "STRATEGY_CATALOG",
    "describe_strategy",
]
