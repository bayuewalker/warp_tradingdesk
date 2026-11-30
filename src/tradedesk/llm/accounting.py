from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CallRecord:
    role: str
    provider: str
    model_id: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    fallback: bool
    http_status: int


@dataclass
class Accounting:
    calls: list[CallRecord] = field(default_factory=list)

    def add(self, record: CallRecord) -> None:
        self.calls.append(record)

    @property
    def tokens(self) -> int:
        return sum(item.tokens_in + item.tokens_out for item in self.calls)
