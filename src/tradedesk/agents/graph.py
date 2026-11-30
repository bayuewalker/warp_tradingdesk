from __future__ import annotations

import json
from typing import Protocol

from pydantic import BaseModel, ValidationError

from tradedesk.core.schemas import AgentDecision, EntryProposal, ScoredCandidate, Vote
from tradedesk.llm.router import Completion, ProviderError


class Completer(Protocol):
    def complete(self, role: str, system: str, user: str, json_mode: bool) -> Completion: ...


class AnalystCache:
    def __init__(self) -> None:
        self._values: dict[tuple[str, str, str, str, str], str] = {}

    def get(self, key: tuple[str, str, str, str, str]) -> str | None:
        return self._values.get(key)

    def put(self, key: tuple[str, str, str, str, str], value: str) -> None:
        self._values[key] = value


class StubAgent:
    """Deterministic stand-in. Used in tests and local seed. It does not call a model."""

    def __init__(self, mode: str = "full") -> None:
        self.mode = mode

    def analyse(self, candidate: ScoredCandidate, news_status: str, bar_key: str) -> AgentDecision:
        del news_status, bar_key
        direction = candidate.direction or "NO_TRADE"
        if direction not in {"LONG", "SHORT"}:
            return AgentDecision(action="NO_TRADE", mode=self.mode, model_path="stub")
        close = candidate.snapshot.close
        atr = candidate.snapshot.atr14
        if direction == "LONG":
            entry = close - 0.25 * atr
            stop = entry - atr
            targets = [entry + 1.8 * atr, entry + 3.2 * atr]
        else:
            entry = close + 0.25 * atr
            stop = entry + atr
            targets = [entry - 1.8 * atr, entry - 3.2 * atr]
        votes: dict[str, Vote]
        if self.mode == "lite":
            votes = {"neutral": "agree"}
        else:
            votes = {"aggressive": "agree", "neutral": "agree", "conservative": "disagree"}
        return AgentDecision(
            action=direction,
            entry=EntryProposal(type="LIMIT", price=entry),
            stop_loss=stop,
            take_profit=targets,
            pm_approved=True,
            risk_votes=votes,
            rationale={
                "bull": f"{candidate.symbol} {direction} aligns with the prefilter trend.",
                "bear": "A sharp reversal would invalidate the bar that just closed.",
                "decision": "Limit entry on the pullback side of the signal close.",
                "risk": "One risk stance dissented. Size stays inside the validator.",
            },
            mode=self.mode,
            model_path="stub",
        )


class _TradeJson(BaseModel):
    action: str
    entry_type: str
    entry_price: float
    stop_loss: float
    take_profit: list[float]
    rationale: str = ""


def trader_json_reason(content: str) -> str | None:
    """None when the text is JSON the runtime trader schema can load."""
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return "json_invalid"
    try:
        trade = _TradeJson.model_validate(parsed)
    except ValidationError:
        return "trader_schema"
    if trade.action not in {"LONG", "SHORT", "NO_TRADE"}:
        return "trader_schema"
    if trade.entry_type not in {"LIMIT", "MARKET"}:
        return "trader_schema"
    if not trade.take_profit:
        return "trader_schema"
    return None


class _VoteJson(BaseModel):
    vote: Vote


class _PortfolioJson(BaseModel):
    pm_approved: bool
    rationale: str = ""


class GraphAgent:
    """Role order follows TradingAgents. Tools are not called here; the prompt carries the cache snapshot."""

    def __init__(self, completer: Completer, mode: str = "full", cache: AnalystCache | None = None) -> None:
        self.completer = completer
        self.mode = mode
        self.cache = cache or AnalystCache()
        self.records: list[Completion] = []

    def analyse(self, candidate: ScoredCandidate, news_status: str, bar_key: str) -> AgentDecision:
        self.records = []
        context = _context(candidate, news_status)
        roles = ["technical", "trader", "neutral"] if self.mode == "lite" else [
            "technical",
            "news",
            "bull",
            "bear",
            "research",
            "trader",
            "aggressive",
            "neutral",
            "conservative",
            "portfolio",
        ]
        if news_status == "unavailable":
            roles = [role for role in roles if role != "news"]
        texts: dict[str, str] = {}
        model_path = "primary"
        try:
            for role in roles:
                json_mode = role in {"trader", "aggressive", "neutral", "conservative", "portfolio"}
                prior = _prior(texts)
                texts[role] = self._role(role, context, prior, bar_key, candidate, json_mode)
                if self.records and self.records[-1].fallback:
                    model_path = "fallback"
        except ProviderError:
            return AgentDecision(action="NO_TRADE", mode=self.mode, model_path="fallback", rationale={"risk": "provider unavailable"})
        return _decision_from(texts, self.mode, model_path, _tokens(self.records))

    def _role(self, role: str, context: str, prior: str, bar_key: str, candidate: ScoredCandidate, json_mode: bool) -> str:
        key = (candidate.symbol, candidate.timeframe, bar_key, "v1", role)
        cached = self.cache.get(key)
        if cached is not None and not prior and role in {"technical", "news"}:
            return cached
        system = _system(role)
        user = context if not prior else f"{context}\n\nEarlier analysis:\n{prior}"
        completion = self.completer.complete(role, system, user, json_mode)
        self.records.append(completion)
        if not prior and role in {"technical", "news"}:
            self.cache.put(key, completion.content)
        return completion.content


def _context(candidate: ScoredCandidate, news_status: str) -> str:
    snap = candidate.snapshot
    return "\n".join([
        f"symbol: {candidate.symbol}",
        f"timeframe: {candidate.timeframe}",
        f"bias: {candidate.direction}",
        f"prefilter_score: {candidate.score:.1f}",
        f"close: {snap.close}",
        f"atr: {snap.atr14}",
        f"rsi: {snap.rsi14:.2f}",
        f"adx: {snap.adx14:.2f}",
        f"ema20: {snap.ema20}",
        f"ema50: {snap.ema50}",
        f"ema200: {snap.ema200}",
        f"news_status: {news_status}",
        "Use only these figures. Do not invent a later price.",
    ])


def _system(role: str) -> str:
    if role == "trader":
        return (
            "You are the trader. Reply with JSON only: "
            '{"action":"LONG|SHORT|NO_TRADE","entry_type":"LIMIT|MARKET","entry_price":0,'
            '"stop_loss":0,"take_profit":[0,0],"rationale":""}'
        )
    if role in {"aggressive", "neutral", "conservative"}:
        return 'You are a risk judge. Reply with JSON only: {"vote":"agree|disagree"}'
    if role == "portfolio":
        return 'You are the portfolio manager. Reply with JSON only: {"pm_approved":true,"rationale":""}'
    return f"You are the {role} analyst. Be concise. Do not propose an order to a broker."


def _prior(texts: dict[str, str]) -> str:
    joined = "\n".join(f"{name}: {value}" for name, value in texts.items())
    if len(joined) <= 4000:
        return joined
    return joined[-4000:]


def _tokens(records: list[Completion]) -> tuple[int, int]:
    return (
        sum(item.tokens_in for item in records),
        sum(item.tokens_out for item in records),
    )


def _decision_from(texts: dict[str, str], mode: str, model_path: str, usage: tuple[int, int] = (0, 0)) -> AgentDecision:
    try:
        trade = _TradeJson.model_validate(json.loads(texts.get("trader", "")))
    except (json.JSONDecodeError, ValidationError):
        return AgentDecision(action="NO_TRADE", mode=mode, model_path=model_path)  # type: ignore[arg-type]
    votes: dict[str, Vote] = {}
    for name in ("aggressive", "neutral", "conservative"):
        raw = texts.get(name)
        if not raw:
            continue
        try:
            votes[name] = _VoteJson.model_validate(json.loads(raw)).vote
        except (json.JSONDecodeError, ValidationError):
            continue
    approved = True
    portfolio_text = ""
    if "portfolio" in texts:
        try:
            parsed = _PortfolioJson.model_validate(json.loads(texts["portfolio"]))
            approved = parsed.pm_approved
            portfolio_text = parsed.rationale
        except (json.JSONDecodeError, ValidationError):
            approved = False
    action = trade.action if trade.action in {"LONG", "SHORT", "NO_TRADE"} else "NO_TRADE"
    entry_type = trade.entry_type if trade.entry_type in {"LIMIT", "MARKET"} else "LIMIT"
    path = model_path if model_path in {"primary", "fallback", "stub"} else "fallback"
    return AgentDecision(
        action=action,  # type: ignore[arg-type]
        entry=EntryProposal(type=entry_type, price=trade.entry_price),  # type: ignore[arg-type]
        stop_loss=trade.stop_loss,
        take_profit=trade.take_profit,
        pm_approved=approved and action != "NO_TRADE",
        risk_votes=votes,
        rationale={
            "bull": texts.get("bull", "")[:600],
            "bear": texts.get("bear", "")[:600],
            "decision": trade.rationale[:600],
            "risk": portfolio_text[:600],
        },
        mode=mode,
        model_path=path,  # type: ignore[arg-type]
        tokens_in=usage[0],
        tokens_out=usage[1],
    )
