from __future__ import annotations

from tradedesk.core.schemas import SignalDraft


def escape_markdown(text: str) -> str:
    specials = r"_*[]()~`>#+-=|{}.!"
    return "".join("\\" + char if char in specials else char for char in text)


def format_signal(draft: SignalDraft, rank: int, total: int) -> str:
    direction = escape_markdown(draft.direction)
    symbol = escape_markdown(draft.symbol)
    timeframe = escape_markdown(draft.timeframe)
    entry = draft.entry
    valid = entry.valid_until.strftime("%H:%M UTC") if entry.valid_until else "n/a"
    lines = [
        f"*[{direction}] {symbol} {timeframe}* \\#{escape_markdown(draft.short_id)}",
        escape_markdown(
            f"Confidence {draft.confidence} | R:R {draft.risk_reward:.1f} | Rank {rank} of {total} this cycle"
        ),
        escape_markdown(f"Entry {entry.type} {entry.price:.4f} (valid until {valid})"),
        escape_markdown(f"SL {draft.stop_loss:.4f}"),
    ]
    for index, target in enumerate(draft.take_profit, start=1):
        lines.append(escape_markdown(f"TP{index} {target.price:.4f} ({target.r:.1f}R)"))
    why = draft.rationale.get("decision") or draft.rationale.get("bull") or ""
    risk = draft.rationale.get("risk") or ""
    lines.append(escape_markdown(f"Why: {why}"))
    lines.append(escape_markdown(f"Risk: {risk}"))
    flags = draft.flags
    lines.append(escape_markdown(
        f"Flags: news {flags.get('news_status', 'ok')} | "
        f"{'levels adjusted' if flags.get('levels_adjusted') else 'levels as proposed'} | "
        f"{draft.model_path} model"
    ))
    lines.append(escape_markdown("Reference prices from the data feed; not an order."))
    return "\n".join(lines)
