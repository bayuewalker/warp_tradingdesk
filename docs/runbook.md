# Runbook

Operators only. No step in this document places an order.

## Provider outage or rate limit

1. Open `/admin/status` or send `/status` from an admin chat.
2. Confirm whether the circuit is open and whether new calls are tagged `fallback`.
3. If both providers are failing, leave the agent stage paused. Candidates stay unanalysed. Do not loosen validator rules to "catch up".
4. Lower the cycle's top N or switch `AGENT_MODE=lite` if the token budget is the constraint. Lite mode is the technical analyst, the trader, and one risk judge.
5. NVIDIA's free tier is not a production contract. Decide on a paid primary before any phase that can send an order.

## Model pin

`tradedesk verify-llm` checks each provider that has a key. It prints the pinned model id, the result, and the token counts. It does not print the key. NVIDIA is reported as `skipped no_key` until `NVIDIA_API_KEY` is set. OpenRouter's pinned id passed this check on 2026-11-30.

## Kill switch

Telegram `/pause`, or `POST /admin/pause` with the admin bearer token. Cycles keep running. New signals are stored as `HELD` and are not sent. `/resume` or `POST /admin/resume` allows publication again. Confirm with `/status` that `paused` flipped before the next bar close.

## Stuck outbox

`/status` lists notifications in `FAILED` after five attempts. Fix the cause (token, chat id, Markdown escape). Requeue with `POST /admin/outbox/requeue`. The message body contains the signal short id, so a retried send is recognisable in the chat. Do not insert a second signal row for the same bar.

## Bad deploy

`fly releases` and redeploy the previous image. Migrations must stay backward compatible for one release. The cycle key `(timeframe, bar_close_time)` and the signal idempotency key make a restart mid-cycle safe.

## Rotate secrets

Rotate one of `TELEGRAM_BOT_TOKEN`, `NVIDIA_API_KEY`, `OPENROUTER_API_KEY`, `TWELVEDATA_API_KEY`, `ADMIN_API_TOKEN` at a time with `fly secrets set`. Wait for the machines to restart. Send `/status` or hit `/healthz` and `/readyz`. The bot process must stay at exactly one machine.

## Data gap

`tradedesk backfill --symbol XAU/USD --timeframe 1H --since 2026-01-01` refills closed candles. Then `tradedesk dry-run-cycle --timeframe 1H` and compare candidate scores with the last stored cycle before publishing.

## Soak drills

- Force the NVIDIA transport to return 429 in staging. The next signal must carry `model_path=fallback`.
- Send `/pause`. The next cycle must record `HELD` and must not create a pending chat notification.
- Restart the bot after a send but before the row is marked sent. At most one extra message may appear, and it must show the same short id.
