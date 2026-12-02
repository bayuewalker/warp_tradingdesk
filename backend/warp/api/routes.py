"""Versioned API routes (M1 PR-007): public status and admin operations. No order or execution routes exist."""

from __future__ import annotations

import logging
import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field

from warp import __version__
from warp.api import desk
from warp.api.auth_limit import AdminDep, client_key
from warp.api.stream import ChangeHub, event_stream
from warp.queue import postgres as queue

router = APIRouter(prefix="/api/v1")
log = logging.getLogger("warp.api")


def _pool(request: Request) -> ConnectionPool[Any]:
    pool: ConnectionPool[Any] | None = request.app.state.pool
    if pool is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database not configured")
    return pool


def _kill_switch(pool: ConnectionPool[Any]) -> dict[str, Any]:
    with pool.connection() as conn:
        row = conn.execute(
            "select enabled, reason, updated_by, updated_at from public.system_controls "
            "where key = 'PUBLICATION_KILL_SWITCH'"
        ).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "kill switch row missing")
    return {"enabled": bool(row[0]), "reason": row[1], "updated_by": row[2], "updated_at": row[3].isoformat()}


PROCESS_ALIVE_S = 120


def _process_summary(pool: ConnectionPool[Any]) -> list[dict[str, Any]]:
    """Aggregate heartbeats per group: alive instance count and whether a scheduler leader is alive (no ids)."""
    with pool.connection() as conn:
        rows = conn.execute(
            """select process_group,
                      count(*) filter (where last_seen_at > now() - make_interval(secs => %s)) as alive,
                      bool_or(coalesce((details ->> 'leader')::boolean, false)
                              and last_seen_at > now() - make_interval(secs => %s)) as leader,
                      max(last_seen_at) as last_seen_at
                 from public.heartbeats group by process_group order by process_group""",
            (PROCESS_ALIVE_S, PROCESS_ALIVE_S),
        ).fetchall()
    out = []
    for group, alive, leader, seen in rows:
        item: dict[str, Any] = {"group": group, "alive": int(alive), "last_seen_at": seen.isoformat()}
        if group == "scheduler":
            item["leader"] = bool(leader)
        out.append(item)
    return out


@router.get("/status")
def public_status(request: Request) -> dict[str, Any]:
    """Public, non-sensitive desk status (§12: no agent traces, instance ids or secrets)."""
    pool: ConnectionPool[Any] | None = request.app.state.pool
    kill: dict[str, Any] | None = None
    processes: list[dict[str, Any]] | None = None
    if pool is not None:
        try:
            kill = {"enabled": _kill_switch(pool)["enabled"]}
            processes = _process_summary(pool)
        except Exception as exc:  # status must stay available when the DB is not
            log.warning("status: database unavailable", extra={"error": type(exc).__name__})
    return {
        "service": "warp-api",
        "version": __version__,
        "mode": "SIGNALS_ONLY",
        "execution": "DISABLED",
        "publication_kill_switch": kill,
        "processes": processes,
    }


@router.get("/desk")
def desk_snapshot(request: Request) -> dict[str, Any]:
    """Everything the dashboard renders, from Postgres in one read-only snapshot (no sample data)."""
    with _pool(request).connection() as conn:
        body = desk.snapshot(conn, request.app.state.settings)
    hub: ChangeHub | None = request.app.state.hub
    body["realtime"] = {"listening": bool(hub and hub.listening), "seq": hub.seq if hub else 0}
    return body


@router.get("/signals/{signal_id}")
def signal_detail(request: Request, signal_id: uuid.UUID) -> dict[str, Any]:
    with _pool(request).connection() as conn:
        body = desk.signal_detail(conn, signal_id)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "signal not found")
    return body


_SYMBOL = re.compile(r"^[A-Z0-9]{3,12}$")


@router.get("/candles/{symbol}")
def candles(request: Request, symbol: str, limit: Annotated[int, Query(ge=10, le=300)] = 80) -> dict[str, Any]:
    if not _SYMBOL.match(symbol):
        raise HTTPException(422, "bad symbol")
    with _pool(request).connection() as conn:
        return {"symbol": symbol, "timeframe": "H1", "candles": desk.candles(conn, symbol, limit)}


@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    """Server-Sent Events: `change` whenever a desk table changes (Postgres LISTEN/NOTIFY), pings every 15 s."""
    hub: ChangeHub | None = request.app.state.hub
    if hub is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "realtime not configured")
    q = hub.subscribe()
    if q is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "too many stream subscribers")
    return StreamingResponse(
        event_stream(hub, q, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post("/admin/scan")
def admin_scan(request: Request, _: AdminDep) -> dict[str, Any]:
    """Queue one SCREEN_UNIVERSE job now (idempotent per minute). Screening only: it can never place an order."""
    from datetime import UTC, datetime

    from warp.contracts.jobs import JobType
    from warp.runtime.scheduler import periodic_job

    now = datetime.now(UTC)
    key = f"manual-screen:{int(now.timestamp()) // 60}"
    with _pool(request).connection() as conn:
        queued = queue.enqueue(conn, periodic_job(JobType.SCREEN_UNIVERSE, key, now, 3))
        conn.execute(
            "insert into public.audit_log (actor, action, target, details) values ('admin-api', 'MANUAL_SCAN', %s, %s)",
            (key, Jsonb({"queued": queued, "client": _redact_ip(client_key(request))})),
        )
    return {"queued": queued, "idempotency_key": key}


@router.get("/admin/queue")
def admin_queue(request: Request, _: AdminDep) -> dict[str, Any]:
    with _pool(request).connection() as conn:
        return queue.stats(conn)


@router.get("/admin/processes")
def admin_processes(request: Request, _: AdminDep) -> dict[str, Any]:
    """Process-group heartbeats (§11): who is alive, and which scheduler instance holds the leader lock."""
    with _pool(request).connection() as conn:
        rows = conn.execute(
            """select process_group, instance_id, last_seen_at, details,
                      extract(epoch from now() - last_seen_at)::float8 as age_s
                 from public.heartbeats order by process_group, instance_id"""
        ).fetchall()
    return {
        "processes": [
            {"group": g, "instance_id": i, "last_seen_at": seen, "age_s": round(age, 1), "details": d}
            for g, i, seen, d, age in rows
        ]
    }


class KillSwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    reason: Annotated[str, Field(min_length=3, max_length=280)]


@router.get("/admin/kill-switch")
def get_kill_switch(request: Request, _: AdminDep) -> dict[str, Any]:
    return _kill_switch(_pool(request))


@router.post("/admin/kill-switch")
def set_kill_switch(request: Request, body: KillSwitchRequest, _: AdminDep) -> dict[str, Any]:
    """Pause or resume signal publication. Writes system_controls and audit_log in one transaction (§12)."""
    actor = "admin-api"
    with _pool(request).connection() as conn, conn.transaction():
        prev = conn.execute(
            "select enabled from public.system_controls where key = 'PUBLICATION_KILL_SWITCH' for update"
        ).fetchone()
        conn.execute(
            "update public.system_controls set enabled = %s, reason = %s, updated_by = %s "
            "where key = 'PUBLICATION_KILL_SWITCH'",
            (body.enabled, body.reason, actor),
        )
        conn.execute(
            "insert into public.audit_log (actor, action, target, details) values (%s, %s, %s, %s)",
            (
                actor,
                "KILL_SWITCH_ENABLED" if body.enabled else "KILL_SWITCH_DISABLED",
                "PUBLICATION_KILL_SWITCH",
                Jsonb(
                    {
                        "reason": body.reason,
                        "previous": bool(prev[0]) if prev else None,
                        "client": _redact_ip(client_key(request)),
                    }
                ),
            ),
        )
    return _kill_switch(_pool(request))


def _redact_ip(value: str) -> str:
    """Audit log holds no raw IPs (§12): keep a non-reversible prefix for correlation."""
    import hashlib

    return "ip:" + hashlib.sha256(("warp-audit-salt:" + value).encode()).hexdigest()[:12]


@router.get("/admin/audit")
def admin_audit(request: Request, _: AdminDep, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    with _pool(request).connection() as conn:
        rows = conn.execute(
            "select id, actor, action, target, details, occurred_at from public.audit_log order by id desc limit %s",
            (limit,),
        ).fetchall()
    return [
        {"id": r[0], "actor": r[1], "action": r[2], "target": r[3], "details": r[4], "occurred_at": r[5].isoformat()}
        for r in rows
    ]