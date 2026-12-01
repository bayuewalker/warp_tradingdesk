"""M2 signal pipeline job handlers (Blueprint §14 M2-M4, ADR-008). Registered on the `worker` process group.

REFRESH_MARKET (1 min): vendor candles + snapshots, expiry sweep, outbox retry sweep.
SCREEN_UNIVERSE (15 min): TradingView scanner + candle structure -> candidate_events (+ DETECTED signals >= 65).
ANALYZE_CANDIDATE: COMMANDER graph -> Risk Engine -> PUBLISHED/REJECTED/EXPIRED.
DELIVER_OUTBOX: Telegram send (dedupe, rate limit, kill switch).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

import psycopg

from warp.contracts.jobs import JobType
from warp.core.settings import Settings
from warp.delivery import telegram
from warp.market import registry
from warp.market import screener as scr
from warp.market.service import MarketDataService, persist
from warp.market.tradingview import ScannerError, TradingViewScanner
from warp.orchestration.graph import Commander
from warp.providers.llm import Router, build_clients
from warp.queue.postgres import ClaimedJob
from warp.signals import expiry

log = logging.getLogger("warp.pipeline")
Conn = psycopg.Connection[Any]
Handler = Callable[[Conn, ClaimedJob], None]

REFRESH_BARS = 30


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        market: MarketDataService | None = None,
        scanner: TradingViewScanner | None = None,
        router_factory: Callable[[Conn], Router] | None = None,
    ) -> None:
        self.settings = settings
        self.market = market or MarketDataService()
        self.scanner = scanner or TradingViewScanner()
        self.router_factory = router_factory or (lambda conn: Router(build_clients(settings), settings, conn))

    def handlers(self) -> dict[JobType, Handler]:
        return {
            JobType.REFRESH_MARKET: self.refresh,
            JobType.SCREEN_UNIVERSE: self.screen,
            JobType.ANALYZE_CANDIDATE: self.analyze,
            JobType.DELIVER_OUTBOX: self.deliver,
        }

    def refresh(self, conn: Conn, job: ClaimedJob) -> None:
        data = self.market.fetch(list(registry.UNIVERSE), REFRESH_BARS)
        for md in data.values():
            persist(conn, md)
        swept = expiry.sweep(conn)
        sent = [telegram.deliver(conn, oid, self.settings) for oid in telegram.due(conn)]
        log.info("market refreshed", extra={"symbols": len(data), **swept, "outbox_retries": len(sent)})

    def screen(self, conn: Conn, job: ClaimedJob) -> None:
        universe = list(registry.UNIVERSE)
        data = self.market.fetch(universe)
        try:
            scan = self.scanner.scan(universe)
        except ScannerError as exc:  # ADR-002 fallback: candle-only screening, never block the pipeline
            log.warning("tradingview scanner unavailable", extra={"error": str(exc)[:120]})
            scan = {}
        created = 0
        for symbol, md in data.items():
            row = scan.get(symbol)
            res = scr.screen(symbol, md.closed, row)
            snap: dict[str, Any] = {"scanner": "ok" if row else "unavailable"}
            if row:
                snap.update({k: round(v, 4) for k, v in asdict(row).items() if k != "close"})
            if res:
                snap.update(
                    {
                        "bias": res.bias.value,
                        "score": res.score,
                        "setup": res.setup,
                        "gate_threshold": scr.THRESHOLD,
                        "bar_time": res.bar_time.isoformat(),
                    }
                )
            persist(conn, md, screen=snap)
            if res and scr.record(conn, res, md.instrument.market.value):
                created += 1
        log.info("universe screened", extra={"symbols": len(data), "scanner_rows": len(scan), "signals": created})

    def analyze(self, conn: Conn, job: ClaimedJob) -> None:
        state = Commander(conn, self.router_factory(conn), self.settings.LLM_MAX_ANALYSES_PER_HOUR).run(job.entity_id)
        log.info("candidate analysed", extra={"signal_id": str(job.entity_id), "state": state.value})

    def deliver(self, conn: Conn, job: ClaimedJob) -> None:
        status = telegram.deliver(conn, job.entity_id, self.settings)
        log.info("outbox delivery", extra={"outbox_id": str(job.entity_id), "status": status})
