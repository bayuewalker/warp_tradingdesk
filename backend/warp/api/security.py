"""Deprecated: auth moved to warp.api.auth_limit (PR-027: Postgres-backed limiter). Kept as a
thin re-export so existing imports keep working; the in-process FailureLimiter is gone."""

from __future__ import annotations

from warp.api.auth_limit import AdminDep, client_key, require_admin  # noqa: F401

__all__ = ["AdminDep", "client_key", "require_admin"]