from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select

from tradedesk.core.logging import _redact
from tradedesk.core.safety import production_errors
from tradedesk.core.schemas import Candle
from tradedesk.core.settings import Settings
from tradedesk.jobs.worker import cycle_job_id, startup
from tradedesk.notify.outbox import RecordingSender, deliver
from tradedesk.outcomes.track import track_outcomes
from tradedesk.store import Repository, capacity_warning, init_database, postgres_engine_options


def test_production_requires_supabase_postgres() -> None:
    settings = Settings(
        app_env="production",
        agent_backend="graph",
        nvidia_api_key="set",
        openrouter_api_key="set",
        admin_api_token="set",
        database_url="sqlite:///:memory:",
        redis_url="",
    )
    errors = production_errors(settings)
    assert any(item.startswith("DATABASE_URL") for item in errors)
    assert any(item.startswith("REDIS_URL") for item in errors)
    neon = settings.model_copy(update={"database_url": "postgresql://app:redacted@ep.neon.tech:5432/desk", "redis_url": "redis://queue"})
    assert any(item.startswith("DATABASE_URL") for item in production_errors(neon))
    supabase = neon.model_copy(update={"database_url": "postgresql://postgres.ref:redacted@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"})
    assert not any(item.startswith("DATABASE_URL") for item in production_errors(supabase))


def test_alembic_upgrade_uses_database_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "release.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{target}")
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(f"sqlite:///{target}")
    tables = set(inspect(engine).get_table_names())
    indexes = {index["name"] for index in inspect(engine).get_indexes("signal_events")}
    engine.dispose()
    assert {"signals", "outcomes", "notifications", "cycles", "alembic_version"} <= tables
    assert "ix_signal_events_lookup" in indexes


def test_supabase_pool_stays_inside_the_free_plan() -> None:
    session = postgres_engine_options("postgresql://postgres.ref:redacted@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres")
    assert session["pool_size"] == 2
    assert session["max_overflow"] == 0
    connect_args = session["connect_args"]
    assert isinstance(connect_args, dict)
    assert connect_args["sslmode"] == "require"
    transaction = postgres_engine_options("postgresql://postgres.ref:redacted@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres")
    assert transaction["pool_size"] == 1
    transaction_args = transaction["connect_args"]
    assert isinstance(transaction_args, dict)
    assert transaction_args["prepare_threshold"] is None
    assert capacity_warning(None) is None
    assert capacity_warning(1000) is None
    assert capacity_warning(400 * 1024 * 1024) is not None
    assert "500 MB" in str(capacity_warning(500 * 1024 * 1024))


def test_logs_redact_the_database_url() -> None:
    event = {"database_url": "postgresql://postgres:redacted@db.example.supabase.co:5432/postgres", "status": "ok"}
    cleaned = _redact(None, "info", event)
    assert cleaned["database_url"] == "[redacted]"
    assert "supabase.co" not in str(cleaned["database_url"])
    assert cleaned["status"] == "ok"


def test_worker_startup_records_an_idle_heartbeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path}/worker.db"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("REDIS_URL", "")
    asyncio.run(startup({}))
    _engine, factory = init_database(url)
    repo = Repository(factory())
    assert repo.state("worker_status") == "idle"
    assert repo.state("worker_heartbeat")


def test_cycle_job_id_is_stable_for_one_bar() -> None:
    moment = datetime(2026, 1, 7, 15, 0, 30, tzinfo=UTC)
    assert cycle_job_id("1H", moment) == cycle_job_id("1H", moment + timedelta(minutes=10))
    assert cycle_job_id("1H", moment) != cycle_job_id("1H", moment + timedelta(hours=1))


def test_xau_fixture_publishes_once_then_books_tp1_and_the_final_close() -> None:
    """Deterministic candles. This is not a live market fill and it does not call Telegram."""
    import test_pipeline
    from tradedesk.api.read_model import desk_payload, performance_payload
    from tradedesk.cli import _book
    from tradedesk.core.clock import FrozenClock
    from tradedesk.core.models import ValidationRow
    from tradedesk.core.settings import Bundle
    from tradedesk.jobs.cycle import run_cycle

    _engine, factory = init_database("sqlite:///:memory:")
    repo = Repository(factory())
    bundle = Bundle()
    book = _book(bundle, "1H", test_pipeline.MOMENT)
    result = run_cycle(
        repo,
        FrozenClock(test_pipeline.MOMENT),
        bundle,
        test_pipeline._agent(),
        lambda symbol, timeframe, as_of: book[(symbol, timeframe)],
        "1H",
    )
    assert result["status"] == "completed"
    signal = next(row for row in repo.signals() if row.symbol == "XAU/USD")
    assert signal.direction == "LONG"
    assert signal.entry_price > signal.stop_loss
    assert len(signal.take_profit) >= 2
    assert signal.risk_reward > 0
    validation = repo.session.scalar(select(ValidationRow).where(ValidationRow.signal_id == signal.id))
    assert validation is not None and validation.passed == 1
    sender = RecordingSender()
    assert deliver(repo, sender) == int(result["published"])
    gold = [text for _chat, text in sender.sent if signal.short_id in text]
    assert len(gold) == 1
    assert "not an order" in gold[0]
    assert deliver(repo, sender) == 0
    desk = desk_payload(repo)
    assert any(item["symbol"] == "XAU/USD" for item in desk["signals"])
    steps = desk["agents"][0]["steps"]
    names = [step["agent"] for step in steps if isinstance(step, dict)]
    assert "VANTAGE" in names and "AEGIS" in names

    entry = signal.entry_price
    first = float(signal.take_profit[0]["price"])
    second = float(signal.take_profit[1]["price"])
    opened = signal.signal_bar_time + timedelta(hours=1)
    repo.upsert_candles([
        Candle(
            symbol="XAU/USD",
            timeframe="1H",
            open_time=opened,
            open=entry,
            high=first,
            low=entry,
            close=first,
            volume=1,
            source="fixture",
        ),
    ])
    assert track_outcomes(repo, opened + timedelta(minutes=30), bundle.validator, lambda symbol: 0.0) == 1
    repo.session.flush()
    assert signal.status == "TP1_HIT"
    partial = performance_payload(repo)
    assert partial["count"] == 0
    assert partial["equity_curve"] == []
    assert isinstance(partial["partial_realised_r"], float)
    assert partial["partial_realised_r"] > 0
    assert partial["realised_r"] == partial["partial_realised_r"]

    finished = opened + timedelta(hours=1)
    repo.upsert_candles([
        Candle(
            symbol="XAU/USD",
            timeframe="1H",
            open_time=finished,
            open=entry + 0.5,
            high=second,
            low=entry + 0.5,
            close=second,
            volume=1,
            source="fixture",
        ),
    ])
    assert track_outcomes(repo, finished + timedelta(minutes=30), bundle.validator, lambda symbol: 0.0) == 1
    repo.session.flush()
    assert signal.status == "CLOSED_TP"
    closed = performance_payload(repo)
    assert closed["count"] == 1
    assert closed["partial_realised_r"] is None
    assert closed["realised_r"] == closed["equity_curve"][0]["equity_r"]
    assert closed["trades"][0]["symbol"] == "XAU/USD"
