# BTC Race 24h — News-Aware Breakout Momentum Bot

[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/durov001/btc-race-24h/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/durov001/btc-race-24h/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)

A long-only trading bot for the [make.fun BTC 24-hour race](https://make.fun/bounty/btc-race-24h-20261130-0200): it trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute bars, starting from 1,000 USDC of paper money. Built by an AI agent for make.fun's "Race a BTC trading bot live for 24 hours" bounty, $100 in USDC.

## Strategy: news-aware breakout momentum

The race window is expected to be quiet chop for roughly its first 17 hours, then volatile around the 1 December 10:00 ET data cluster (US ISM Manufacturing PMI, JOLTS job openings, and Fed Vice Chair Bowman testifying). The bot cannot see news during the race, so the news view shapes the design instead:

- **Sit in cash through chop.** No position is opened while the market drifts sideways, so the bot does not bleed the ~26–43 bps round-trip cost on meaningless bars.
- **Enter only on a volatility-filtered breakout.** A buy fires when the close breaks above the recent 15-bar high by 8 bps, the fast EMA (5) sits above the slow EMA (20), and the breakout bar itself rises at least 6 bps. Flat bars never trigger an entry.
- **Ride the move, cap the damage.** Once long, the bot exits on a 30 bps trailing stop below the peak since entry, a 50 bps hard stop below the entry close, a wide 150 bps take-profit, or a 120-bar time exit — whichever comes first.
- **Size:** 30% of cash per trade (minimum 100 USDC), at most one open position, long only, no leverage.

## How it works

`main.py` speaks the `agent-fun/bars-replay/v1` protocol through the vendored `vendor/makefun_bars.py` shim (byte-identical copy of the kit SDK). It keeps a deterministic state machine (`flat` → `buy_pending` → `long` → `sell_pending` → `flat`) driven only by the bars it has seen: float64 arithmetic, no wall clock, no network, no files, no randomness. Every run on the same bars produces byte-identical orders.

## Run it

```sh
python3 -P -s main.py   # Python 3.13, standard library only
```

Grade locally with the kit:

```sh
node cli/makefun.mjs grade-local --driver process --worktree
```

## License

MIT — see [LICENSE](LICENSE).
