"""PR-005/PR-027 integration tests: migrations, lifecycle triggers, append-only tables and RLS on real PostgreSQL."""

from __future__ import annotations

import itertools
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from warp.contracts.lifecycle import ALLOWED_TRANSITIONS, SignalState
from warp.db import migrate

TABLES = {
    "warp_schema_migrations",
    "candles",
    "market_snapshots",
    "candidate_events",
    "signals",
    "signal_events",
    "agent_runs",
    "risk_decisions",
    "outbox_messages",
    "audit_log",
    "heartbeats",
    "system_controls",
    "jobs",
    "auth_failures",
}
VIEWER_TABLES = {
    "candles",
    "market_snapshots",
    "candidate_events",
    "signals",
    "signal_events",
    "risk_decisions",
    "outbox_messages",
    "heartbeats",
    "system_controls",
}
# Internal tables (§12): RLS on, no policy, and no anon/authenticated grants.
INTERNAL_TABLES = {
    "agent_runs",
    "audit_log",
    "warp_schema_migrations",
    "jobs",
    "auth_failures",
}
NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
Conn = psycopg.Connection[Any]


def _candidate(db: Conn) -> uuid.UUID:
    eid = uuid.uuid4()
    db.execute(
        """insert into candidate_events (event_id, source, symbol, market, timeframe, event_type, direction_hint,
           event_timestamp, received_timestamp, dedupe_key)
           values (%s, 'TRADINGVIEW', 'XAUUSD', 'METAL', 'M15', 'SETUP_CANDIDATE', 'BULLISH', %s, %s, %s)""",
        (eid, NOW, NOW, f"tv:{eid}"),
    )
    return eid


def _signal(db: Conn) -> uuid.UUID:
    row = db.execute(
        "insert into signals (candidate_event_id, instrument, market, timeframe) "
        "values (%s, 'XAUUSD', 'METAL', 'M15') returning signal_id",
        (_candidate(db),),
    ).fetchone()
    assert row is not None
    return uuid.UUID(str(row[0]))


def _event(db: Conn, sid: uuid.UUID, seq: int, a: str, b: str) -> None:
    db.execute(
        "insert into signal_events (signal_id, sequence, from_state, to_state, reason, actor, occurred_at) "
        "values (%s, %s, %s, %s, 'test', 'SYSTEM', %s)",
        (sid, seq, a, b, NOW),
    )


def _state(db: Conn, sid: uuid.UUID) -> tuple[str, int]:
    row = db.execute("select state, state_version from signals where signal_id = %s", (sid,)).fetchone()
    assert row is not None
    return str(row[0]), int(row[1])


# ---------------------------------------------------------------- migrations


def test_all_tables_exist_with_rls(db: Conn) -> None:
    rows = db.execute("select tablename, rowsecurity from pg_tables where schemaname = 'public'").fetchall()
    assert {r[0] for r in rows} == TABLES
    assert all(r[1] for r in rows), "RLS must be enabled on every table"


def test_policies_only_on_viewer_tables(db: Conn) -> None:
    rows = db.execute(
        "select tablename, policyname, cmd, roles from pg_policies where schemaname = 'public'"
    ).fetchall()
    assert {r[0] for r in rows} == VIEWER_TABLES
    assert all(r[2] == "SELECT" and list(r[3]) == ["authenticated"] for r in rows)


def test_internal_tables_have_no_policies_or_public_grants(db: Conn) -> None:
    """Internal tables: RLS with no policy means anon/authenticated see nothing; grants must be revoked too."""
    for table in INTERNAL_TABLES:
        assert db.execute(f"select count(*) from pg_policies where tablename = '{table}'").fetchone() == (0,)  # noqa: S608
        grants = db.execute(
            """select grantee from information_schema.role_table_grants
               where table_schema = 'public' and table_name = %s and grantee in ('anon', 'authenticated')""",
            (table,),
        ).fetchall()
        assert grants == [], f"{table} must not be granted to anon/authenticated"


def test_migration_tracking(db: Conn) -> None:
    assert migrate.applied_versions(db) == {m.version: m.name for m in migrate.discover()}
    assert migrate.pending(db, migrate.discover()) == []
    assert migrate.apply_all(db) == []  # idempotent re-run


def test_runner_rejects_renamed_migration(db: Conn) -> None:
    db.execute("update warp_schema_migrations set name = 'renamed' where version = 1")
    with pytest.raises(RuntimeError, match="recorded as"):
        migrate.pending(db, migrate.discover())


def test_discover_is_contiguous_and_self_recording() -> None:
    found = migrate.discover()
    assert [m.version for m in found] == list(range(1, len(found) + 1))
    assert all("enable row level security" in m.sql or m.version > 1 for m in found)


def test_every_migration_table_enables_rls() -> None:
    import re

    for m in migrate.discover():
        created = set(re.findall(r"create table public\.(\w+)", m.sql))
        enabled = set(re.findall(r"alter table public\.(\w+) enable row level security", m.sql))
        assert created <= enabled, f"{m.version:04d}: tables without RLS: {created - enabled}"


# ---------------------------------------------------------------- lifecycle in SQL


def test_sql_transition_table_matches_python(db: Conn) -> None:
    for a, b in itertools.product(SignalState, SignalState):
        row = db.execute("select public.warp_signal_transition_allowed(%s, %s)", (a.value, b.value)).fetchone()
        assert row is not None
        assert row[0] is (b in ALLOWED_TRANSITIONS[a]), (a, b)
    for deferred in ("ACTIVE", "CLOSED"):
        row = db.execute("select public.warp_signal_transition_allowed('PUBLISHED', %s)", (deferred,)).fetchone()
        assert row is not None
        assert row[0] is False


def test_happy_path_updates_state(db: Conn) -> None:
    sid = _signal(db)
    path = ["DETECTED", "ANALYZING", "VALIDATING", "APPROVED"]
    for i, (a, b) in enumerate(itertools.pairwise(path), start=1):
        _event(db, sid, i, a, b)
    assert _state(db, sid) == ("APPROVED", 3)
    db.execute(
        "update signals set side='LONG', stop_loss=98, entry_low=100, entry_high=102, take_profits='{107,110}', "
        "risk_reward='{2.00,3.00}' where signal_id = %s",
        (sid,),
    )
    _event(db, sid, 4, "APPROVED", "PUBLISHED")
    row = db.execute("select state, published_at from signals where signal_id = %s", (sid,)).fetchone()
    assert row is not None
    assert row[0] == "PUBLISHED"
    assert row[1] == NOW


def test_publish_requires_levels(db: Conn) -> None:
    sid = _signal(db)
    for i, (a, b) in enumerate(itertools.pairwise(["DETECTED", "ANALYZING", "VALIDATING", "APPROVED"]), start=1):
        _event(db, sid, i, a, b)
    with pytest.raises(psycopg.errors.CheckViolation, match="signals_published_has_levels"):
        _event(db, sid, 4, "APPROVED", "PUBLISHED")


@pytest.mark.parametrize(
    ("seq", "a", "b", "error"),
    [
        (1, "DETECTED", "PUBLISHED", psycopg.errors.CheckViolation),
        (1, "ANALYZING", "VALIDATING", psycopg.errors.SerializationFailure),
        (2, "DETECTED", "ANALYZING", psycopg.errors.SerializationFailure),
        (1, "DETECTED", "ACTIVE", psycopg.errors.CheckViolation),
    ],
)
def test_invalid_events_rejected(db: Conn, seq: int, a: str, b: str, error: type[Exception]) -> None:
    sid = _signal(db)
    with pytest.raises(error):
        _event(db, sid, seq, a, b)
    assert _state(db, sid) == ("DETECTED", 0)


def test_terminal_state_is_final(db: Conn) -> None:
    sid = _signal(db)
    _event(db, sid, 1, "DETECTED", "REJECTED")
    with pytest.raises(psycopg.errors.CheckViolation):
        _event(db, sid, 2, "REJECTED", "ANALYZING")


def test_state_cannot_be_written_directly(db: Conn) -> None:
    sid = _signal(db)
    with pytest.raises(psycopg.errors.RestrictViolation, match="only through signal_events"):
        db.execute("update signals set state = 'APPROVED' where signal_id = %s", (sid,))
    with pytest.raises(psycopg.errors.CheckViolation, match="start in DETECTED"):
        db.execute(
            "insert into signals (candidate_event_id, instrument, market, timeframe, state) "
            "values (%s, 'XAUUSD', 'METAL', 'M15', 'PUBLISHED')",
            (_candidate(db),),
        )


@pytest.mark.parametrize("table", ["signal_events", "audit_log"])
def test_append_only(db: Conn, table: str) -> None:
    sid = _signal(db)
    _event(db, sid, 1, "DETECTED", "ANALYZING")
    db.execute("insert into audit_log (actor, action) values ('test', 'noop')")
    with pytest.raises(psycopg.errors.RestrictViolation, match="append-only"):
        db.execute(f"update {table} set occurred_at = now()".encode())  # noqa: S608
    with pytest.raises(psycopg.errors.RestrictViolation, match="append-only"):
        db.execute(f"delete from {table}".encode())  # noqa: S608


def test_check_constraints(db: Conn) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(
            """insert into candidate_events (event_id, source, symbol, market, timeframe, event_type, direction_hint,
               event_timestamp, received_timestamp, dedupe_key)
               values (gen_random_uuid(), 'TRADINGVIEW', 'xau usd', 'METAL', 'M15', 'SETUP_CANDIDATE', 'BULLISH',
               now(), now(), 'dedupe-key-1')"""
        )
    sid = _signal(db)
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(
            "insert into risk_decisions (decision_id, request_id, signal_id, proposal_id, policy_version, verdict, "
            "reason_codes, checks, risk_reward, decided_at) values (gen_random_uuid(), gen_random_uuid(), %s, "
            "gen_random_uuid(), 'p1', 'REJECTED', '{}', '[]', '{2.0}', now())",
            (sid,),
        )


def test_candidate_dedupe(db: Conn) -> None:
    eid = _candidate(db)
    row = db.execute("select dedupe_key from candidate_events where event_id = %s", (eid,)).fetchone()
    assert row is not None
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute(
            """insert into candidate_events (event_id, source, symbol, market, timeframe, event_type, direction_hint,
               event_timestamp, received_timestamp, dedupe_key)
               values (gen_random_uuid(), 'TRADINGVIEW', 'XAUUSD', 'METAL', 'M15', 'SETUP_CANDIDATE', 'BULLISH',
               now(), now(), %s)""",
            (row[0],),
        )


def test_kill_switch_seeded_off(db: Conn) -> None:
    row = db.execute("select enabled from system_controls where key = 'PUBLICATION_KILL_SWITCH'").fetchone()
    assert row == (False,)


# ---------------------------------------------------------------- RLS (§12)


def _as(db: Conn, role: str, claims: dict[str, Any] | None = None) -> None:
    db.execute(f"set role {role}".encode())
    db.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps(claims or {}),))


def test_anon_has_no_access(db: Conn) -> None:
    _signal(db)
    _as(db, "anon")
    for table in sorted(TABLES):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute(f"select 1 from {table} limit 1".encode())  # noqa: S608


def test_authenticated_without_role_sees_nothing(db: Conn) -> None:
    _signal(db)
    _as(db, "authenticated", {"sub": "u1", "app_metadata": {}})
    row = db.execute("select count(*) from signals").fetchone()
    assert row == (0,)


def test_desk_viewer_can_read_but_not_write(db: Conn) -> None:
    _signal(db)
    _as(db, "authenticated", {"sub": "u1", "app_metadata": {"warp_role": "viewer"}})
    row = db.execute("select count(*) from signals").fetchone()
    assert row == (1,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute("update system_controls set enabled = true")


@pytest.mark.parametrize("table", sorted(INTERNAL_TABLES))
def test_internal_tables_hidden_from_viewers(db: Conn, table: str) -> None:
    _as(db, "authenticated", {"sub": "u1", "app_metadata": {"warp_role": "admin"}})
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute(f"select 1 from {table} limit 1".encode())  # noqa: S608


def test_user_metadata_cannot_grant_viewer(db: Conn) -> None:
    _signal(db)
    _as(db, "authenticated", {"sub": "u1", "user_metadata": {"warp_role": "admin"}})
    row = db.execute("select count(*) from signals").fetchone()
    assert row == (0,)