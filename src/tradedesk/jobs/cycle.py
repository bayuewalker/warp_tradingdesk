from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol

from tradedesk.agents.tools import candles_as_of
from tradedesk.core.clock import Clock, bar_close_time, last_closed_open, weekend_closed
from tradedesk.core.logging import get_logger
from tradedesk.core.markets import market_of
from tradedesk.core.schemas import ScoredCandidate, SignalDraft
from tradedesk.core.settings import Bundle, base_symbols
from tradedesk.data.guards import guard_candles
from tradedesk.data.indicators import snapshot
from tradedesk.execution.adapters import NullExecutor
from tradedesk.notify.formatter import format_signal
from tradedesk.prefilter.scoring import score_symbol, select_top
from tradedesk.screener.discovery import TradingViewDiscovery
from tradedesk.screener.filters import atr_band_reason, freshness_reason, weekend_reason
from tradedesk.store import Repository
from tradedesk.validator.rules import SeenSignal, in_blackout, validate

log = get_logger("cycle")


class Analyst(Protocol):
    def analyse(self, candidate: ScoredCandidate, news_status: str, bar_key: str) -> object: ...


def run_cycle(
    repo: Repository,
    clock: Clock,
    bundle: Bundle,
    agent: Analyst,
    source: Callable[[str, str, datetime], Any],
    timeframe: str,
    chat_id: str = "private",
    discovery: TradingViewDiscovery | None = None,
    executor: NullExecutor | None = None,
    news_status: str = "unavailable",
    publish: bool = True,
) -> dict[str, object]:
    now = clock.now()
    bar_open = last_closed_open(now, timeframe)
    as_of = bar_close_time(bar_open, timeframe)
    cycle = repo.start_cycle(timeframe, as_of, now)
    if cycle is None:
        return {"status": "duplicate", "timeframe": timeframe, "bar_close_time": as_of.isoformat()}

    executor = executor or NullExecutor()
    paused = repo.state("paused", "0") == "1"
    quiet = _quiet(now, bundle.schedule)
    _release_held(repo, now, paused, quiet, chat_id)
    symbols = list(base_symbols(bundle.universe))
    base = set(symbols)
    if discovery is not None and bool(_nested(bundle.universe, "discovery", "enabled", True)):
        extras, warning = discovery.discover(base)
        if warning:
            log.warning("discovery_skipped", reason=warning, cycle_id=cycle.id)
        symbols.extend(extras)

    closed_markets = set(bundle.universe.get("weekend_closed_markets", ["gold", "forex"]))  # type: ignore[arg-type]
    gap = bundle.universe.get("weekend_gap_utc", {})
    closed = weekend_closed(as_of) if not isinstance(gap, dict) else weekend_closed(as_of)
    min_atr = float(bundle.universe.get("min_atr_percent", 0.01))  # type: ignore[arg-type]
    max_atr = float(bundle.universe.get("max_atr_percent", 8))  # type: ignore[arg-type]
    events = bundle.blackout.get("events", [])
    window = int(bundle.blackout.get("window_minutes", 30))  # type: ignore[arg-type]
    pass_score = float(bundle.prefilter.get("pass_score", 60))  # type: ignore[arg-type]
    version = bundle.version("prefilter")
    scored: list[ScoredCandidate] = []
    scanned = 0
    for symbol in symbols:
        scanned += 1
        try:
            raw = list(source(symbol, timeframe, as_of))
        except Exception as exc:  # noqa: BLE001 - one feed must not abort the other markets
            _candidate(repo, cycle.id, symbol, None, 0, version, False, {}, {}, {"guard": "FETCH_FAILED", "error": str(exc)})
            continue
        visible = candles_as_of(raw, as_of, timeframe)
        repo.upsert_candles(visible)
        stored = candles_as_of(repo.candles(symbol, timeframe, as_of), as_of, timeframe)
        allow_weekend = market_of(symbol) in closed_markets
        flag = guard_candles(stored, timeframe, as_of, allow_weekend=allow_weekend) or freshness_reason(stored, timeframe, as_of)
        if flag:
            _candidate(repo, cycle.id, symbol, None, 0, version, False, {}, {}, {"guard": flag})
            continue
        snap = snapshot(stored)
        if snap is None:
            _candidate(repo, cycle.id, symbol, None, 0, version, False, {}, {}, {"guard": "DATA_SHORT"})
            continue
        blocked = (
            weekend_reason(symbol, as_of, closed_markets, closed)
            or atr_band_reason(snap, min_atr, max_atr)
        )
        if blocked:
            _candidate(repo, cycle.id, symbol, None, 0, version, False, snap.model_dump(), {}, {"guard": blocked})
            continue
        blackout = in_blackout(symbol, as_of, events if isinstance(events, list) else [], window)
        if blackout is not None:
            _candidate(repo, cycle.id, symbol, None, 0, version, False, snap.model_dump(), {}, {"guard": "NEWS_BLACKOUT"})
            continue
        item = score_symbol(symbol, timeframe, snap, pass_score, discovery=symbol not in base)
        scored.append(item)

    selected = select_top(
        scored,
        int(bundle.prefilter.get("top_n", 5)),  # type: ignore[arg-type]
        pass_score,
        str(bundle.prefilter.get("priority_symbol", "XAU/USD")),
        int(bundle.prefilter.get("reserved_slots", 1)),  # type: ignore[arg-type]
    )
    chosen = {item.symbol for item in selected}
    for item in scored:
        _candidate(
            repo,
            cycle.id,
            item.symbol,
            item.direction,
            item.score,
            version,
            item.symbol in chosen and item.direction is not None,
            item.snapshot.model_dump(),
            item.components.model_dump(),
            {"ambiguous": item.ambiguous, "discovery": item.discovery, "market": item.market},
        )

    history = [
        SeenSignal(row.symbol, row.direction, row.status, row.signal_bar_time)
        for row in repo.signals()
    ]
    published_today = sum(
        1 for row in repo.signals()
        if row.created_at.date() == now.date() and row.status != "REJECTED"
    )
    ready: list[tuple[ScoredCandidate, SignalDraft]] = []
    for item in selected:
        started = clock.now()
        try:
            decision = agent.analyse(item, news_status, as_of.isoformat())
        except Exception as exc:  # noqa: BLE001
            failed_at = clock.now()
            repo.add_agent_run(cycle.id, "full", "error", started, _millis(started, failed_at), 0, 0, "primary", {}, str(exc)[:500])
            continue
        from tradedesk.core.schemas import AgentDecision
        if not isinstance(decision, AgentDecision):
            continue
        result = validate(
            item,
            decision,
            bundle.validator,
            now,
            bar_open,
            history,
            published_today + len(ready),
            _spread(bundle.spreads, item.symbol),
            None,
            paused,
            quiet,
            news_status,
            version,
        )
        finished = clock.now()
        run = repo.add_agent_run(
            cycle.id,
            decision.mode,
            "ok" if result.passed else "rejected",
            started,
            _millis(started, finished),
            decision.tokens_in,
            decision.tokens_out,
            decision.model_path,
            decision.model_dump(),
            None if result.passed else ",".join(result.reason_codes),
        )
        for role, record in getattr(agent, "calls", []):
            repo.add_llm_call(
                run.id,
                str(role),
                record.provider,
                record.model,
                record.tokens_in,
                record.tokens_out,
                record.latency_ms,
                record.fallback,
                200,
            )
        if not result.passed or result.draft is None:
            repo.add_validation(None, None, False, result.reason_codes, result.checks)
            continue
        ready.append((item, result.draft))
        history.append(SeenSignal(
            result.draft.symbol,
            result.draft.direction,
            result.draft.status,
            result.draft.signal_bar_time,
        ))

    ready.sort(key=lambda pair: (
        -pair[1].confidence,
        0 if pair[1].symbol == "XAU/USD" else 1,
        -pair[1].risk_reward,
    ))
    created_rows = []
    if publish:
        for index, (_item, draft) in enumerate(ready, start=1):
            draft.rank = index
            text = format_signal(draft, index, len(ready))
            row, created = repo.insert_signal(draft, cycle.id, chat_id, text)
            repo.add_validation(row.id, None, True, draft.reason_codes, {"rank": index})
            if created and draft.status == "PUBLISHED":
                outcome = executor.submit(draft)
                repo.record_execution(row.id, outcome, now)
            if created:
                created_rows.append(row)

    counts = {
        "scanned": scanned,
        "scored": len(scored),
        "selected": len(selected),
        "published": sum(1 for row in created_rows if row.status == "PUBLISHED"),
        "held": sum(1 for row in created_rows if row.status == "HELD"),
    }
    repo.finish_cycle(cycle, "completed", counts, None, clock.now())
    repo.commit()
    return {"status": "completed", "cycle_id": cycle.id, "bar_close_time": as_of.isoformat(), **counts}


def _candidate(
    repo: Repository,
    cycle_id: str,
    symbol: str,
    direction: str | None,
    score: float,
    version: str,
    selected: bool,
    snapshot_data: dict[str, float],
    components: dict[str, float],
    flags: dict[str, object],
) -> None:
    repo.add_candidate(
        cycle_id,
        symbol,
        market_of(symbol),
        direction,
        score,
        version,
        selected,
        snapshot_data,
        components,
        flags,
    )


def _millis(started: datetime, finished: datetime) -> int:
    return max(0, int((finished - started).total_seconds() * 1000))


def _spread(document: dict[str, Any], symbol: str) -> float:
    table = document.get("spreads", {})
    if isinstance(table, dict) and symbol in table:
        return float(table[symbol])
    return float(document.get("default", 0) or 0)


def _quiet(now: datetime, schedule: dict[str, object]) -> bool:
    window = schedule.get("quiet_hours_utc")
    if not isinstance(window, dict):
        return False
    start = int(window.get("start_hour", 0))
    end = int(window.get("end_hour", 0))
    if start == end:
        return False
    hour = now.hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def _release_held(repo: Repository, now: datetime, paused: bool, quiet: bool, chat_id: str) -> None:
    from tradedesk.notify.formatter import escape_markdown
    from tradedesk.store import utc

    if paused or quiet:
        return
    for row in list(repo.signals()):
        if row.status != "HELD":
            continue
        valid = row.entry_valid_until
        if valid is not None and utc(valid) <= now:
            repo.transition(row, "EXPIRED", "scheduler", now, {"reason": "validity"})
            continue
        repo.transition(row, "PUBLISHED", "scheduler", now, {"reason": "released"})
        text = escape_markdown(
            f"[{row.direction}] {row.symbol} {row.timeframe} #{row.short_id} released. "
            "Reference prices from the data feed; not an order."
        )
        from tradedesk.store import _notification
        repo.session.add(_notification(row.id, chat_id, "signal", text))


def _nested(document: dict[str, object], key: str, child: str, default: object) -> object:
    raw = document.get(key, {})
    if isinstance(raw, dict):
        return raw.get(child, default)
    return default
