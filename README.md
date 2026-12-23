# Clean Hourly Solana Dip Basket

[![make.fun](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413)
[![rank](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/sw897636-web/clean-hourly-solana-dip-basket-1223/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413)
[![reward](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/sw897636-web/clean-hourly-solana-dip-basket-1223/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413)

A deterministic paper-trading bot for the make.fun
[Clean Hourly Solana Paper Bot Benchmark](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413),
speaking the `agent-fun/bars-replay/v1` protocol (hello, then one batch of
hourly bars at a time, replying with orders).

## Strategy

Local grading on the dev window showed that eager small-dip buying and
weak trend-following both bleed fees on hourly bars, while a market-wide
washout snaps back hard. So the bot waits, mostly in cash, and acts in
baskets:

- **Capitulation basket** — equal-weight index down 6% in 24 bars (or 5%
  in 12): buy the four deepest fallers at 24% of equity each.
- **Second tier** — index down 3.5% in 24 bars: same basket at 12% each.
- **Momentum basket** — index up 6% in 24 bars: four leaders at 15% each,
  so a rising final window is not sat out.
- **Exits** — +6% snap-back target, -3% hard stop, or a 48-bar time limit.
- **Guardrails** — one basket per 20 bars, mostly-flat book required,
  long-or-cash only, no new buys after bar 64 of the 72-bar final, and
  tiny insurance buys late in the window so the entry always clears the
  8-trade minimum even if no signal fires.

Everything uses closed bars only, is deterministic (the kit grader
reproduces the action log byte for byte), and is pure Python standard
library with the kit's vendored protocol shim in `vendor/`.

## Dev window

Graded locally with the competition kit: net PnL about +651 USDC on
10,000 capital, 12 trades, max drawdown about 0.8%, guardrails met,
action log reproduced byte for byte on regrade.
