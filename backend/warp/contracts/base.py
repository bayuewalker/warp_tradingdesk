"""Shared contract primitives: strict base model, UTC timestamps, price types and enums (§4, §6)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION: Final = "1.0"
SchemaVersion = Literal["1.0"]


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware (ISO-8601 with offset); naive datetimes are rejected")
    return value.astimezone(UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_require_utc)]
"""Timezone-aware timestamp, normalised to UTC (§4). Naive values are rejected."""

Price = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=10)]
Symbol = Annotated[
    str, Field(pattern=r"^[A-Z0-9][A-Z0-9._-]{1,23}$", description="Canonical internal symbol, e.g. XAUUSD")
]
ShortText = Annotated[str, Field(min_length=1, max_length=280)]
Ref = Annotated[str, Field(min_length=1, max_length=128)]


class ContractModel(BaseModel):
    """Base for every canonical contract: immutable, unknown/extra fields rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True, use_enum_values=False)


class Market(StrEnum):
    METAL = "METAL"
    CRYPTO = "CRYPTO"
    FOREX = "FOREX"
    CRYPTO_SPOT = "CRYPTO_SPOT"


class Timeframe(StrEnum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"


class DirectionHint(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class Side(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class PriceZone(ContractModel):
    """Inclusive entry zone; ``low == high`` is a single price."""

    low: Price
    high: Price

    @model_validator(mode="after")
    def _ordered(self) -> PriceZone:
        if self.low > self.high:
            raise ValueError("entry zone low must be <= high")
        return self

    @property
    def mid(self) -> Decimal:
        return (self.low + self.high) / 2
