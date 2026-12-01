"""Deriv public WebSocket guard (ADR-008): MARKET DATA ONLY.

Every Deriv request W.A.R.P builds must pass `validate_request` before it is sent. Only read-only market-data
message types are allowed; trading, account, cashier and authorization calls (buy, sell, proposal, OTP, ...) are
refused even if a future caller tries them. The connection target is pinned to the unauthenticated public endpoint,
and the DERIV_API_TOKEN / DERIV_APP_ID settings are intentionally unused (the token sees a REAL account).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

DERIV_PUBLIC_WS_URL: Final = "wss://api.derivws.com/trading/v1/options/ws/public"

# Read-only market-data calls. `ticks_history` is limited further to candles below.
ALLOWED_MESSAGE_TYPES: Final = frozenset({"ticks_history", "active_symbols", "forget", "forget_all", "ping", "time"})

# Explicit deny list (defense in depth on top of the allowlist): trading, contracts, account, auth, cashier.
FORBIDDEN_MESSAGE_TYPES: Final = frozenset(
    {
        "buy",
        "sell",
        "proposal",
        "proposal_open_contract",
        "buy_contract_for_multiple_accounts",
        "sell_contract_for_multiple_accounts",
        "sell_expired",
        "cancel",
        "contract_update",
        "contract_update_history",
        "authorize",
        "logout",
        "otp",
        "api_token",
        "app_register",
        "balance",
        "portfolio",
        "profit_table",
        "statement",
        "transaction",
        "cashier",
        "paymentagent_transfer",
        "paymentagent_withdraw",
        "transfer_between_accounts",
        "topup_virtual",
        "new_account_real",
        "new_account_virtual",
        "set_account_currency",
        "mt5_new_account",
        "mt5_deposit",
        "mt5_withdrawal",
        "p2p_order_create",
    }
)

CANDLE_GRANULARITIES: Final = frozenset({60, 120, 180, 300, 600, 900, 1800, 3600, 7200, 14400, 28800, 86400})
FX_SYMBOL: Final = re.compile(r"^frx[A-Z]{6}$")  # frxXAUUSD, frxEURUSD, ...
MAX_CANDLES: Final = 5000


class DerivForbiddenRequestError(ValueError):
    """A Deriv request outside the market-data allowlist. Never retried, never sent."""


def validate_url(url: str) -> str:
    if url != DERIV_PUBLIC_WS_URL:
        raise DerivForbiddenRequestError("Deriv connections are pinned to the public market-data endpoint")
    return url


def validate_request(message: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of an allowed market-data request; raise DerivForbiddenRequestError otherwise."""
    keys = set(message)
    forbidden = keys & FORBIDDEN_MESSAGE_TYPES
    if forbidden:
        raise DerivForbiddenRequestError(f"forbidden Deriv message type(s): {sorted(forbidden)} (market data only)")
    kinds = keys & ALLOWED_MESSAGE_TYPES
    if len(kinds) != 1:
        raise DerivForbiddenRequestError("a Deriv request must carry exactly one allowed market-data message type")
    (kind,) = kinds
    if kind == "ticks_history":
        _validate_candles(message)
    return dict(message)


def _validate_candles(message: Mapping[str, Any]) -> None:
    symbol = message["ticks_history"]
    if not isinstance(symbol, str) or not FX_SYMBOL.match(symbol):
        raise DerivForbiddenRequestError("ticks_history is limited to frx* FX/XAU symbols")
    if message.get("style") != "candles":
        raise DerivForbiddenRequestError("ticks_history must use style=candles")
    if message.get("granularity") not in CANDLE_GRANULARITIES:
        raise DerivForbiddenRequestError("unsupported candle granularity (60..86400 s)")
    count = message.get("count", 1)
    if not isinstance(count, int) or not 1 <= count <= MAX_CANDLES:
        raise DerivForbiddenRequestError(f"count must be 1..{MAX_CANDLES}")


def candles_request(symbol: str, granularity: int, count: int = 500, end: str = "latest") -> dict[str, Any]:
    """Build a validated `ticks_history` candles request (the only data request M2 needs)."""
    return validate_request(
        {"ticks_history": symbol, "style": "candles", "granularity": granularity, "count": count, "end": end}
    )
