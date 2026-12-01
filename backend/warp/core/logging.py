"""Structured JSON logging with secret redaction (§11, §12)."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

_SECRET_KEY = re.compile(r"(token|secret|password|api_key|apikey|authorization|database_url)", re.IGNORECASE)
_RESERVED = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message", "asctime", "color_message"}
REDACTED = "[REDACTED]"
# Telegram bot tokens travel in the URL path (/bot<id>:<secret>/...): scrub them from any message text.
_URL_TOKEN = re.compile(r"/bot\d+:[A-Za-z0-9_-]+")
# HTTP client loggers print full request URLs at INFO; keep them at WARNING (§12 never log secrets).
QUIET_LOGGERS = ("httpx", "httpcore", "websockets")


def redact(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: (REDACTED if _SECRET_KEY.search(k) else v) for k, v in fields.items()}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        extra = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": _URL_TOKEN.sub("/bot" + REDACTED, record.getMessage()),
            **redact(extra),
        }
        if record.exc_info:
            payload["exc"] = _URL_TOKEN.sub("/bot" + REDACTED, self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
