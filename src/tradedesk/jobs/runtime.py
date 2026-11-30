from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import httpx

from tradedesk.agents.graph import GraphAgent, StubAgent
from tradedesk.core.clock import SystemClock
from tradedesk.core.settings import Bundle, Settings
from tradedesk.data.adapters import BybitAdapter, TwelveDataAdapter, drop_forming
from tradedesk.data.http import _HttpxGet
from tradedesk.jobs.cycle import run_cycle
from tradedesk.llm.router import HttpxTransport, LLMRouter
from tradedesk.screener.discovery import TradingViewDiscovery
from tradedesk.store import Repository, init_database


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
    bundle = Bundle()
    _engine, factory = init_database(settings.database_url)
    session = factory()
    try:
        mode = settings.agent_mode or str(bundle.llm.get("mode", "full"))
        agent: StubAgent | GraphAgent
        if settings.agent_backend == "graph":
            router = LLMRouter(
                bundle.llm,
                settings.nvidia_api_key,
                settings.openrouter_api_key,
                HttpxTransport(httpx.Client()),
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

        return run_cycle(
            Repository(session),
            SystemClock(),
            bundle,
            agent,
            source,
            timeframe,
            chat_id="private",
            discovery=discovery,
        )
    finally:
        session.close()
