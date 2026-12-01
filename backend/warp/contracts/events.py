"""Candidate event contract (§6): a persisted screening/alert event that may become a signal."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from warp.contracts.base import ContractModel, DirectionHint, Market, SchemaVersion, Symbol, Timeframe, UtcDatetime


class EventSource(StrEnum):
    TRADINGVIEW = "TRADINGVIEW"  # alert webhook (§4)
    TRADINGVIEW_SCANNER = "TRADINGVIEW_SCANNER"  # public scanner exception (ADR-002)
    BINANCE = "BINANCE"  # public klines fallback for crypto (ADR-002)
    MARKET_DATA_ADAPTER = "MARKET_DATA_ADAPTER"  # vendor adapter (vendor pending, §17)


class EventType(StrEnum):
    SETUP_CANDIDATE = "SETUP_CANDIDATE"
    SCREENER_HIT = "SCREENER_HIT"


class CandidateEvent(ContractModel):
    """Structural record only; prices and indicator values never travel in this event (§6)."""

    event_id: UUID
    source: EventSource
    symbol: Symbol
    market: Market
    timeframe: Timeframe
    event_type: EventType
    direction_hint: DirectionHint
    event_timestamp: UtcDatetime
    received_timestamp: UtcDatetime
    payload_version: SchemaVersion = "1.0"
