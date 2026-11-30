from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Protocol

from pydantic import BaseModel, ValidationError

from tradedesk.core.schemas import AgentDecision, EntryProposal, ModelPath, ScoredCandidate, Vote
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


SPECIALISTS = ("vantage", "atlas", "oracle", "quant", "sentinel", "aegis")
REQUIRED = ("vantage", "atlas", "quant", "sentinel", "aegis")


class StubAgent:
    """Deterministic stand-in for tests and local seed. Production startup refuses it."""

    def __init__(self, mode: str = "full") -> None:
        self.mode = mode
        self.calls: list[tuple[str, Completion]] = []

    def analyse(self, candidate: ScoredCandidate, news_status: str, bar_key: str) -> AgentDecision:
        del bar_key
        self.calls = []
        direction = candidate.direction or "NO_TRADE"
        started = _stamp()
        if direction not in {"LONG", "SHORT"}:
            return AgentDecision(
                action="NO_TRADE",
                mode=self.mode,
                model_path="stub",
                steps=_stub_steps(started, "no setup", news_status, failed=True),
            )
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
        decision_text = "Limit entry on the pullback side of the signal close."
        return AgentDecision(
            action=direction,
            entry=EntryProposal(type="LIMIT", price=entry),
            stop_loss=stop,
            take_profit=targets,
            pm_approved=True,
            risk_votes=votes,
            rationale={
                "vantage": f"{candidate.symbol} {direction} aligns with the prefilter trend.",
                "atlas": "Structure is taken from the closed bar and its ATR.",
                "oracle": "" if news_status == "unavailable" else "News feed supplied.",
                "quant": "Risk multiple is left to the validator.",
                "sentinel": "One risk stance dissented. Size stays inside the validator.",
                "aegis": decision_text,
                "decision": decision_text,
            },
            mode=self.mode,
            model_path="stub",
            steps=_stub_steps(started, decision_text, news_status, failed=False),
        )


def _stub_steps(started: str, summary: str, news_status: str, failed: bool) -> list[dict[str, object]]:
    finished = _stamp()
    steps: list[dict[str, object]] = [_step("COMMANDER", "completed", summary="Scheduled the specialist order.", started=started, finished=finished)]
    for role in SPECIALISTS:
        if role == "oracle" and news_status == "unavailable":
            steps.append(_step("ORACLE", "unavailable", error="news_unavailable", summary="News feed is unavailable.", started=started, finished=finished))
            continue
        if failed:
            steps.append(_step(role.upper(), "unavailable", error="no_setup", summary="", started=started, finished=finished))
            continue
        steps.append(_step(role.upper(), "completed", provider="stub", model="stub", summary=summary, started=started, finished=finished))
    return steps


class _TradeJson(BaseModel):
    action: str
    entry_type: str
    entry_price: float
    stop_loss: float
    take_profit: list[float]
    rationale: str = ""


def trader_json_reason(content: str) -> str | None:
    """None when the text is JSON the trade schema can load. The spike still uses this shape."""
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


class _VantageJson(BaseModel):
    regime: str
    bias: str
    summary: str = ""


class _AtlasJson(BaseModel):
    structure: str
    entry_price: float
    stop_loss: float
    take_profit: list[float]
    invalidation: str = ""


class _OracleJson(BaseModel):
    status: str
    summary: str = ""
    event_risk: str = ""


class _QuantJson(BaseModel):
    uncertainty: str = ""
    sample_note: str = ""
    confidence_type: str = "MODEL_CONFIDENCE_NOT_WIN_PROBABILITY"


class _SentinelJson(BaseModel):
    exposure: str
    volatility: str
    spread: str
    notes: str = ""
    policy_change: bool = False


class _AegisJson(_TradeJson):
    approved: bool


class GraphAgent:
    """Seven desk roles. Commander schedules them. The risk engine still decides publication."""

    def __init__(self, completer: Completer, mode: str = "full", cache: AnalystCache | None = None) -> None:
        self.completer = completer
        self.mode = mode
        self.cache = cache or AnalystCache()
        self.records: list[Completion] = []
        self.calls: list[tuple[str, Completion]] = []

    def analyse(self, candidate: ScoredCandidate, news_status: str, bar_key: str) -> AgentDecision:
        self.records = []
        self.calls = []
        context = _context(candidate, news_status)
        steps: list[dict[str, object]] = []
        texts: dict[str, str] = {}
        model_path = "primary"
        started = _stamp()
        steps.append(_step(
            "COMMANDER",
            "completed",
            summary="Scheduled VANTAGE, ATLAS, ORACLE, QUANT, SENTINEL, then AEGIS.",
            started=started,
            finished=_stamp(),
        ))
        provider_down = ""
        for role in SPECIALISTS:
            if role == "oracle" and news_status == "unavailable":
                steps.append(_step("ORACLE", "unavailable", error="news_unavailable", summary="News feed is unavailable.", started=_stamp(), finished=_stamp()))
                continue
            if provider_down:
                steps.append(_step(role.upper(), "failed", error="skipped_after_provider_error", summary=provider_down, started=_stamp(), finished=_stamp()))
                continue
            try:
                content, step = self._role(role, context, _prior(texts), bar_key, candidate)
            except ProviderError as exc:
                provider_down = str(exc)[:300]
                steps.append(_step(role.upper(), "failed", error=provider_down, summary="", started=_stamp(), finished=_stamp()))
                continue
            texts[role] = content
            steps.append(step)
            if step.get("provider") == "openrouter":
                model_path = "fallback"
        return _decision_from(texts, steps, self.mode, model_path, _tokens(self.records), news_status)


    def _role(
        self,
        role: str,
        context: str,
        prior: str,
        bar_key: str,
        candidate: ScoredCandidate,
    ) -> tuple[str, dict[str, object]]:
        started = _stamp()
        key = (candidate.symbol, candidate.timeframe, bar_key, "v2", role)
        cached = self.cache.get(key)
        if cached is not None and not prior and role in {"vantage", "atlas", "oracle"}:
            return cached, _step(role.upper(), "completed", summary=_summary(role, cached), started=started, finished=_stamp())
        completion = self.completer.complete(role, _system(role), context if not prior else f"{context}\n\nEarlier analysis:\n{prior}", True)
        self.records.append(completion)
        self.calls.append((role, completion))
        if not prior and role in {"vantage", "atlas", "oracle"}:
            self.cache.put(key, completion.content)
        parsed = _validated(role, completion.content)
        status = "completed" if parsed is not None else "failed"
        error = None if parsed is not None else "schema_invalid"
        summary = _summary(role, completion.content) if parsed is not None else ""
        if role == "sentinel" and isinstance(parsed, _SentinelJson) and parsed.policy_change:
            error = "policy_change_ignored"
            summary = parsed.notes
        return completion.content, _step(
            role.upper(),
            status,
            provider=completion.provider,
            model=completion.model,
            latency_ms=completion.latency_ms,
            tokens_in=completion.tokens_in,
            tokens_out=completion.tokens_out,
            error=error,
            summary=summary,
            started=started,
            finished=_stamp(),
        )


def _validated(role: str, content: str) -> BaseModel | None:
    models: dict[str, type[BaseModel]] = {
        "vantage": _VantageJson,
        "atlas": _AtlasJson,
        "oracle": _OracleJson,
        "quant": _QuantJson,
        "sentinel": _SentinelJson,
        "aegis": _AegisJson,
    }
    model = models[role]
    try:
        return model.model_validate(json.loads(content))
    except (json.JSONDecodeError, ValidationError):
        return None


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
        "Use only these figures. Do not invent a later price. Do not place a broker order.",
    ])


def _system(role: str) -> str:
    if role == "vantage":
        return 'You read regime and bias. Reply with JSON only: {"regime":"","bias":"","summary":""}'
    if role == "atlas":
        return (
            "You read structure and liquidity from the supplied figures. Reply with JSON only: "
            '{"structure":"","entry_price":0,"stop_loss":0,"take_profit":[0],"invalidation":""}'
        )
    if role == "oracle":
        return 'You read news already in the context. Reply with JSON only: {"status":"","summary":"","event_risk":""}'
    if role == "quant":
        return (
            "You comment on uncertainty and sample size. Do not call confidence a win probability. "
            'Reply with JSON only: {"uncertainty":"","sample_note":"","confidence_type":"MODEL_CONFIDENCE_NOT_WIN_PROBABILITY"}'
        )
    if role == "sentinel":
        return (
            "You check exposure, volatility, and spread. You cannot change risk policy. "
            'Reply with JSON only: {"exposure":"agree|disagree","volatility":"agree|disagree","spread":"agree|disagree","notes":"","policy_change":false}'
        )
    return (
        "You review the earlier analysis and propose a paper recommendation. The risk engine can still reject it. "
        'Reply with JSON only: {"action":"LONG|SHORT|NO_TRADE","entry_type":"LIMIT|MARKET","entry_price":0,'
        '"stop_loss":0,"take_profit":[0],"rationale":"","approved":false}'
    )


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


def _decision_from(
    texts: dict[str, str],
    steps: list[dict[str, object]],
    mode: str,
    model_path: str,
    usage: tuple[int, int],
    news_status: str,
) -> AgentDecision:
    failed = {str(step.get("agent", "")).lower() for step in steps if step.get("status") == "failed"}
    required = set(REQUIRED)
    if news_status != "unavailable":
        required.add("oracle")
    _attach_backend_rr(texts.get("atlas", ""), steps)
    if failed & required:
        return AgentDecision(action="NO_TRADE", mode=mode, model_path=_path(model_path), steps=steps, rationale={"risk": "incomplete analysis"})
    aegis = _validated("aegis", texts.get("aegis", ""))
    if not isinstance(aegis, _AegisJson):
        return AgentDecision(action="NO_TRADE", mode=mode, model_path=_path(model_path), steps=steps)
    votes = _votes(texts.get("sentinel", ""))
    action = aegis.action if aegis.action in {"LONG", "SHORT", "NO_TRADE"} else "NO_TRADE"
    entry_type = aegis.entry_type if aegis.entry_type in {"LIMIT", "MARKET"} else "LIMIT"
    rationale = _rationale(texts, aegis.rationale)
    return AgentDecision(
        action=action,  # type: ignore[arg-type]
        entry=EntryProposal(type=entry_type, price=aegis.entry_price),  # type: ignore[arg-type]
        stop_loss=aegis.stop_loss,
        take_profit=aegis.take_profit,
        pm_approved=aegis.approved and action != "NO_TRADE",
        risk_votes=votes,
        rationale=rationale,
        mode=mode,
        model_path=_path(model_path),  # type: ignore[arg-type]
        tokens_in=usage[0],
        tokens_out=usage[1],
        steps=steps,
    )


def _attach_backend_rr(content: str, steps: list[dict[str, object]]) -> None:
    parsed = _validated("atlas", content)
    if not isinstance(parsed, _AtlasJson) or not parsed.take_profit:
        return
    risk = abs(parsed.entry_price - parsed.stop_loss)
    if risk <= 0:
        return
    multiple = abs(parsed.take_profit[0] - parsed.entry_price) / risk
    for step in steps:
        if step.get("agent") == "QUANT" and step.get("status") == "completed":
            note = str(step.get("summary") or "")
            step["summary"] = f"Backend R:R {multiple:.2f}. {note}".strip()
            step["risk_reward"] = round(multiple, 4)


def _vote(value: str) -> Vote | None:
    if value == "agree":
        return "agree"
    if value == "disagree":
        return "disagree"
    return None


def _votes(content: str) -> dict[str, Vote]:
    parsed = _validated("sentinel", content)
    if not isinstance(parsed, _SentinelJson):
        return {}
    votes: dict[str, Vote] = {}
    for name, raw in ("exposure", parsed.exposure), ("volatility", parsed.volatility), ("spread", parsed.spread):
        vote = _vote(raw)
        if vote is not None:
            votes[name] = vote
    return votes


def _rationale(texts: dict[str, str], decision: str) -> dict[str, str]:
    found: dict[str, str] = {"decision": decision[:600], "aegis": decision[:600]}
    for role in ("vantage", "atlas", "oracle", "quant", "sentinel"):
        parsed = _validated(role, texts.get(role, ""))
        found[role] = _summary(role, texts.get(role, ""))[:600] if parsed is not None else ""
    return found


def _summary(role: str, content: str) -> str:
    parsed = _validated(role, content)
    if isinstance(parsed, _VantageJson):
        return f"{parsed.regime} {parsed.bias} {parsed.summary}".strip()
    if isinstance(parsed, _AtlasJson):
        return parsed.structure
    if isinstance(parsed, _OracleJson):
        return parsed.summary or parsed.event_risk
    if isinstance(parsed, _QuantJson):
        return f"{parsed.sample_note} {parsed.uncertainty}".strip()
    if isinstance(parsed, _SentinelJson):
        return parsed.notes
    if isinstance(parsed, _AegisJson):
        return parsed.rationale
    return ""


def _path(model_path: str) -> ModelPath:
    if model_path == "primary":
        return "primary"
    if model_path == "stub":
        return "stub"
    return "fallback"


def _stamp() -> str:
    return datetime.now(UTC).isoformat()


def _step(
    agent: str,
    status: str,
    *,
    provider: str = "",
    model: str = "",
    latency_ms: int = 0,
    tokens_in: int = 0,
    tokens_out: int = 0,
    error: str | None = None,
    summary: str = "",
    started: str,
    finished: str,
) -> dict[str, object]:
    return {
        "agent": agent,
        "status": status,
        "provider": provider,
        "model": model,
        "latency_ms": latency_ms,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "error": error,
        "summary": summary[:600],
        "started_at": started,
        "finished_at": finished,
    }
