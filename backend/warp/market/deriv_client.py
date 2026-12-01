"""Deriv public WebSocket candle reader (ADR-008). Every request passes the market-data-only guard in warp.market.deriv;
there is no code path that authenticates or sends anything else."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from websockets.sync.client import connect

from warp.market.deriv import DERIV_PUBLIC_WS_URL, candles_request, validate_request, validate_url
from warp.market.indicators import Candle, validate_series

TIMEOUT_S = 15.0


class DerivDataError(RuntimeError):
    """The public endpoint returned an error or an unexpected shape."""


class DerivPublicClient:
    def __init__(self, url: str = DERIV_PUBLIC_WS_URL, timeout_s: float = TIMEOUT_S) -> None:
        self.url = validate_url(url)
        self.timeout_s = timeout_s

    def _exchange(self, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        checked = [validate_request(r) for r in requests]  # guard before the socket even opens
        out: list[dict[str, Any]] = []
        with connect(self.url, open_timeout=self.timeout_s, close_timeout=5) as ws:
            for req in checked:
                ws.send(json.dumps(req))
                raw = ws.recv(timeout=self.timeout_s)
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    raise DerivDataError("non-object response")
                if "error" in msg:
                    err = msg["error"] if isinstance(msg["error"], dict) else {}
                    raise DerivDataError(f"deriv error {err.get('code', '?')}")
                out.append(msg)
        return out

    def candles_many(self, symbols: list[str], granularity: int, count: int) -> dict[str, list[Candle]]:
        """Fetch candles for several frx* symbols over one connection."""
        msgs = self._exchange([candles_request(s, granularity, count) for s in symbols])
        return {s: parse_candles(m) for s, m in zip(symbols, msgs, strict=True)}


def parse_candles(msg: dict[str, Any]) -> list[Candle]:
    if msg.get("msg_type") != "candles" or not isinstance(msg.get("candles"), list):
        raise DerivDataError("unexpected deriv response shape")
    out = []
    for c in msg["candles"]:
        try:
            out.append(
                Candle(
                    open_time=datetime.fromtimestamp(int(c["epoch"]), UTC),
                    open=float(c["open"]),
                    high=float(c["high"]),
                    low=float(c["low"]),
                    close=float(c["close"]),
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DerivDataError("malformed deriv candle") from exc
    return validate_series(out)
