from __future__ import annotations

import asyncio

from sqlalchemy.orm import Session, sessionmaker

from tradedesk.bot.handlers import dispatch
from tradedesk.core.clock import SystemClock
from tradedesk.core.settings import Settings
from tradedesk.notify.outbox import deliver
from tradedesk.notify.telegram import TelegramSender
from tradedesk.store import Repository, init_database


def main() -> None:
    settings = Settings()
    from tradedesk.core.safety import enforce_execution

    enforce_execution(settings)
    if not settings.telegram_bot_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set. The bot process stays down until it is.")
    from aiogram import Bot, Dispatcher
    from aiogram.types import Message

    _engine, factory = init_database(settings.database_url)
    bot = Bot(settings.telegram_bot_token)
    dispatcher = Dispatcher()

    @dispatcher.message()
    async def on_message(message: Message) -> None:
        if message.from_user is None or message.text is None:
            return
        session = factory()
        try:
            reply = dispatch(message.text, message.from_user.id, Repository(session), settings, SystemClock().now())
        finally:
            session.close()
        if reply:
            await message.answer(reply)

    async def runner() -> None:
        drain = asyncio.create_task(_drain(factory, settings))
        try:
            await dispatcher.start_polling(bot)
        finally:
            drain.cancel()

    asyncio.run(runner())


async def _drain(factory: sessionmaker[Session], settings: Settings) -> None:
    sender = TelegramSender(settings.telegram_bot_token)
    while True:
        session = factory()
        try:
            deliver(Repository(session), sender)
        finally:
            session.close()
        await asyncio.sleep(5)


if __name__ == "__main__":
    main()
