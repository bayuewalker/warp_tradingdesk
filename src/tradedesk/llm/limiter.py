from __future__ import annotations

from datetime import datetime, timedelta


class WindowLimiter:
    def __init__(self, rpm: int) -> None:
        self.rpm = rpm
        self._stamps: list[datetime] = []

    def allow(self, now: datetime) -> bool:
        cutoff = now - timedelta(seconds=60)
        self._stamps = [stamp for stamp in self._stamps if stamp > cutoff]
        if len(self._stamps) >= self.rpm:
            return False
        self._stamps.append(now)
        return True


class CircuitBreaker:
    def __init__(self, failures: int, open_seconds: int) -> None:
        self.failures = failures
        self.open_seconds = open_seconds
        self._count = 0
        self.open_until: datetime | None = None

    def allow(self, now: datetime) -> bool:
        return self.open_until is None or now >= self.open_until

    def success(self) -> None:
        self._count = 0
        self.open_until = None

    def failure(self, now: datetime) -> None:
        self._count += 1
        if self._count >= self.failures:
            self.open_until = now + timedelta(seconds=self.open_seconds)
            self._count = 0

    @property
    def open(self) -> bool:
        return self.open_until is not None
