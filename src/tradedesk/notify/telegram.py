from __future__ import annotations

import httpx


class TelegramSender:
    """Sends an already validated signal. It cannot place an order."""

    def __init__(self, token: str, client: httpx.Client | None = None) -> None:
        self.token = token
        self.client = client or httpx.Client()

    def send(self, chat_id: str, text: str) -> str:
        response = self.client.post(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "MarkdownV2"},
            timeout=15,
        )
        response.raise_for_status()
        body = response.json()
        result = body.get("result") if isinstance(body, dict) else None
        message_id = result.get("message_id") if isinstance(result, dict) else None
        if message_id is None:
            raise RuntimeError("telegram response has no message id")
        return str(message_id)
