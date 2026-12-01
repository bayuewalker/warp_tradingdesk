"""Telegram outbox delivery (§9, PR-025): at-least-once from the transactional outbox, deduplicated by the outbox
idempotency key and the SENT status, rate-limited, and held while the publication kill switch is on."""

from __future__ import annotations

import html
import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

import httpx
import psycopg

from warp.contracts.telegram import TelegramSignalMessage
from warp.core.settings import Settings
from warp.market import registry

log = logging.getLogger("warp.telegram")
Conn = psycopg.Connection[Any]

API: Final = "https://api.telegram.org"
MIN_INTERVAL: Final = timedelta(seconds=5)
MAX_PER_HOUR: Final = 12
HOLD: Final = timedelta(seconds=60)


DEFERRED: Final = "DEFERRED"


def chat_ids(settings: Settings) -> list[str]:
    raw = settings.TELEGRAM_ALLOWED_CHAT_IDS or ""
    return [c.strip() for c in raw.split(",") if c.strip().lstrip("-").isdigit()]


def render(m: TelegramSignalMessage) -> str:
    inst = registry.get(m.instrument)

    def f(v: Decimal) -> str:
        return inst.fmt(v)

    arrow = "🟢 LONG" if m.direction.value == "LONG" else "🔴 SHORT"
    tps = " / ".join(f(t) for t in m.take_profits)
    rr = " / ".join(f"{r}" for r in m.risk_reward)
    return (
        f"🛰 <b>W.A.R.P SIGNAL #{m.rank}</b> · {html.escape(m.instrument)} {arrow} ({m.timeframe.value})\n"
        f"Setup: {html.escape(m.setup)}\n"
        f"Entry zone: <code>{f(m.entry_zone.low)} - {f(m.entry_zone.high)}</code>\n"
        f"Stop loss: <code>{f(m.stop_loss)}</code>\n"
        f"Take profit: <code>{tps}</code>\n"
        f"R:R (backend): <code>{rr}</code>\n"
        f"Confidence: <code>{m.confidence_score}/100</code> ({m.confidence_label.value}; model score, "
        f"not a win probability)\n"
        f"Valid until: {m.expires_at.strftime('%Y-%m-%d %H:%M')} UTC\n"
        f"{html.escape(m.risk_summary)}\n"
        f"⚠️ <i>Signals only · no order was placed · not financial advice.</i>"
    )


def _defer(conn: Conn, outbox_id: uuid.UUID, why: str) -> str:
    conn.execute(
        "update public.outbox_messages set next_attempt_at = now() + %s, last_error = %s where outbox_id = %s",
        (HOLD, why, outbox_id),
    )
    log.info("telegram delivery deferred", extra={"outbox_id": str(outbox_id), "reason": why})
    return DEFERRED


def deliver(conn: Conn, outbox_id: uuid.UUID, settings: Settings, http: httpx.Client | None = None) -> str:
    """Send one outbox message. Returns SENT / FAILED / DEAD, or DEFERRED (kill switch, rate limit, disabled);
    deferred and failed messages are picked up again by `due()` from the periodic sweep."""
    with conn.transaction():
        row = conn.execute(
            """select o.status, o.payload, o.attempts, o.max_attempts, s.state
                 from public.outbox_messages o left join public.signals s on s.signal_id = o.signal_id
                where o.outbox_id = %s for update of o""",
            (outbox_id,),
        ).fetchone()
        if row is None:
            raise LookupError(f"unknown outbox message {outbox_id}")
        status, payload, attempts, max_attempts, signal_state = row
        if status in ("SENT", "DEAD"):
            return str(status)  # dedupe: never send twice
        if signal_state != "PUBLISHED":
            conn.execute(
                "update public.outbox_messages set status = 'DEAD', last_error = %s where outbox_id = %s",
                (f"signal is {signal_state}; not sent", outbox_id),
            )
            return "DEAD"
        kill = conn.execute(
            "select enabled from public.system_controls where key = 'PUBLICATION_KILL_SWITCH'"
        ).fetchone()
        if kill and kill[0]:
            return _defer(conn, outbox_id, "publication kill switch is on; message held")
        if not settings.TELEGRAM_DELIVERY_ENABLED or not settings.TELEGRAM_BOT_TOKEN or not chat_ids(settings):
            return _defer(conn, outbox_id, "telegram delivery is not enabled/configured")
        rate = conn.execute(
            """select max(sent_at), count(*) filter (where sent_at > now() - interval '1 hour')
                 from public.outbox_messages where status = 'SENT'"""
        ).fetchone()
        now = datetime.now(UTC)
        if rate and rate[0] and now - rate[0] < MIN_INTERVAL:
            return _defer(conn, outbox_id, "rate limit: minimum interval between messages")
        if rate and int(rate[1]) >= MAX_PER_HOUR:
            return _defer(conn, outbox_id, "rate limit: hourly cap reached")
        conn.execute(
            "update public.outbox_messages set status = 'SENDING', attempts = attempts + 1, "
            "lease_expires_at = now() + interval '2 minutes' where outbox_id = %s",
            (outbox_id,),
        )
    message = TelegramSignalMessage.model_validate(payload)
    text = render(message)
    token = settings.TELEGRAM_BOT_TOKEN.get_secret_value() if settings.TELEGRAM_BOT_TOKEN else ""
    client = http or httpx.Client(base_url=API, timeout=15)
    ids: list[str] = []
    error: str | None = None
    for chat in chat_ids(settings):
        try:
            r = client.post(
                f"/bot{token}/sendMessage",
                json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            )
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code == 200 and body.get("ok"):
                ids.append(f"{chat}:{body['result']['message_id']}")
            else:
                error = f"telegram HTTP {r.status_code}: {str(body.get('description', ''))[:120]}"
        except httpx.HTTPError as exc:
            error = f"telegram transport error: {type(exc).__name__}"
    with conn.transaction():
        if ids:
            conn.execute(
                """update public.outbox_messages set status = 'SENT', sent_at = now(), provider_message_id = %s,
                       last_error = %s, lease_expires_at = null where outbox_id = %s""",
                (",".join(ids), error, outbox_id),
            )
            conn.execute(
                "insert into public.audit_log (actor, action, target, details) values ('telegram', 'SIGNAL_SENT', %s, "
                "jsonb_build_object('messages', %s::int))",
                (str(message.signal_id), len(ids)),
            )
            return "SENT"
        final = "DEAD" if attempts + 1 >= max_attempts else "FAILED"
        conn.execute(
            """update public.outbox_messages set status = %s, last_error = %s, lease_expires_at = null,
                   next_attempt_at = now() + interval '1 minute' * power(2, least(attempts, 6))
               where outbox_id = %s""",
            (final, error, outbox_id),
        )
    log.warning("telegram delivery failed", extra={"outbox_id": str(outbox_id), "status": final})
    return final


def due(conn: Conn, limit: int = 5) -> list[uuid.UUID]:
    """Outbox messages to (re)try: pending/failed and due, or SENDING with an expired lease (crashed sender)."""
    rows = conn.execute(
        """select outbox_id from public.outbox_messages
            where (status in ('PENDING', 'FAILED') and next_attempt_at <= now())
               or (status = 'SENDING' and lease_expires_at < now())
            order by created_at limit %s""",
        (limit,),
    ).fetchall()
    return [r[0] for r in rows]
