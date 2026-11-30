from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

Direction = Literal["LONG", "SHORT"]
EntryType = Literal["MARKET", "LIMIT"]
Action = Literal["LONG", "SHORT", "NO_TRADE"]
Vote = Literal["agree", "disagree"]
ModelPath = Literal["primary", "fallback", "stub"]
Market = Literal["gold", "forex", "crypto"]

TERMINAL_STATUSES = {
    "REJECTED",
    "EXPIRED",
    "INVALIDATED",
    "CLOSED_TP",
    "CLOSED_SL",
    "CLOSED_BE",
    "CLOSED_TIME",
}
ACTIVE_STATUSES = {"PUBLISHED", "HELD", "PENDING_ENTRY", "OPEN", "TP1_HIT"}


def new_id() -> str:
    return str(uuid4())


def short_id_from(value: str) -> str:
    compact = value.replace("-", "").upper()
    if len(compact) >= 8:
        return compact[:8]
    return f"{compact}{uuid4().hex.upper()}"[:8]


class Candle(BaseModel):
    symbol: str
    timeframe: str
    open_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str


class NewsItem(BaseModel):
    symbol: str
    published_at: datetime
    headline: str
    source: str


class IndicatorSnapshot(BaseModel):
    ema20: float
    ema50: float
    ema200: float
    rsi14: float
    macd_hist: float
    macd_hist_prev: float
    adx14: float
    atr14: float
    atr_percent: float
    rel_volume: float
    atr_20_avg: float
    atr_percent_p20: float
    atr_percent_p80: float
    prior_high_20: float
    prior_low_20: float
    close: float


class ComponentScore(BaseModel):
    trend: float
    momentum: float
    participation: float
    volatility: float
    structure: float

    @property
    def total(self) -> float:
        return self.trend + self.momentum + self.participation + self.volatility + self.structure


class ScoredCandidate(BaseModel):
    symbol: str
    market: Market
    timeframe: str
    direction: Direction | None
    score: float
    long_score: float
    short_score: float
    ambiguous: bool
    components: ComponentScore
    short_components: ComponentScore
    snapshot: IndicatorSnapshot
    discovery: bool = False
    reject_reason: str | None = None


class EntryProposal(BaseModel):
    type: EntryType
    price: float


class AgentDecision(BaseModel):
    action: Action
    entry: EntryProposal | None = None
    stop_loss: float | None = None
    take_profit: list[float] = Field(default_factory=list)
    pm_approved: bool = False
    risk_votes: dict[str, Vote] = Field(default_factory=dict)
    rationale: dict[str, str] = Field(default_factory=dict)
    mode: str = "full"
    model_path: ModelPath = "stub"
    tokens_in: int = 0
    tokens_out: int = 0
    steps: list[dict[str, object]] = Field(default_factory=list)


class TakeProfit(BaseModel):
    price: float
    r: float


class Entry(BaseModel):
    type: EntryType
    price: float
    valid_until: datetime | None = None


class SignalDraft(BaseModel):
    """Schema version 1.0. The published object the desk and the bot both read."""

    signal_id: str
    short_id: str
    schema_version: Literal["1.0"] = "1.0"
    created_at: datetime
    symbol: str
    timeframe: str
    direction: Direction
    signal_bar_time: datetime
    reference_price: float
    atr: float
    entry: Entry
    stop_loss: float
    take_profit: list[TakeProfit]
    risk_reward: float
    confidence: int
    rank: int = 0
    prefilter_score: float
    prefilter_version: str
    agent_mode: str
    model_path: ModelPath
    risk_votes: dict[str, Vote]
    flags: dict[str, object]
    rationale: dict[str, str]
    status: str
    reason_codes: list[str] = Field(default_factory=list)
    levels_adjusted: bool = False


class ValidationResult(BaseModel):
    passed: bool
    reason_codes: list[str] = Field(default_factory=list)
    draft: SignalDraft | None = None
    checks: dict[str, object] = Field(default_factory=dict)


class ExecutionResult(BaseModel):
    adapter: str
    accepted: bool
    status: Literal["not_sent", "disabled"]
    detail: str
