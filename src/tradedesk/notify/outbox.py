from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from tradedesk.store import Repository


class Sender(Protocol):
    def send(self, chat_id: str, text: str) -> str: ...


class RecordingSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, chat_id: str, text: str) -> str:
        self.sent.append((chat_id, text))
        return str(len(self.sent))


def deliver(repo: Repository, sender: Sender, max_attempts: int = 5) -> int:
    """Send pending outbox rows. A claim is committed before the send so a second process cannot take the same row.

    An expired claim returns to pending. Telegram does not provide an idempotency key, so that recovery is at-least-once.
    A row that already has a sent message id is not sent again.
    """
    repo.recover_expired_claims(datetime.now(UTC))
    repo.commit()
    delivered = 0
    for row in list(repo.pending_notifications()):
        if row.sent_message_id:
            continue
        if not repo.claim_notification(row):
            continue
        repo.commit()
        text = str(row.payload.get("text", ""))
        try:
            message_id = sender.send(row.chat_id, text)
        except Exception as exc:  # noqa: BLE001 - the outbox must record every transport failure
            status = "failed" if row.attempts + 1 >= max_attempts else "pending"
            repo.mark_notification(row, status, str(exc))
            repo.commit()
            continue
        repo.mark_notification(row, "sent", message_id=message_id)
        repo.commit()
        delivered += 1
    return delivered
