"""COMMANDER: the analysis graph for one candidate signal (§5, PR-017).

DETECTED -> ANALYZING -> [VANTAGE | ATLAS | ORACLE] -> [QUANT, SENTINEL] -> AEGIS -> VALIDATING -> Risk Engine
-> APPROVED -> PUBLISHED (+ outbox) or REJECTED. Every agent result is persisted as it finishes (the dashboard
watches agent_runs live). If both providers fail, the signal EXPIRES with no levels (fail closed, §5).
"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Final

import psycopg
from psycopg.types.json import Jsonb

from warp.agents import specialists as sp
from warp.agents.specialists import AgentOutcome
from warp.contracts.agents import AgentName, Recommendation
from warp.contracts.base import Market, PriceZone, Side, Timeframe
from warp.contracts.lifecycle import Actor, SignalState
from warp.contracts.proposal import EntryType, TradeProposal
from warp.contracts.risk import MarketContext, PortfolioContext, RiskCheckInput, RiskVerdict
from warp.contracts.telegram import TelegramSignalMessage, confidence_label
from warp.market import indicators as ind
from warp.market import registry
from warp.market.indicators import Candle
from warp.market.service import GRANULARITY_S, load_candles
from warp.providers.llm import ProviderError, ProvidersUnavailableError, Router
from warp.risk import engine
from warp.signals import store

log = logging.getLogger("warp.orchestrator")
Conn = psycopg.Connection[Any]

STRATEGY_VERSION: Final = "ema-trend-structure-v1"
VALIDITY: Final = timedelta(hours=4)
SWING_SHORT: Final = 12
SWING_LONG: Final = 72


@dataclass(frozen=True)
class Levels:
    side: Side
    entry: Decimal
    zone: PriceZone
    stop: Decimal
    target: Decimal
    method: str


def _q(v: float, decimals: int) -> Decimal:
    return Decimal(repr(v)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_EVEN)


def compute_levels(side: Side, closed: list[Candle], atr: float, decimals: int) -> Levels:
    """QUANT (deterministic): structure stop beyond the recent swing (min 1 ATR), target at the opposing liquidity
    of the last 72 bars, or a 3-ATR measured move when price is already beyond it. R:R is NOT chosen here."""
    last = closed[-1].close
    recent, wide = closed[-SWING_SHORT:], closed[-SWING_LONG:]
    if side is Side.LONG:
        stop = min(min(c.low for c in recent) - 0.25 * atr, last - 1.0 * atr)
        liq = max(c.high for c in wide)
        target, method = (liq, "72-bar swing high") if liq > last + 0.5 * atr else (last + 3 * atr, "3-ATR projection")
    else:
        stop = max(max(c.high for c in recent) + 0.25 * atr, last + 1.0 * atr)
        liq = min(c.low for c in wide)
        target, method = (liq, "72-bar swing low") if liq < last - 0.5 * atr else (last - 3 * atr, "3-ATR projection")
    half = 0.05 * atr
    zone = PriceZone(low=_q(last - half, decimals), high=_q(last + half, decimals))
    return Levels(side, zone.mid, zone, _q(stop, decimals), _q(target, decimals), method)


def _record(conn: Conn, o: AgentOutcome, signal_id: uuid.UUID, event_id: uuid.UUID) -> None:
    r, c = o.result, o.result.call
    conn.execute(
        """insert into public.agent_runs (run_id, candidate_event_id, signal_id, agent, status, recommendation,
               confidence_score, provider, model, fallback_used, fallback_reason, prompt_version, output_hash,
               prompt_tokens, completion_tokens, latency_ms, result, error, started_at, finished_at)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            r.run_id,
            event_id,
            signal_id,
            r.agent.value,
            r.status.value,
            r.recommendation.value,
            r.confidence_score,
            c.provider.value,
            c.model,
            c.fallback_used,
            c.fallback_reason,
            c.prompt_version,
            c.output_hash,
            c.prompt_tokens,
            c.completion_tokens,
            c.latency_ms,
            Jsonb(r.model_dump(mode="json")),
            r.error,
            o.started_at,
            o.finished_at,
        ),
    )


def _portfolio(conn: Conn, symbol: str, market: str, side: Side, now: datetime) -> PortfolioContext:
    row = conn.execute(
        """select
             count(*) filter (where state = 'PUBLISHED'),
             count(*) filter (where published_at >= date_trunc('day', %s::timestamptz)),
             count(*) filter (where state = 'PUBLISHED' and market = %s and side = %s),
             max(published_at) filter (where instrument = %s)
           from public.signals""",
        (now, market, side.value, symbol),
    ).fetchone()
    kill = conn.execute("select enabled from public.system_controls where key = 'PUBLICATION_KILL_SWITCH'").fetchone()
    assert row is not None  # noqa: S101 - aggregate always returns a row
    last = row[3]
    bars = None if last is None else int((now - last).total_seconds() // GRANULARITY_S)
    return PortfolioContext(
        active_signals=int(row[0]),
        signals_today=int(row[1]),
        same_direction_correlated=int(row[2]),
        bars_since_last_signal=bars,
        kill_switch_active=bool(kill and kill[0]),
    )


class Commander:
    def __init__(self, conn: Conn, router: Router, max_per_hour: int = 8) -> None:
        self.conn = conn
        self.router = router
        self.max_per_hour = max_per_hour

    def _move(self, sid: uuid.UUID, target: SignalState, reason: str, actor: Actor = Actor.ORCHESTRATOR) -> None:
        with self.conn.transaction():
            store.move(self.conn, sid, target, reason, actor)

    def run(self, signal_id: uuid.UUID) -> SignalState:
        conn = self.conn
        row = conn.execute(
            """select s.state, s.instrument, s.market, s.setup, s.candidate_event_id, c.direction_hint,
                      c.raw_payload, ms.spread, ms.session_open, ms.screen
                 from public.signals s join public.candidate_events c on c.event_id = s.candidate_event_id
                 left join public.market_snapshots ms on ms.symbol = s.instrument
                where s.signal_id = %s""",
            (signal_id,),
        ).fetchone()
        if row is None:
            raise LookupError(f"unknown signal {signal_id}")
        state, symbol, market, setup, event_id, hint, raw, spread, session_open, screen = row
        if state != SignalState.DETECTED.value:
            return SignalState(state)  # idempotent: a retried job never re-runs a graph
        inst = registry.get(symbol)
        side = Side.LONG if hint == "BULLISH" else Side.SHORT
        self._move(signal_id, SignalState.ANALYZING, f"COMMANDER graph started ({STRATEGY_VERSION})")

        recent = conn.execute(
            """select count(distinct signal_id) from public.agent_runs
                where agent = 'COMMANDER' and created_at > now() - interval '1 hour'"""
        ).fetchone()
        if recent and int(recent[0]) >= self.max_per_hour:
            self._move(signal_id, SignalState.EXPIRED, "LLM budget: hourly analysis cap reached (fail closed)")
            return SignalState.EXPIRED

        candles = load_candles(conn, symbol)
        now = datetime.now(UTC)
        closed = [c for c in candles if c.open_time <= now - timedelta(seconds=GRANULARITY_S)]
        atr = ind.atr(closed)
        if len(closed) < 200 or atr is None:
            self._move(signal_id, SignalState.REJECTED, "MISSING_DATA: not enough validated candles")
            return SignalState.REJECTED
        closes = [c.close for c in closed]
        last_bar = closed[-1]
        bar_ref = f"candles:{symbol}:H1:{last_bar.open_time.isoformat()}"
        evidence = [bar_ref, f"snapshot:{symbol}:{now.isoformat()[:16]}", f"screen:{event_id}"]
        f = inst.fmt
        facts: dict[str, Any] = {
            "symbol": symbol,
            "market": market,
            "timeframe": "H1",
            "candidate_direction": side.value,
            "setup": setup,
            "screen_score": (raw or {}).get("score"),
            "last_close": f(last_bar.close),
            "atr14": f(atr),
            "ema20": f(ind.ema(closes, 20)[-1]),
            "ema50": f(ind.ema(closes, 50)[-1]),
            "ema200": f(ind.ema(closes, 200)[-1]),
            "rsi14": round(ind.rsi(closes) or 50, 1),
            "tradingview": {k: (screen or {}).get(k) for k in ("recommend_all", "recommend_ma", "adx", "rsi")},
            "swing_high_12": f(max(c.high for c in closed[-12:])),
            "swing_low_12": f(min(c.low for c in closed[-12:])),
            "swing_high_72": f(max(c.high for c in closed[-72:])),
            "swing_low_72": f(min(c.low for c in closed[-72:])),
            "last_24_bars_ohlc": [[f(c.open), f(c.high), f(c.low), f(c.close)] for c in closed[-24:]],
        }
        outcomes: dict[AgentName, AgentOutcome] = {}

        def save(o: AgentOutcome) -> None:
            outcomes[o.result.agent] = o
            with conn.transaction():
                _record(conn, o, signal_id, event_id)

        # ORACLE: deterministic session/event check (no economic-calendar feed is connected yet).
        oracle_flags = [] if session_open is not False else ["venue closed (no recent bars)"]
        save(
            sp.deterministic(
                AgentName.ORACLE,
                Recommendation.WAIT if oracle_flags else Recommendation(side.value),
                0 if oracle_flags else 50,
                "Session open; no economic calendar connected, so no news blackout can be asserted."
                if not oracle_flags
                else "Venue closed: no fresh bars, analysis cannot be acted on.",
                evidence,
                oracle_flags,
                ["economic calendar / news feed not connected"],
            )
        )
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futs = {
                    n: pool.submit(sp.run_llm_agent, n, self.router, facts, evidence)
                    for n in (AgentName.VANTAGE, AgentName.ATLAS)
                }
                results = {n: fut.result() for n, fut in futs.items()}
            for n in (AgentName.VANTAGE, AgentName.ATLAS):
                save(results[n])
        except (ProvidersUnavailableError, ProviderError) as exc:
            return self._fail_closed(signal_id, event_id, outcomes, str(exc))

        lv = compute_levels(side, closed, atr, inst.decimals)
        risk_d = abs(lv.entry - lv.stop)
        rr = (abs(lv.target - lv.entry) / risk_d).quantize(Decimal("0.01")) if risk_d else Decimal(0)
        save(
            sp.deterministic(
                AgentName.QUANT,
                Recommendation(side.value) if rr >= engine.POLICY.min_rr else Recommendation.WAIT,
                min(100, int(rr * 30)),
                f"Backend levels: entry {lv.entry}, SL {lv.stop}, TP {lv.target} ({lv.method}); R:R {rr}.",
                evidence,
                [] if rr >= engine.POLICY.min_rr else [f"R:R {rr} below {engine.POLICY.min_rr}"],
            )
        )
        spread_atr = None if spread is None else float(spread) / atr
        vol_ratio = atr / (sum(ind.atr(closed[: -i or None]) or atr for i in range(0, 50, 10)) / 5)
        s_flags = []
        if spread_atr is not None and spread_atr > float(inst.max_spread_atr):
            s_flags.append(f"spread {spread_atr:.2f} ATR above cap")
        if vol_ratio > 1.6:
            s_flags.append(f"volatility expanding ({vol_ratio:.2f}x)")
        save(
            sp.deterministic(
                AgentName.SENTINEL,
                Recommendation.WAIT if s_flags else Recommendation(side.value),
                70 if not s_flags else 30,
                f"Spread {'n/a (vendor candles carry no spread)' if spread_atr is None else f'{spread_atr:.3f} ATR'}; "
                f"ATR regime {vol_ratio:.2f}x of recent average.",
                evidence,
                s_flags,
            )
        )
        aegis_facts = {
            **{k: facts[k] for k in ("symbol", "timeframe", "candidate_direction", "setup", "last_close", "atr14")},
            "backend_levels": {
                "entry": str(lv.entry),
                "stop_loss": str(lv.stop),
                "take_profit": str(lv.target),
                "risk_reward": str(rr),
                "min_rr": str(engine.POLICY.min_rr),
            },
            "specialists": {
                n.value: {
                    "recommendation": o.result.recommendation.value,
                    "confidence": o.result.confidence_score,
                    "summary": o.result.summary,
                    "risk_flags": o.result.risk_flags,
                }
                for n, o in outcomes.items()
            },
        }
        try:
            save(sp.run_llm_agent(AgentName.AEGIS, self.router, aegis_facts, evidence))
        except (ProvidersUnavailableError, ProviderError) as exc:
            return self._fail_closed(signal_id, event_id, outcomes, str(exc))

        aegis = outcomes[AgentName.AEGIS].result
        llm_votes = [outcomes[n].result.recommendation.value for n in (AgentName.VANTAGE, AgentName.ATLAS)]
        agree = aegis.recommendation.value == side.value and llm_votes.count(side.value) >= 1
        conf = round(
            sum(outcomes[n].result.confidence_score for n in (AgentName.VANTAGE, AgentName.ATLAS, AgentName.AEGIS)) / 3
        )
        save(
            sp.deterministic(
                AgentName.COMMANDER,
                aegis.recommendation if agree else Recommendation.WAIT,
                conf,
                f"Graph complete: VANTAGE {llm_votes[0]}, ATLAS {llm_votes[1]}, AEGIS {aegis.recommendation.value} "
                f"vs candidate {side.value}.",
                evidence,
            )
        )
        return self._validate(
            signal_id,
            symbol,
            market,
            setup,
            side,
            lv,
            closed,
            atr,
            spread,
            session_open,
            conf,
            agree,
            evidence,
            now,
            aegis.summary,
        )

    def _fail_closed(
        self, sid: uuid.UUID, event_id: uuid.UUID, outcomes: dict[AgentName, AgentOutcome], error: str
    ) -> SignalState:
        for n in (AgentName.VANTAGE, AgentName.ATLAS, AgentName.AEGIS):
            if n not in outcomes:
                with self.conn.transaction():
                    _record(self.conn, sp.failed(n, error), sid, event_id)
        self._move(sid, SignalState.EXPIRED, "AI providers unavailable; run deferred, no signal created")
        log.warning("graph failed closed", extra={"signal_id": str(sid)})
        return SignalState.EXPIRED

    def _validate(
        self,
        sid: uuid.UUID,
        symbol: str,
        market: str,
        setup: str,
        side: Side,
        lv: Levels,
        closed: list[Candle],
        atr: float,
        spread: Any,
        session_open: bool | None,
        conf: int,
        agree: bool,
        evidence: list[str],
        now: datetime,
        rationale: str,
    ) -> SignalState:
        conn = self.conn
        self._move(sid, SignalState.VALIDATING, "proposal sent to deterministic Risk Engine")
        bar_close = closed[-1].open_time + timedelta(seconds=GRANULARITY_S)
        proposal = TradeProposal(
            proposal_id=uuid.uuid4(),
            signal_id=sid,
            instrument=symbol,
            market=Market(market),
            side=side,
            timeframe=Timeframe.H1,
            setup=setup,
            strategy_version=STRATEGY_VERSION,
            entry_type=EntryType.MARKET,
            entry_zone=lv.zone,
            stop_loss=lv.stop,
            take_profits=[lv.target],
            source_snapshot_ids=evidence,
            snapshot_as_of=bar_close,
            valid_from=now,
            valid_until=now + VALIDITY,
            invalidation_conditions=[f"price trades through stop {lv.stop} before entry", "validity window ends"],
            agent_run_id=uuid.uuid4(),
            rationale=rationale[:2000],
        )
        inp = RiskCheckInput(
            request_id=uuid.uuid4(),
            policy_version=engine.POLICY.version,
            proposal=proposal,
            model_confidence=conf,
            market=MarketContext(
                market_snapshot_id=evidence[1],
                as_of=bar_close,
                atr=Decimal(repr(atr)),
                spread=None if spread is None else Decimal(str(spread)),
                data_age_seconds=max(0, int((now - bar_close).total_seconds())),
                session_open=bool(session_open) if session_open is not None else True,
                news_blackout=False,
            ),
            portfolio=_portfolio(conn, symbol, market, side, now),
            requested_at=now,
        )
        decision = engine.evaluate(inp, agents_agree=agree, decided_at=now)
        with conn.transaction():
            conn.execute(
                """insert into public.risk_decisions (decision_id, request_id, signal_id, proposal_id, policy_version,
                       verdict, reason_codes, checks, risk_reward, decided_at)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    decision.decision_id,
                    decision.request_id,
                    sid,
                    decision.proposal_id,
                    decision.policy_version,
                    decision.verdict.value,
                    [c.value for c in decision.reason_codes],
                    Jsonb([c.model_dump(mode="json") for c in decision.checks]),
                    list(decision.risk_reward),
                    decision.decided_at,
                ),
            )
            conn.execute(
                """update public.signals set side = %s, proposal = %s, entry_low = %s, entry_high = %s, stop_loss = %s,
                       take_profits = %s, risk_reward = %s, confidence_score = %s, valid_until = %s
                   where signal_id = %s""",
                (
                    side.value,
                    Jsonb(proposal.model_dump(mode="json")),
                    lv.zone.low,
                    lv.zone.high,
                    lv.stop,
                    [lv.target],
                    list(decision.risk_reward),
                    conf,
                    proposal.valid_until,
                    sid,
                ),
            )
            if decision.verdict is RiskVerdict.REJECTED:
                store.move(
                    conn,
                    sid,
                    SignalState.REJECTED,
                    ", ".join(c.value for c in decision.reason_codes),
                    Actor.RISK_ENGINE,
                )
                return SignalState.REJECTED
            store.move(
                conn, sid, SignalState.APPROVED, f"all {len(decision.checks)} risk checks passed", Actor.RISK_ENGINE
            )
        rank_row = conn.execute(
            "select count(*) from public.signals where state = 'PUBLISHED' and confidence_score > %s", (conf,)
        ).fetchone()
        outbox_id = uuid.uuid4()
        msg = TelegramSignalMessage(
            outbox_id=outbox_id,
            idempotency_key=f"sig:{sid}:telegram:publish",
            signal_id=sid,
            risk_decision_id=decision.decision_id,
            rank=min(50, 1 + int(rank_row[0] if rank_row else 0)),
            instrument=symbol,
            market=Market(market),
            direction=side,
            timeframe=Timeframe.H1,
            setup=setup,
            entry_zone=lv.zone,
            stop_loss=lv.stop,
            take_profits=[lv.target],
            risk_reward=list(decision.risk_reward),
            confidence_score=conf,
            confidence_label=confidence_label(conf),
            risk_summary=f"Risk Engine {decision.policy_version}: all checks passed; stop {lv.method.split()[0]} "
            f"structure, R:R {decision.risk_reward[0]}.",
            evidence_refs=evidence,
            created_at=now,
            expires_at=proposal.valid_until,
        )
        store.publish(conn, msg)
        return SignalState.PUBLISHED
