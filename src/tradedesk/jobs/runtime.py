from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.engine import Engine

from tradedesk.agents.graph import GraphAgent, StubAgent
from tradedesk.core.clock import SystemClock
from tradedesk.core.logging import get_logger
from tradedesk.core.safety import enforce_worker
from tradedesk.core.settings import Bundle, Settings
from tradedesk.data.adapters import BybitAdapter, TwelveDataAdapter, drop_forming
from tradedesk.data.http import _HttpxGet
from tradedesk.jobs.cycle import _spread, run_cycle
from tradedesk.llm.router import HttpxTransport, LLMRouter
from tradedesk.notify.outbox import Sender, deliver
from tradedesk.notify.telegram import TelegramSender
from tradedesk.outcomes.track import track_outcomes
from tradedesk.screener.discovery import TradingViewDiscovery
from tradedesk.store import Repository, capacity_warning, database_size_bytes, init_database

log = get_logger("worker")


class _TradingViewScanner:
    """Unofficial scanner. A bad status or an unexpected body raises so discovery can skip the cycle."""

    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def scan(self, market: str) -> list[dict[str, Any]]:
        response = self.client.post(
            f"https://scanner.tradingview.com/{market}/scan",
            json={"columns": ["name", "volume"], "range": [0, 15]},
            timeout=10,
        )
        if response.status_code != 200:
            raise ValueError(f"scanner {response.status_code}")
        body = response.json()
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list):
            raise ValueError("unexpected scanner schema")
        rows: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                raise ValueError("unexpected scanner row")
            values = item.get("d")
            volume = values[1] if isinstance(values, list) and len(values) > 1 else 0
            rows.append({"symbol": item.get("s", ""), "volume": volume})
        return rows


def execute(timeframe: str) -> dict[str, object]:
    settings = Settings()
    enforce_worker(settings)
    bundle = Bundle()
    _engine, factory = init_database(settings.database_url)
    session = factory()
    try:
        mode = settings.agent_mode or str(bundle.llm.get("mode", "full"))
        agent: StubAgent | GraphAgent
        router: LLMRouter | None = None
        repo = Repository(session)
        _beat(repo, "running")
        _warn_capacity(_engine)
        if settings.agent_backend == "graph":
            router = LLMRouter(
                bundle.llm,
                settings.nvidia_api_key,
                settings.openrouter_api_key,
                HttpxTransport(httpx.Client()),
                spent_tokens=_spent(repo),
            )
            agent = GraphAgent(router, mode=mode)
        else:
            agent = StubAgent(mode=mode)
        client = httpx.Client()
        bybit = BybitAdapter(_HttpxGet(client))
        twelve = TwelveDataAdapter(_HttpxGet(client), settings.twelvedata_api_key, sleeper=None)
        discovery_cfg = bundle.universe.get("discovery", {})
        discovery = None
        if isinstance(discovery_cfg, dict) and discovery_cfg.get("enabled", True):
            discovery = TradingViewDiscovery(
                _TradingViewScanner(client),
                float(discovery_cfg.get("min_24h_volume_usd", 0)),
                int(discovery_cfg.get("max_extra_crypto", 10)),
                int(discovery_cfg.get("max_extra_forex", 0)),
            )

        def source(symbol: str, tf: str, as_of: datetime) -> list:
            adapter = bybit if symbol.endswith("USDT") else twelve
            since = as_of - timedelta(hours=400 if tf == "1H" else 1600)
            candles = adapter.fetch_candles(symbol, tf, since, 300)
            return drop_forming(candles, as_of, tf)

        result = run_cycle(
            repo,
            SystemClock(),
            bundle,
            agent,
            source,
            timeframe,
            chat_id=settings.telegram_chat_id or "private",
            discovery=discovery,
        )
        sender = TelegramSender(settings.telegram_bot_token) if settings.telegram_bot_token else None
        settle(repo, bundle, router, sender)
        _beat(repo, "idle")
        return result
    except Exception:  # noqa: BLE001 - the worker heartbeat must record the failed cycle
        if "repo" in locals():
            _beat(repo, "error")
        raise
    finally:
        session.close()


def settle(repo: Repository, bundle: Bundle, router: LLMRouter | None, sender: Sender | None) -> None:
    """Paper outcomes, the daily token counter, and the outbox. No broker call."""
    now = SystemClock().now()
    track_outcomes(repo, now, bundle.validator, lambda symbol: _spread(bundle.spreads, symbol))
    if router is not None:
        delta = router.spent - router.spent_at_start
        if delta:
            key = f"llm_tokens:{now.date().isoformat()}"
            current = int(repo.state(key, "0") or "0")
            repo.set_state(key, str(current + delta), "llm", now)
    if sender is not None:
        deliver(repo, sender)
    repo.commit()


def _warn_capacity(engine: Engine) -> None:
    try:
        warning = capacity_warning(database_size_bytes(engine))
    except Exception:  # noqa: BLE001 - a size probe must not stop a paper cycle
        log.warning("database_capacity", reason="size check skipped")
        return
    if warning:
        log.warning("database_capacity", reason=warning)


def _beat(repo: Repository, status: str) -> None:
    now = SystemClock().now()
    repo.set_state("worker_heartbeat", now.isoformat(), "worker", now)
    repo.set_state("worker_status", status, "worker", now)
    repo.commit()


def _spent(repo: Repository) -> int:
    key = f"llm_tokens:{SystemClock().now().date().isoformat()}"
    raw = repo.state(key, "0")
    return int(raw or "0")
