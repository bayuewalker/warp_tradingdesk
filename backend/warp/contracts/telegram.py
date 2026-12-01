"""Telegram outbox message (§9): the MVP's primary output, a ranked signal (ADR-005)."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from warp.contracts.agents import CONFIDENCE_TYPE, ConfidenceType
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
from warp.contracts.proposal import check_geometry, compute_risk_reward


class ConfidenceLabel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


def confidence_label(score: int) -> ConfidenceLabel:
    """Display bucket for model confidence (not a win probability)."""
    if score >= 80:
        return ConfidenceLabel.HIGH
    if score >= 65:
        return ConfidenceLabel.MEDIUM
    return ConfidenceLabel.LOW


class TelegramSignalMessage(ContractModel):
    schema_version: SchemaVersion = "1.0"
    outbox_id: UUID
    idempotency_key: Annotated[str, Field(min_length=8, max_length=128)]
    signal_id: UUID
    risk_decision_id: UUID
    rank: Annotated[int, Field(ge=1, le=50)]
    instrument: Symbol
    market: Market
    direction: Side
    timeframe: Timeframe
    setup: ShortText
    entry_zone: PriceZone
    stop_loss: Price
    take_profits: Annotated[list[Price], Field(min_length=1, max_length=3)]
    risk_reward: Annotated[list[Decimal], Field(min_length=1, max_length=3)]
    confidence_score: Annotated[int, Field(ge=0, le=100)]
    confidence_label: ConfidenceLabel
    confidence_type: ConfidenceType = CONFIDENCE_TYPE
    risk_summary: Annotated[str, Field(min_length=1, max_length=500)]
    evidence_refs: Annotated[list[Ref], Field(default_factory=list, max_length=20)]
    created_at: UtcDatetime
    expires_at: UtcDatetime
    mode: Literal["SIGNALS_ONLY"] = "SIGNALS_ONLY"

    @model_validator(mode="after")
    def _consistent(self) -> TelegramSignalMessage:
        tps = list(self.take_profits)
        check_geometry(self.direction, self.entry_zone, self.stop_loss, tps)
        expected = compute_risk_reward(self.direction, self.entry_zone.mid, self.stop_loss, tps)
        if list(self.risk_reward) != expected:
            raise ValueError("risk_reward must equal the backend computation from entry_zone, stop_loss, take_profits")
        if self.confidence_label is not confidence_label(self.confidence_score):
            raise ValueError("confidence_label does not match confidence_score")
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be after created_at")
        return self
