"""Trade proposal contract (§6). R:R is always computed here by the backend, never accepted from a model."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, model_validator

from warp.contracts.base import (
    ContractModel,
    Market,
    Price,
    PriceZone,
    Ref,
    SchemaVersion,
    ShortText,
    Side,
    Symbol,
    Timeframe,
    UtcDatetime,
)

RR_QUANT = Decimal("0.01")


class EntryType(StrEnum):
    MARKET = "MARKET"
    LIMIT_ZONE = "LIMIT_ZONE"


class ValidationStatus(StrEnum):
    PENDING = "PENDING"
    PASSED = "PASSED"
    FAILED = "FAILED"


def compute_risk_reward(side: Side, entry: Decimal, stop_loss: Decimal, take_profits: list[Decimal]) -> list[Decimal]:
    """Reward/risk per take-profit from a reference entry, rounded half-even to 0.01. Pure and deterministic."""
    risk = entry - stop_loss if side is Side.LONG else stop_loss - entry
    if risk <= 0:
        raise ValueError("stop loss must be on the losing side of the entry")
    out: list[Decimal] = []
    for tp in take_profits:
        reward = tp - entry if side is Side.LONG else entry - tp
        if reward <= 0:
            raise ValueError("take profit must be on the winning side of the entry")
        out.append((reward / risk).quantize(RR_QUANT, rounding=ROUND_HALF_EVEN))
    return out


def check_geometry(side: Side, zone: PriceZone, stop_loss: Decimal, take_profits: list[Decimal]) -> None:
    """Long: SL < zone.low and TPs ascending above zone.high. Short: the mirror image."""
    if side is Side.LONG:
        if not stop_loss < zone.low:
            raise ValueError("LONG stop loss must be below the entry zone")
        if any(tp <= zone.high for tp in take_profits):
            raise ValueError("LONG take profits must be above the entry zone")
        if take_profits != sorted(take_profits):
            raise ValueError("LONG take profits must be ascending")
    else:
        if not stop_loss > zone.high:
            raise ValueError("SHORT stop loss must be above the entry zone")
        if any(tp >= zone.low for tp in take_profits):
            raise ValueError("SHORT take profits must be below the entry zone")
        if take_profits != sorted(take_profits, reverse=True):
            raise ValueError("SHORT take profits must be descending")
    if len(set(take_profits)) != len(take_profits):
        raise ValueError("take profits must be distinct")


class TradeProposal(ContractModel):
    """A candidate signal's levels. It deliberately has no R:R field: extra fields are rejected."""

    proposal_id: UUID
    signal_id: UUID
    schema_version: SchemaVersion = "1.0"
    instrument: Symbol
    market: Market
    side: Side
    timeframe: Timeframe
    setup: ShortText
    strategy_version: Ref
    entry_type: EntryType
    entry_zone: PriceZone
    stop_loss: Price
    take_profits: Annotated[list[Price], Field(min_length=1, max_length=3)]
    source_snapshot_ids: Annotated[list[Ref], Field(min_length=1, max_length=20)]
    snapshot_as_of: UtcDatetime
    valid_from: UtcDatetime
    valid_until: UtcDatetime
    invalidation_conditions: Annotated[list[ShortText], Field(min_length=1, max_length=10)]
    proposed_risk_pct: Annotated[Decimal, Field(gt=0, le=5, decimal_places=4)] | None = None
    agent_run_id: UUID
    rationale: Annotated[str, Field(min_length=1, max_length=2000)]
    validation_status: ValidationStatus = ValidationStatus.PENDING

    @model_validator(mode="after")
    def _levels_and_window(self) -> TradeProposal:
        check_geometry(self.side, self.entry_zone, self.stop_loss, list(self.take_profits))
        if self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        if self.snapshot_as_of > self.valid_from:
            raise ValueError("snapshot_as_of cannot be later than valid_from")
        return self

    def risk_reward(self) -> list[Decimal]:
        """Backend R:R per TP, measured from the entry-zone midpoint."""
        return compute_risk_reward(self.side, self.entry_zone.mid, self.stop_loss, list(self.take_profits))
