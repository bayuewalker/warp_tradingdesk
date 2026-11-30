from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_config_dir() -> Path:
    override = Settings().config_dir
    if override:
        path = Path(override)
        if not path.is_dir():
            raise FileNotFoundError(path)
        return path
    candidate = Path.cwd() / "config"
    if candidate.is_dir():
        return candidate
    raise FileNotFoundError("config directory not found; set CONFIG_DIR")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    log_level: str = "INFO"
    config_dir: str = ""
    database_url: str = "sqlite:///./tradedesk.db"
    redis_url: str = ""
    admin_api_token: str = ""
    nvidia_api_key: str = ""
    openrouter_api_key: str = ""
    twelvedata_api_key: str = ""
    news_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_allowed_user_ids: str = ""
    telegram_admin_ids: str = ""
    agent_backend: str = "stub"
    agent_mode: str = ""
    live_execution_enabled: bool = False
    mt5_execution_enabled: bool = False
    threecommas_execution_enabled: bool = False
    paper_trading_enabled: bool = True
    worker_required: bool | None = None
    worker_stale_seconds: int = 7200
    sentry_dsn: str = ""
    desk_origin: str = "http://127.0.0.1:5173"
    desk_origins: str = ""

    def allowed_origins(self) -> list[str]:
        found: list[str] = []
        raw = [self.desk_origin, *self.desk_origins.split(","), "https://bayuewalker.github.io"]
        if self.app_env != "production":
            raw.extend(["http://127.0.0.1:5173", "http://localhost:5173"])
        for item in raw:
            origin = item.strip().rstrip("/")
            if not origin or origin in found:
                continue
            if self.app_env == "production" and _local_origin(origin):
                continue
            found.append(origin)
        return found

    def expects_worker(self) -> bool:
        if self.worker_required is None:
            return self.app_env == "production"
        return self.worker_required

    def token(self) -> str:
        if self.admin_api_token:
            return self.admin_api_token
        if self.app_env == "local":
            return "dev-admin-token"
        return ""

    def allowlist(self) -> set[int]:
        return _ids(self.telegram_allowed_user_ids)

    def admins(self) -> set[int]:
        return _ids(self.telegram_admin_ids)


def _local_origin(origin: str) -> bool:
    return origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost") or origin.startswith("https://localhost")


def _ids(raw: str) -> set[int]:
    values: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part:
            values.add(int(part))
    return values


def load_yaml(name: str, config_dir: Path | None = None) -> dict[str, Any]:
    directory = config_dir or find_config_dir()
    path = directory / name
    with path.open(encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle)
    if not isinstance(loaded, dict):
        raise ValueError(f"{path} must contain a mapping")
    return {str(key): value for key, value in loaded.items()}


class Bundle:
    """Versioned YAML used by a cycle. The version string is stored on each row."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or find_config_dir()
        self.universe = load_yaml("universe.yaml", self.directory)
        self.prefilter = load_yaml("prefilter.yaml", self.directory)
        self.validator = load_yaml("validator.yaml", self.directory)
        self.llm = load_yaml("llm.yaml", self.directory)
        self.blackout = load_yaml("blackout.yaml", self.directory)
        self.spreads = load_yaml("spreads.yaml", self.directory)
        self.schedule = load_yaml("schedule.yaml", self.directory)

    def version(self, name: str) -> str:
        document = getattr(self, name)
        value = document.get("version", "unknown")
        return str(value)


def base_symbols(universe: dict[str, object]) -> list[str]:
    base = universe["base"]
    if not isinstance(base, dict):
        raise ValueError("universe.base must be a mapping")
    ordered: list[str] = []
    for group in ("gold", "forex", "crypto"):
        symbols = base.get(group, [])
        if not isinstance(symbols, list):
            raise ValueError(f"universe.base.{group} must be a list")
        ordered.extend(str(item) for item in symbols)
    priority = str(universe.get("priority_symbol", "XAU/USD"))
    return [priority] + [symbol for symbol in ordered if symbol != priority]
