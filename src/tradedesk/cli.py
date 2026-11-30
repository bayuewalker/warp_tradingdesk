from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta

import uvicorn

from tradedesk.agents.graph import StubAgent
from tradedesk.core.clock import FrozenClock, bar_delta, last_closed_open
from tradedesk.core.settings import Bundle, Settings, base_symbols
from tradedesk.data.adapters import static_candles
from tradedesk.jobs.cycle import run_cycle
from tradedesk.outcomes.track import track_outcomes
from tradedesk.store import Repository, init_database


def main() -> None:
    parser = argparse.ArgumentParser(prog="tradedesk")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("seed")
    dry = sub.add_parser("dry-run-cycle")
    dry.add_argument("--timeframe", default="1H")
    message = sub.add_parser("send-test-message")
    message.add_argument("--symbol", default="XAU/USD")
    backfill = sub.add_parser("backfill")
    backfill.add_argument("--symbol", required=True)
    backfill.add_argument("--timeframe", default="1H")
    backfill.add_argument("--since", required=True)
    sub.add_parser("verify-llm")
    args = parser.parse_args()
    settings = Settings()
    if settings.app_env == "production" and args.command in {"seed", "dry-run-cycle"}:
        from tradedesk.core.safety import enforce_worker

        enforce_worker(settings)
    if args.command == "serve":
        uvicorn.run("tradedesk.api.main:app", host="0.0.0.0", port=8080, reload=False)
        return
    if args.command == "send-test-message":
        print(f"[{args.symbol}] reference prices from the data feed; not an order.")
        return
    if args.command == "backfill":
        print(f"backfill {args.symbol} {args.timeframe} since {args.since} requires provider keys and is not run from tests.")
        return
    if args.command == "verify-llm":
        raise SystemExit(_verify_llm())
    engine, factory = init_database(settings.database_url)
    del engine
    session = factory()
    repo = Repository(session)
    bundle = Bundle()
    moment = datetime(2026, 1, 7, 15, 0, 30, tzinfo=UTC)
    clock = FrozenClock(moment)
    book = _book(bundle, "1H", moment)
    run_cycle(
        repo,
        clock,
        bundle,
        StubAgent(mode="full"),
        lambda symbol, timeframe, as_of: book.get((symbol, timeframe), []),
        "1H",
        publish=args.command != "dry-run-cycle",
    )
    if args.command == "seed":
        _extend_for_outcomes(repo, book, moment)
        track_outcomes(repo, moment + timedelta(hours=30), bundle.validator, lambda symbol: _spread(bundle, symbol))
        repo.commit()
        print(f"seeded {len(repo.signals())} signals")
    else:
        repo.commit()
        print("dry run stored candidates only")


def _verify_llm() -> int:
    from tradedesk.llm.router import _model
    from tradedesk.llm.spike import probe_provider

    settings = Settings()
    bundle = Bundle()
    checks = (
        ("nvidia", settings.nvidia_api_key, "primary"),
        ("openrouter", settings.openrouter_api_key, "fallback"),
    )
    failed = False
    for provider, key, slot in checks:
        raw = bundle.llm.get(slot, {})
        base_url = str(raw.get("base_url", "")) if isinstance(raw, dict) else ""
        model = _model(bundle.llm, "trader", provider)
        if not key:
            print(f"{provider} skipped no_key")
            continue
        result = probe_provider(base_url, key, model, provider)
        tokens = f"{result['prompt_tokens']}/{result['completion_tokens']}"
        print(f"{provider} {result['model']} {result['reason']} tokens {tokens}")
        if not result["ok"]:
            failed = True
    return 1 if failed else 0


def _book(bundle: Bundle, timeframe: str, moment: datetime) -> dict[tuple[str, str], list]:
    end_open = last_closed_open(moment, timeframe)
    start = end_open - bar_delta(timeframe) * 259
    steps = {
        "XAU/USD": (2300.0, 8.0),
        "EUR/USD": (1.08, 0.0012),
        "GBP/USD": (1.26, 0.0014),
        "USD/JPY": (150.0, 0.15),
        "AUD/USD": (0.66, 0.0008),
        "USD/CAD": (1.36, 0.0011),
        "USD/CHF": (0.88, 0.0009),
        "BTC/USDT": (60000.0, 120.0),
        "ETH/USDT": (3000.0, 8.0),
        "SOL/USDT": (140.0, 0.4),
    }
    book = {}
    for symbol in base_symbols(bundle.universe):
        price, step = steps.get(symbol, (100.0, 1.0))
        book[(symbol, timeframe)] = static_candles(symbol, timeframe, start, 260, price, step)
    return book


def _extend_for_outcomes(repo: Repository, book: dict[tuple[str, str], list], moment: datetime) -> None:
    from tradedesk.core.schemas import Candle
    end_open = last_closed_open(moment, "1H")
    for (symbol, timeframe), candles in book.items():
        if timeframe != "1H" or not candles:
            continue
        last = candles[-1]
        extra: list[Candle] = []
        for index in range(1, 6):
            price = last.close + last.close * 0.01 * index
            extra.append(Candle(
                symbol=symbol,
                timeframe="1H",
                open_time=end_open + bar_delta("1H") * index,
                open=price,
                high=price + abs(price) * 0.01,
                low=price - abs(price) * 0.002,
                close=price + abs(price) * 0.004,
                volume=2000,
                source="synthetic",
            ))
        repo.upsert_candles(extra)


def _spread(bundle: Bundle, symbol: str) -> float:
    table = bundle.spreads.get("spreads", {})
    if isinstance(table, dict) and symbol in table:
        return float(table[symbol])
    return 0.0


if __name__ == "__main__":
    main()
