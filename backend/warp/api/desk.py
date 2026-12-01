"""Desk read model for the dashboard (§10, M5 PR-022…026). Every number comes from Postgres; nothing is sampled or
simulated. Public payloads omit instance ids, chat ids, prompts and secrets (§12)."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

import psycopg

from warp.contracts.telegram import TelegramSignalMessage
from warp.core.settings import Settings
from warp.delivery import telegram
from warp.market import registry
from warp.market import screener as scr
from warp.risk.engine import POLICY

Conn = psycopg.Connection[Any]

ACTIVE_STATES: Final = ("PUBLISHED", "ACTIVE")
RUNNING_STATES: Final = ("DETECTED", "ANALYZING", "VALIDATING", "APPROVED")
AGENTS: Final = ("COMMANDER", "VANTAGE", "ATLAS", "ORACLE", "QUANT", "SENTINEL", "AEGIS")
PROCESS_ALIVE_S: Final = 120
LIMIT: Final = 60
SPARK_BARS: Final = 40


def _num(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, list):
        return [_num(x) for x in v]
    return v


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def _rows(conn: Conn, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    cols = [d.name for d in cur.description or []]
    out = []
    for r in cur.fetchall():
        item = {}
        for k, v in zip(cols, r, strict=True):
            item[k] = _iso(v) if isinstance(v, datetime) else str(v) if isinstance(v, uuid.UUID) else _num(v)
        out.append(item)
    return out


def _message_ref(provider_message_id: str | None) -> str | None:
    """Outbox stores `chat:message` pairs; the public view keeps only message ids (chat ids stay private)."""
    if not provider_message_id:
        return None
    return ",".join(p.rsplit(":", 1)[-1] for p in provider_message_id.split(","))


def snapshot(conn: Conn, settings: Settings) -> dict[str, Any]:
    now = conn.execute("select now()").fetchone()[0]  # type: ignore[index]
    kill = _rows(
        conn,
        "select enabled, updated_at from public.system_controls where key = 'PUBLICATION_KILL_SWITCH'",
    )
    processes = _rows(
        conn,
        """select process_group as "group",
                  count(*) filter (where last_seen_at > now() - make_interval(secs => %s))::int as alive,
                  count(*)::int as instances,
                  bool_or(coalesce((details ->> 'leader')::boolean, false)
                          and last_seen_at > now() - make_interval(secs => %s)) as leader,
                  max(last_seen_at) as last_seen_at,
                  round(extract(epoch from now() - max(last_seen_at))::numeric, 1) as age_s
             from public.heartbeats group by process_group order by process_group""",
        (PROCESS_ALIVE_S, PROCESS_ALIVE_S),
    )
    snaps = {
        r["symbol"]: r
        for r in _rows(
            conn,
            """select symbol, market, source, last_price, bid, ask, spread, atr, last_candle_at, as_of, session_open,
                      screen, updated_at, round(extract(epoch from now() - as_of)::numeric, 1) as age_s
                 from public.market_snapshots""",
        )
    }
    markets = []
    for inst in registry.UNIVERSE:
        s = snaps.get(inst.symbol)
        markets.append(
            {
                "symbol": inst.symbol,
                "market": inst.market.value,
                "source": inst.source.value,
                "decimals": inst.decimals,
                "unit": inst.unit,
                "max_spread_atr": float(inst.max_spread_atr),
                "snapshot": s,
            }
        )
    candidates = _rows(
        conn,
        """select c.event_id, c.source, c.symbol, c.market, c.timeframe, c.event_type, c.direction_hint,
                  c.event_timestamp, c.received_timestamp, c.raw_payload ->> 'setup' as setup,
                  (c.raw_payload ->> 'score')::int as score, c.raw_payload ->> 'gate' as gate,
                  s.signal_id, s.state as signal_state
             from public.candidate_events c left join public.signals s on s.candidate_event_id = c.event_id
            order by c.received_timestamp desc limit %s""",
        (LIMIT,),
    )
    signals = _rows(
        conn,
        """select s.signal_id, s.instrument, s.market, s.timeframe, s.state, s.state_version, s.side, s.setup,
                  s.entry_low, s.entry_high, s.stop_loss, s.take_profits, s.risk_reward, s.confidence_score, s.rank,
                  s.valid_until, s.published_at, s.created_at, s.updated_at,
                  (c.raw_payload ->> 'score')::int as score, s.proposal ->> 'entry_type' as entry_type
             from public.signals s left join public.candidate_events c on c.event_id = s.candidate_event_id
            order by s.created_at desc limit %s""",
        (LIMIT,),
    )
    latest_agents = _rows(
        conn,
        """select distinct on (agent) agent, status, recommendation, confidence_score, provider, model, fallback_used,
                  latency_ms, coalesce(prompt_tokens, 0) + coalesce(completion_tokens, 0) as tokens,
                  result ->> 'summary' as summary, signal_id, finished_at
             from public.agent_runs order by agent, created_at desc""",
    )
    last_run = conn.execute(
        "select signal_id from public.agent_runs where agent = 'COMMANDER' order by created_at desc limit 1"
    ).fetchone()
    trace = run_trace(conn, last_run[0]) if last_run else []
    providers = _rows(
        conn,
        """select provider, count(*)::int as calls,
                  count(*) filter (where status <> 'COMPLETED')::int as failures,
                  count(*) filter (where fallback_used)::int as fallbacks,
                  round(avg(latency_ms))::int as avg_latency_ms,
                  coalesce(sum(coalesce(prompt_tokens, 0) + coalesce(completion_tokens, 0)), 0)::int as tokens,
                  max(model) as model
             from public.agent_runs
            where provider in ('NVIDIA', 'OPENROUTER') and created_at >= date_trunc('day', now())
            group by provider""",
    )
    outbox = _rows(
        conn,
        """select o.outbox_id, o.signal_id, o.status, o.idempotency_key, o.attempts, o.max_attempts,
                  o.provider_message_id, o.last_error, o.created_at, o.sent_at, o.next_attempt_at, s.instrument
             from public.outbox_messages o left join public.signals s on s.signal_id = o.signal_id
            order by o.created_at desc limit %s""",
        (LIMIT // 2,),
    )
    for o in outbox:
        o["provider_message_id"] = _message_ref(o["provider_message_id"])
    rejections = _rows(
        conn,
        """select code, count(*)::int as n from public.risk_decisions, unnest(reason_codes) as code
            where verdict = 'REJECTED' group by code order by n desc, code""",
    )
    decisions = _rows(
        conn,
        """select d.decision_id, d.signal_id, d.verdict, d.reason_codes, d.risk_reward, d.decided_at,
                  d.policy_version, s.instrument, s.side
             from public.risk_decisions d join public.signals s on s.signal_id = d.signal_id
            order by d.decided_at desc limit %s""",
        (LIMIT // 2,),
    )
    timeline = _rows(
        conn,
        """(select e.occurred_at as ts, 'signal' as kind, s.instrument as symbol, e.from_state, e.to_state,
                   e.actor, e.reason as message, e.signal_id
              from public.signal_events e join public.signals s on s.signal_id = e.signal_id
             order by e.id desc limit 60)
           union all
           (select occurred_at, 'audit', null, null, null, actor, action || coalesce(' · ' || target, ''), null
              from public.audit_log order by id desc limit 20)
           order by ts desc limit 70""",
    )
    queue = _rows(
        conn,
        """select job_type, status, count(*)::int as n from public.jobs
            where status in ('QUEUED', 'RUNNING') or finished_at > now() - interval '1 hour'
            group by job_type, status order by job_type, status""",
    )
    jobs_last = _rows(
        conn,
        """select distinct on (job_type) job_type, status, finished_at, last_error
             from public.jobs where finished_at is not null order by job_type, finished_at desc""",
    )
    counts = _rows(
        conn,
        """select
             (select count(*) from public.candidate_events)::int as candidates_total,
             (select count(*) from public.candidate_events where received_timestamp >= date_trunc('day', now()))::int
                as candidates_today,
             (select count(*) from public.candidate_events where raw_payload ->> 'gate' = 'PASSED')::int
                as candidates_passed,
             (select count(*) from public.signals)::int as signals_total,
             (select count(*) from public.signals where state = any(%s))::int as signals_active,
             (select count(*) from public.signals where state = any(%s))::int as signals_running,
             (select count(*) from public.signals where published_at >= date_trunc('day', now()))::int
                as published_today,
             (select count(*) from public.signals where published_at is not null)::int as published_total,
             (select count(*) from public.risk_decisions)::int as decisions_total,
             (select count(*) from public.risk_decisions where verdict = 'APPROVED')::int as decisions_approved,
             (select count(*) from public.outbox_messages where status in ('PENDING', 'SENDING', 'FAILED'))::int
                as outbox_pending,
             (select count(*) from public.outbox_messages where status = 'SENT')::int as outbox_sent,
             (select count(*) from public.agent_runs)::int as agent_runs_total""",
        (list(ACTIVE_STATES), list(RUNNING_STATES)),
    )[0]
    by_state = _rows(conn, "select state, count(*)::int as n from public.signals group by state order by state")
    by_symbol = _rows(
        conn,
        """select instrument as symbol, count(*)::int as signals,
                  count(*) filter (where published_at is not null)::int as published,
                  count(*) filter (where state = 'REJECTED')::int as rejected,
                  round(avg(risk_reward[1]), 2) as avg_rr, round(avg(confidence_score))::int as avg_conf
             from public.signals group by instrument order by instrument""",
    )
    activity = _rows(
        conn,
        """select h.bucket,
                  (select count(*) from public.candidate_events c
                    where c.received_timestamp >= h.bucket and c.received_timestamp < h.bucket + interval '1 hour')::int
                    as candidates,
                  (select count(*) from public.risk_decisions d
                    where d.decided_at >= h.bucket and d.decided_at < h.bucket + interval '1 hour')::int as decisions,
                  (select count(*) from public.signals s
                    where s.published_at >= h.bucket and s.published_at < h.bucket + interval '1 hour')::int
                    as published
             from generate_series(date_trunc('hour', now()) - interval '23 hours', date_trunc('hour', now()),
                                  interval '1 hour') as h(bucket)
            order by h.bucket""",
    )
    sparks: dict[str, list[list[float]]] = {}
    for sym, o, h, lo, c in conn.execute(
        """select symbol, open, high, low, close from (
             select symbol, open_time, open, high, low, close,
                    row_number() over (partition by symbol order by open_time desc) as rn
               from public.candles where timeframe = 'H1') t
            where rn <= %s order by symbol, open_time""",
        (SPARK_BARS,),
    ).fetchall():
        sparks.setdefault(sym, []).append([float(o), float(h), float(lo), float(c)])
    return {
        "generated_at": now.isoformat(),
        "activity": activity,
        "sparks": sparks,
        "mode": "SIGNALS_ONLY",
        "execution": "DISABLED",
        "kill_switch": kill[0] if kill else None,
        "processes": processes,
        "markets": markets,
        "candidates": candidates,
        "signals": signals,
        "agents": latest_agents,
        "trace": trace,
        "providers": providers,
        "provider_config": {
            "primary": {
                "provider": "NVIDIA",
                "model": settings.NVIDIA_MODEL_DEFAULT,
                "configured": bool(settings.NVIDIA_API_KEY and settings.NVIDIA_MODEL_DEFAULT),
                "daily_calls": settings.LLM_NVIDIA_DAILY_CALLS,
            },
            "fallback": {
                "provider": "OPENROUTER",
                "model": settings.OPENROUTER_MODEL_DEFAULT,
                "configured": bool(settings.OPENROUTER_API_KEY and settings.OPENROUTER_MODEL_DEFAULT),
                "daily_calls": settings.LLM_OPENROUTER_DAILY_CALLS,
                "daily_tokens": settings.LLM_OPENROUTER_DAILY_TOKENS,
            },
            "max_analyses_per_hour": settings.LLM_MAX_ANALYSES_PER_HOUR,
        },
        "outbox": outbox,
        "decisions": decisions,
        "rejections": rejections,
        "timeline": timeline,
        "queue": queue,
        "jobs_last": jobs_last,
        "counts": counts,
        "analytics": {"by_state": by_state, "by_symbol": by_symbol},
        "policy": {
            **{k: _num(v) for k, v in asdict(POLICY).items()},
            "screen_threshold": scr.THRESHOLD,
            "screen_cooldown_h": scr.COOLDOWN.total_seconds() / 3600,
        },
        "flags": {
            "PIPELINE_ENABLED": settings.PIPELINE_ENABLED,
            "TELEGRAM_DELIVERY_ENABLED": settings.TELEGRAM_DELIVERY_ENABLED,
            "PAPER_TRADING_ENABLED": settings.PAPER_TRADING_ENABLED,
            "LIVE_EXECUTION_ENABLED": settings.LIVE_EXECUTION_ENABLED,
            "MT5_EXECUTION_ENABLED": settings.MT5_EXECUTION_ENABLED,
            "THREECOMMAS_EXECUTION_ENABLED": settings.THREECOMMAS_EXECUTION_ENABLED,
        },
        "telegram": {
            "configured": bool(settings.TELEGRAM_BOT_TOKEN and telegram.chat_ids(settings)),
            "chats": len(telegram.chat_ids(settings)),
            "min_interval_s": telegram.MIN_INTERVAL.total_seconds(),
            "max_per_hour": telegram.MAX_PER_HOUR,
        },
    }


def run_trace(conn: Conn, signal_id: uuid.UUID) -> list[dict[str, Any]]:
    return _rows(
        conn,
        """select agent, status, recommendation, confidence_score, provider, model, fallback_used, fallback_reason,
                  latency_ms, prompt_tokens, completion_tokens, prompt_version, result ->> 'summary' as summary,
                  result -> 'risk_flags' as risk_flags, error, started_at, finished_at, signal_id
             from public.agent_runs where signal_id = %s order by started_at, agent""",
        (signal_id,),
    )


def signal_detail(conn: Conn, signal_id: uuid.UUID) -> dict[str, Any] | None:
    sig = _rows(
        conn,
        """select s.*, c.raw_payload ->> 'score' as score, c.source as candidate_source,
                  c.raw_payload -> 'components' as score_components
             from public.signals s left join public.candidate_events c on c.event_id = s.candidate_event_id
            where s.signal_id = %s""",
        (signal_id,),
    )
    if not sig:
        return None
    events = _rows(
        conn,
        """select sequence, from_state, to_state, reason, actor, occurred_at
             from public.signal_events where signal_id = %s order by sequence""",
        (signal_id,),
    )
    decision = _rows(
        conn,
        """select verdict, reason_codes, checks, risk_reward, policy_version, decided_at
             from public.risk_decisions where signal_id = %s order by decided_at desc limit 1""",
        (signal_id,),
    )
    outbox = _rows(
        conn,
        """select status, idempotency_key, attempts, max_attempts, provider_message_id, last_error, created_at,
                  sent_at, payload from public.outbox_messages where signal_id = %s order by created_at""",
        (signal_id,),
    )
    for o in outbox:
        o["provider_message_id"] = _message_ref(o["provider_message_id"])
        try:
            o["text"] = telegram.render(TelegramSignalMessage.model_validate(o.pop("payload")))
        except Exception:  # a malformed payload must not break the inspector
            o["text"] = None
    return {
        "signal": sig[0],
        "events": events,
        "decision": decision[0] if decision else None,
        "outbox": outbox,
        "trace": run_trace(conn, signal_id),
    }


def candles(conn: Conn, symbol: str, limit: int) -> list[list[Any]]:
    rows = conn.execute(
        """select open_time, open, high, low, close from public.candles
            where symbol = %s and timeframe = 'H1' order by open_time desc limit %s""",
        (symbol, limit),
    ).fetchall()
    return [[r[0].isoformat(), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in reversed(rows)]
