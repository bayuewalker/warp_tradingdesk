"""Signal expiry / invalidation (§6 signals-only): PUBLISHED -> EXPIRED at valid_until, -> INVALIDATED when the
latest vendor price trades through the stop. Stuck graphs (ANALYZING > 20 min) expire (fail closed)."""

from __future__ import annotations

from typing import Any

import psycopg

from warp.contracts.lifecycle import Actor, SignalState
from warp.signals import store

Conn = psycopg.Connection[Any]


def sweep(conn: Conn) -> dict[str, int]:
    out = {"expired": 0, "invalidated": 0, "stuck": 0}
    rows = conn.execute(
        """select s.signal_id, s.side, s.stop_loss, s.valid_until < now() as past, m.last_price
             from public.signals s left join public.market_snapshots m on m.symbol = s.instrument
            where s.state = 'PUBLISHED'"""
    ).fetchall()
    for sid, side, stop, past, price in rows:
        with conn.transaction():
            breached = (
                price is not None
                and stop is not None
                and ((side == "LONG" and price <= stop) or (side == "SHORT" and price >= stop))
            )
            if breached:
                store.move(
                    conn, sid, SignalState.INVALIDATED, f"price {price} traded through stop {stop}", Actor.SCHEDULER
                )
                out["invalidated"] += 1
            elif past:
                store.move(conn, sid, SignalState.EXPIRED, "validity window ended", Actor.SCHEDULER)
                out["expired"] += 1
    stuck = conn.execute(
        "select signal_id from public.signals where state = 'ANALYZING' and updated_at < now() - interval '20 minutes'"
    ).fetchall()
    for (sid,) in stuck:
        with conn.transaction():
            store.move(conn, sid, SignalState.EXPIRED, "analysis timed out (fail closed)", Actor.SCHEDULER)
            out["stuck"] += 1
    return out
