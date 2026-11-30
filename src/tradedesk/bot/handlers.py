from __future__ import annotations

from datetime import datetime

from tradedesk.core.markets import market_of
from tradedesk.core.settings import Settings
from tradedesk.outcomes.simulator import performance_summary
from tradedesk.store import Repository


def dispatch(text: str, user_id: int, repo: Repository, settings: Settings, now: datetime) -> str | None:
    if user_id not in settings.allowlist():
        return None
    command, _, argument = text.strip().partition(" ")
    command = command.split("@", 1)[0].lower()
    admin = user_id in settings.admins()
    if command in {"/pause", "/resume", "/status", "/risk"} and not admin:
        return None
    if command == "/start":
        return "Warp Trading Desk. Signals are reference levels, not orders. Commands: /signals /stats /last /why."
    if command == "/signals":
        active = [row for row in repo.signals() if row.status in {"PUBLISHED", "OPEN", "TP1_HIT", "HELD"}]
        if not active:
            return "No active signals."
        lines = [f"{row.short_id} {row.direction} {row.symbol} {row.timeframe} {row.status} SL {row.stop_loss}" for row in active]
        return "\n".join(lines)
    if command == "/stats":
        return _stats(repo)
    if command == "/last":
        count = int(argument) if argument.isdigit() else 5
        closed = [row for row in repo.signals() if row.status.startswith("CLOSED") or row.status in {"EXPIRED", "INVALIDATED"}]
        closed = closed[-count:]
        if not closed:
            return "No closed signals."
        return "\n".join(f"{row.short_id} {row.symbol} {row.status}" for row in closed)
    if command == "/why":
        row = next((item for item in repo.signals() if item.short_id == argument.strip().upper()), None)
        if row is None:
            return "Signal not found."
        parts = [f"{key}: {value}" for key, value in row.rationale.items()]
        return "\n".join(parts) or "No rationale stored."
    if command == "/status" and admin:
        cycles = repo.cycles()
        last = cycles[-1].status if cycles else "none"
        failed = sum(1 for row in repo.notifications() if row.status == "failed")
        paused = repo.state("paused", "0") == "1"
        return f"paused={paused} last_cycle={last} outbox_failed={failed} signals={len(repo.signals())}"
    if command == "/pause" and admin:
        repo.set_state("paused", "1", str(user_id), now)
        repo.commit()
        return "Publication paused. Cycles keep running. No order can be sent from here."
    if command == "/resume" and admin:
        repo.set_state("paused", "0", str(user_id), now)
        repo.commit()
        return "Publication resumed."
    if command == "/risk" and admin:
        return "Validator constants are read-only in this build. Edit config/validator.yaml and redeploy."
    return None


def _stats(repo: Repository) -> str:
    signals = {row.id: row for row in repo.signals()}
    records = []
    for outcome in repo.outcomes():
        signal = signals.get(outcome.signal_id)
        if signal is None or outcome.realised_r is None:
            continue
        records.append({
            "realised_r": outcome.realised_r,
            "symbol": signal.symbol,
            "market": market_of(signal.symbol),
        })
    summary = performance_summary(records)
    return (
        f"closed={summary['count']} win_rate={summary['win_rate']:.2f} "
        f"expectancy={summary['expectancy']:.2f}R profit_factor={summary['profit_factor']:.2f} "
        f"max_dd={summary['max_drawdown']:.2f}R"
    )
