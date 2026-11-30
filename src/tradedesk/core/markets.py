from __future__ import annotations

from tradedesk.core.schemas import Market


def canonical_symbol(raw: str) -> str:
    text = raw.upper().replace(" ", "").replace("-", "")
    aliases = {"XAUUSD": "XAU/USD", "GOLD": "XAU/USD", "TVC:GOLD": "XAU/USD"}
    if text in aliases:
        return aliases[text]
    if text.startswith("FX:"):
        text = text[3:]
    if text.startswith("BYBIT:"):
        text = text[6:]
    if "/" in text:
        base, quote = text.split("/", 1)
        if quote in {"USD", "USDT"} or base == "USD" or base == "XAU":
            return f"{base}/{quote}"
        return f"{base}/{quote}"
    if text.endswith("USDT"):
        return f"{text[:-4]}/USDT"
    if len(text) == 6 and text.isalpha():
        return f"{text[:3]}/{text[3:]}"
    return text


def market_of(symbol: str) -> Market:
    symbol = canonical_symbol(symbol)
    if symbol == "XAU/USD":
        return "gold"
    base, _, quote = symbol.partition("/")
    if quote == "USDT" or base in {"BTC", "ETH", "SOL"}:
        return "crypto"
    return "forex"


def currencies(symbol: str) -> set[str]:
    base, _, quote = canonical_symbol(symbol).partition("/")
    if quote == "USDT":
        quote = "USD"
    return {base, quote}


def usd_direction(symbol: str, direction: str) -> str | None:
    """Net USD exposure. LONG XAU/USD is short USD. Crypto USDT follows the quote currency."""
    base, _, quote = canonical_symbol(symbol).partition("/")
    if quote == "USDT":
        quote = "USD"
    if quote == "USD":
        return "short" if direction == "LONG" else "long"
    if base == "USD":
        return "long" if direction == "LONG" else "short"
    return None


def bybit_symbol(symbol: str) -> str:
    return canonical_symbol(symbol).replace("/", "")


def twelve_symbol(symbol: str) -> str:
    return canonical_symbol(symbol)
