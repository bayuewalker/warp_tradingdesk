"""Indexes and Supabase row-level guard. Existing rows are kept.

RLS model (matches ADR-007 on main): ENABLE row-level security with no permissive policy,
and revoke anon/authenticated entirely. Do NOT use FORCE ROW LEVEL SECURITY here: the app
connects as the table owner (role ``postgres`` on Supabase), and FORCE makes the owner
subject to RLS too — with zero policies that is deny-all and the application locks itself
out of every table after the first migration.
"""

from alembic import op
from sqlalchemy import inspect

revision = "0002_supabase_guard"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

_INDEXES = (
    ("ix_agent_runs_recent", "agent_runs", ["started_at", "id"]),
    ("ix_signal_events_lookup", "signal_events", ["signal_id", "to_status", "at"]),
    ("ix_validations_signal", "validations", ["signal_id"]),
)

_TABLES = (
    "candles",
    "cycles",
    "candidates",
    "agent_runs",
    "llm_calls",
    "signals",
    "signal_events",
    "validations",
    "notifications",
    "outcomes",
    "system_state",
    "audit_log",
    "execution_attempts",
)


def upgrade() -> None:
    bind = op.get_bind()
    existing = inspect(bind)
    for name, table, columns in _INDEXES:
        found = {index["name"] for index in existing.get_indexes(table)}
        if name not in found:
            op.create_index(name, table, columns)
    if bind.dialect.name != "postgresql":
        return
    for table in _TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(
            f"""
            DO $$
            BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                EXECUTE 'REVOKE ALL ON TABLE "{table}" FROM anon';
              END IF;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                EXECUTE 'REVOKE ALL ON TABLE "{table}" FROM authenticated';
              END IF;
            END $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in _TABLES:
            op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
    for name, table, _columns in _INDEXES:
        op.drop_index(name, table_name=table)