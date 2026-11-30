from __future__ import annotations

from tradedesk.core.markets import market_of
from tradedesk.core.models import SignalRow


def rank_key(row: SignalRow) -> tuple[int, int, float]:
    gold = 0 if row.symbol == "XAU/USD" or market_of(row.symbol) == "gold" else 1
    return (-row.confidence, gold, -row.risk_reward)
