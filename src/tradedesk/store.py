from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from tradedesk.core.models import (
    AgentRunRow,
    AuditLogRow,
    Base,
    CandidateRow,
    CandleRow,
    CycleRow,
    ExecutionAttemptRow,
    LlmCallRow,
    NotificationRow,
    OutcomeRow,
    SignalEventRow,
    SignalRow,
    SystemStateRow,
    ValidationRow,
)
from tradedesk.core.schemas import Candle, ExecutionResult, SignalDraft, new_id, short_id_from


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    options = postgres_engine_options(url)
    return create_engine(url, **options)


def postgres_engine_options(url: str) -> dict[str, object]:
    """Small server-side pool. Transaction pooler mode cannot keep prepared statements."""
    port = urlparse(url).port
    connect_args: dict[str, object] = {"connect_timeout": 10}
    if "sslmode=" not in url:
        connect_args["sslmode"] = "require"
    if port == 6543:
        connect_args["prepare_threshold"] = None
        pool_size = 1
    else:
        pool_size = 2
    return {
        "pool_pre_ping": True,
        "pool_size": pool_size,
        "max_overflow": 0,
        "pool_timeout": 10,
        "connect_args": connect_args,
    }


FREE_PLAN_BYTES = 500 * 1024 * 1024
_CAPACITY_WARN_BYTES = int(FREE_PLAN_BYTES * 0.8)


def capacity_warning(size_bytes: int | None) -> str | None:
    """Name the free-plan limit when a Postgres database is close to it. sqlite has no such cap here."""
    if size_bytes is None:
        return None
    if size_bytes >= FREE_PLAN_BYTES:
        return "database size is at the Supabase free-plan limit of 500 MB"
    if size_bytes >= _CAPACITY_WARN_BYTES:
        return "database size is near the Supabase free-plan limit of 500 MB"
    return None


def database_size_bytes(engine: Engine) -> int | None:
    if engine.dialect.name != "postgresql":
        return None
    with engine.connect() as connection:
        value = connection.execute(text("SELECT pg_database_size(current_database())")).scalar()
    return int(value) if isinstance(value, int) else None


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class Repository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def commit(self) -> None:
        self.session.commit()

    def upsert_candles(self, candles: list[Candle]) -> int:
        added = 0
        for candle in candles:
            exists = self.session.scalar(
                select(CandleRow.id).where(
                    CandleRow.symbol == candle.symbol,
                    CandleRow.timeframe == candle.timeframe,
                    CandleRow.open_time == utc(candle.open_time),
                    CandleRow.source == candle.source,
                )
            )
            if exists is not None:
                continue
            self.session.add(CandleRow(
                symbol=candle.symbol,
                timeframe=candle.timeframe,
                open_time=utc(candle.open_time),
                source=candle.source,
                open=candle.open,
                high=candle.high,
                low=candle.low,
                close=candle.close,
                volume=candle.volume,
            ))
            added += 1
        self.session.flush()
        return added

    def latest_close(self, symbol: str, timeframe: str) -> float | None:
        row = self.session.scalar(
            select(CandleRow)
            .where(CandleRow.symbol == symbol, CandleRow.timeframe == timeframe)
            .order_by(CandleRow.open_time.desc())
        )
        return None if row is None else row.close

    def candles(self, symbol: str, timeframe: str, as_of: datetime) -> list[Candle]:
        rows = self.session.scalars(
            select(CandleRow)
            .where(CandleRow.symbol == symbol, CandleRow.timeframe == timeframe, CandleRow.open_time <= utc(as_of))
            .order_by(CandleRow.open_time)
        ).all()
        return [
            Candle(
                symbol=row.symbol,
                timeframe=row.timeframe,
                open_time=utc(row.open_time),
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
                source=row.source,
            )
            for row in rows
        ]

    def start_cycle(self, timeframe: str, bar_close: datetime, started: datetime) -> CycleRow | None:
        existing = self.session.scalar(
            select(CycleRow).where(
                CycleRow.timeframe == timeframe,
                CycleRow.bar_close_time == utc(bar_close),
            )
        )
        if existing is not None:
            return None
        row = CycleRow(
            id=new_id(),
            timeframe=timeframe,
            bar_close_time=utc(bar_close),
            status="running",
            started_at=utc(started),
            finished_at=None,
            counts={},
            error=None,
        )
        try:
            with self.session.begin_nested():
                self.session.add(row)
                self.session.flush()
        except IntegrityError:
            return None
        return row

    def finish_cycle(self, cycle: CycleRow, status: str, counts: dict[str, int], error: str | None, finished: datetime) -> None:
        cycle.status = status
        cycle.counts = counts
        cycle.error = error
        cycle.finished_at = utc(finished)

    def add_candidate(
        self,
        cycle_id: str,
        symbol: str,
        market: str,
        direction: str | None,
        score: float,
        version: str,
        selected: bool,
        snapshot: dict[str, float],
        components: dict[str, float],
        flags: dict[str, object],
    ) -> CandidateRow:
        row = CandidateRow(
            id=new_id(),
            cycle_id=cycle_id,
            symbol=symbol,
            market=market,
            direction_bias=direction,
            screener_flags=flags,
            indicator_snapshot=snapshot,
            prefilter_score=score,
            prefilter_version=version,
            selected=1 if selected else 0,
            components=components,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def add_agent_run(
        self,
        candidate_id: str,
        mode: str,
        status: str,
        started: datetime,
        duration_ms: int,
        tokens_in: int,
        tokens_out: int,
        model_path: str,
        decision: dict[str, object],
        error: str | None,
    ) -> AgentRunRow:
        row = AgentRunRow(
            id=new_id(),
            candidate_id=candidate_id,
            mode=mode,
            status=status,
            started_at=utc(started),
            duration_ms=duration_ms,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            model_path=model_path,
            decision=decision,
            error=error,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def add_llm_call(self, run_id: str, role: str, provider: str, model_id: str, tokens_in: int, tokens_out: int, latency_ms: int, fallback: bool, http_status: int) -> None:
        self.session.add(LlmCallRow(
            agent_run_id=run_id,
            role=role,
            provider=provider,
            model_id=model_id,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            fallback=1 if fallback else 0,
            http_status=http_status,
        ))

    def signals(self) -> list[SignalRow]:
        return list(self.session.scalars(select(SignalRow).order_by(SignalRow.created_at)).all())

    def insert_signal(self, draft: SignalDraft, cycle_id: str, chat_id: str, text: str) -> tuple[SignalRow, bool]:
        key = idempotency_key(draft.symbol, draft.timeframe, draft.direction, draft.signal_bar_time)
        existing = self.session.scalar(select(SignalRow).where(SignalRow.idempotency_key == key))
        if existing is not None:
            return existing, False
        row = _signal_row(draft, cycle_id, key)
        for _attempt in range(5):
            try:
                with self.session.begin_nested():
                    self.session.add(row)
                    self.session.add(SignalEventRow(
                        signal_id=row.id,
                        from_status="",
                        to_status=row.status,
                        at=utc(draft.created_at),
                        actor="validator",
                        detail={"reason_codes": draft.reason_codes},
                    ))
                    if draft.status == "PUBLISHED":
                        self.session.add(_notification(row.id, chat_id, "signal", text))
                    self.session.flush()
                return row, True
            except IntegrityError:
                found = self.session.scalar(select(SignalRow).where(SignalRow.idempotency_key == key))
                if found is not None:
                    return found, False
                replacement = short_id_from(new_id())
                text = text.replace(draft.short_id, replacement)
                draft.short_id = replacement
                row = _signal_row(draft, cycle_id, key)
        raise RuntimeError("short id collision")

    def add_validation(self, signal_id: str | None, candidate_id: str | None, passed: bool, reasons: list[str], checks: dict[str, object]) -> None:
        self.session.add(ValidationRow(
            signal_id=signal_id,
            candidate_id=candidate_id,
            passed=1 if passed else 0,
            reason_codes=reasons,
            checks=checks,
        ))

    def set_ranks(self, rows: list[SignalRow]) -> None:
        ordered = sorted(rows, key=lambda row: (-row.confidence, 0 if row.symbol == "XAU/USD" else 1, -row.risk_reward))
        for index, row in enumerate(ordered, start=1):
            row.rank = index

    def transition(self, row: SignalRow, status: str, actor: str, at: datetime, detail: dict[str, object]) -> None:
        previous = row.status
        row.status = status
        self.session.add(SignalEventRow(
            signal_id=row.id,
            from_status=previous,
            to_status=status,
            at=utc(at),
            actor=actor,
            detail=detail,
        ))

    def state(self, key: str, default: str = "") -> str:
        row = self.session.get(SystemStateRow, key)
        return row.value if row else default

    def set_state(self, key: str, value: str, actor: str, at: datetime) -> None:
        row = self.session.get(SystemStateRow, key)
        if row is None:
            self.session.add(SystemStateRow(key=key, value=value, updated_at=utc(at), updated_by=actor))
        else:
            row.value = value
            row.updated_at = utc(at)
            row.updated_by = actor
        self.session.add(AuditLogRow(at=utc(at), actor=actor, action=key, detail={"value": value}))

    def pending_notifications(self) -> list[NotificationRow]:
        return list(self.session.scalars(
            select(NotificationRow).where(NotificationRow.status == "pending").order_by(NotificationRow.id)
        ).all())

    def claim_notification(self, row: NotificationRow, now: datetime | None = None, lease_seconds: int = 120) -> bool:
        moment = utc(now) if now is not None else utc(datetime.now(UTC))
        payload = dict(row.payload)
        payload["idempotency_key"] = row.id
        payload["claim_expires_at"] = (moment + timedelta(seconds=lease_seconds)).isoformat()
        cursor = self.session.connection().execute(
            update(NotificationRow)
            .where(NotificationRow.id == row.id, NotificationRow.status == "pending")
            .values(status="sending", payload=payload)
        )
        if (cursor.rowcount or 0) != 1:
            return False
        row.status = "sending"
        row.payload = payload
        self.session.flush()
        return True

    def recover_expired_claims(self, now: datetime) -> int:
        """Return abandoned sends to pending. Telegram has no idempotency key, so a recovered row can be delivered again."""
        moment = utc(now)
        recovered = 0
        rows = self.session.scalars(select(NotificationRow).where(NotificationRow.status == "sending")).all()
        for row in rows:
            if row.sent_message_id:
                continue
            raw = row.payload.get("claim_expires_at") if isinstance(row.payload, dict) else None
            if isinstance(raw, str):
                try:
                    expires = datetime.fromisoformat(raw)
                except ValueError:
                    expires = moment
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=UTC)
                if utc(expires) > moment:
                    continue
            row.status = "pending"
            recovered += 1
        if recovered:
            self.session.flush()
        return recovered

    def mark_notification(self, row: NotificationRow, status: str, error: str | None = None, message_id: str | None = None) -> None:
        row.attempts += 1
        row.status = status
        row.last_error = error
        if message_id is not None:
            row.sent_message_id = message_id
        self.session.flush()

    def record_execution(self, signal_id: str, result: ExecutionResult, at: datetime) -> None:
        self.session.add(ExecutionAttemptRow(
            signal_id=signal_id,
            adapter=result.adapter,
            accepted=1 if result.accepted else 0,
            status=result.status,
            detail=result.detail,
            at=utc(at),
        ))

    def save_outcome(
        self,
        signal_id: str,
        reason: str,
        realised_r: float | None,
        cost_r: float,
        legs: list[dict[str, object]],
        fill_time: datetime | None,
        fill_price: float | None,
    ) -> None:
        existing = self.session.scalar(select(OutcomeRow).where(OutcomeRow.signal_id == signal_id))
        if existing is None:
            self.session.add(OutcomeRow(
                signal_id=signal_id,
                entry_fill_time=utc(fill_time) if fill_time else None,
                entry_fill_price=fill_price,
                exit_legs=legs,
                realised_r=realised_r,
                cost_r=cost_r,
                close_reason=reason,
            ))
            return
        existing.close_reason = reason
        existing.realised_r = realised_r
        existing.cost_r = cost_r
        existing.exit_legs = legs
        existing.entry_fill_time = utc(fill_time) if fill_time else existing.entry_fill_time
        existing.entry_fill_price = fill_price if fill_price is not None else existing.entry_fill_price

    def outcomes(self) -> list[OutcomeRow]:
        return list(self.session.scalars(select(OutcomeRow)).all())

    def candidates(self, cycle_id: str | None = None) -> list[CandidateRow]:
        query = select(CandidateRow)
        if cycle_id is not None:
            query = query.where(CandidateRow.cycle_id == cycle_id)
        return list(self.session.scalars(query).all())

    def runs(self) -> list[AgentRunRow]:
        return list(self.session.scalars(
            select(AgentRunRow).order_by(AgentRunRow.started_at.desc(), AgentRunRow.id.desc())
        ).all())

    def closed_at(self, signal_id: str) -> datetime | None:
        row = self.session.scalar(
            select(SignalEventRow)
            .where(SignalEventRow.signal_id == signal_id, SignalEventRow.to_status.startswith("CLOSED"))
            .order_by(SignalEventRow.at.desc())
        )
        return None if row is None else utc(row.at)

    def llm_calls(self) -> list[LlmCallRow]:
        return list(self.session.scalars(select(LlmCallRow)).all())

    def cycles(self) -> list[CycleRow]:
        return list(self.session.scalars(select(CycleRow).order_by(CycleRow.started_at)).all())

    def notifications(self) -> list[NotificationRow]:
        return list(self.session.scalars(select(NotificationRow)).all())

    def executions(self) -> list[ExecutionAttemptRow]:
        return list(self.session.scalars(select(ExecutionAttemptRow)).all())


def idempotency_key(symbol: str, timeframe: str, direction: str, bar_time: datetime) -> str:
    return f"{symbol}|{timeframe}|{direction}|{utc(bar_time).isoformat()}"


def _signal_row(draft: SignalDraft, cycle_id: str, key: str) -> SignalRow:
    return SignalRow(
        id=draft.signal_id,
        short_id=draft.short_id,
        schema_version=draft.schema_version,
        created_at=utc(draft.created_at),
        symbol=draft.symbol,
        timeframe=draft.timeframe,
        direction=draft.direction,
        signal_bar_time=utc(draft.signal_bar_time),
        reference_price=draft.reference_price,
        atr=draft.atr,
        entry_type=draft.entry.type,
        entry_price=draft.entry.price,
        entry_valid_until=utc(draft.entry.valid_until) if draft.entry.valid_until else None,
        stop_loss=draft.stop_loss,
        take_profit=[item.model_dump() for item in draft.take_profit],
        risk_reward=draft.risk_reward,
        confidence=draft.confidence,
        rank=draft.rank,
        prefilter_score=draft.prefilter_score,
        prefilter_version=draft.prefilter_version,
        agent_mode=draft.agent_mode,
        model_path=draft.model_path,
        risk_votes=dict(draft.risk_votes),
        flags=dict(draft.flags),
        rationale=dict(draft.rationale),
        status=draft.status,
        idempotency_key=key,
        cycle_id=cycle_id,
        reason_codes=list(draft.reason_codes),
    )


def _notification(signal_id: str, chat_id: str, kind: str, text: str) -> NotificationRow:
    return NotificationRow(
        id=new_id(),
        signal_id=signal_id,
        chat_id=chat_id,
        kind=kind,
        payload={"text": text},
        status="pending",
        attempts=0,
        sent_message_id=None,
        last_error=None,
    )


def init_database(url: str, attempts: int = 3) -> tuple[Engine, sessionmaker[Session]]:
    last: Exception | None = None
    for attempt in range(max(attempts, 1)):
        engine: Engine | None = None
        try:
            engine = make_engine(url)
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            Base.metadata.create_all(engine)
            return engine, make_session_factory(engine)
        except Exception as exc:
            last = exc
            if engine is not None:
                engine.dispose()
            if attempt + 1 < attempts:
                time.sleep(0.2)
    raise _connection_error(last)


def _connection_error(exc: Exception | None) -> RuntimeError:
    text_value = "" if exc is None else str(exc)
    if "@" in text_value or "password" in text_value.lower():
        return RuntimeError("database connection failed")
    line = text_value.splitlines()[0][:180] if text_value else "database connection failed"
    if line == "database connection failed":
        return RuntimeError(line)
    return RuntimeError(f"database connection failed: {line}")
