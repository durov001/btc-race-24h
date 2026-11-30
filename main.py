"""BTC Race 24h — news-aware breakout momentum bot (long only).

Design: sit in cash through chop; buy only on a volatility-filtered
breakout above the recent high with momentum confirmation (fast EMA above
slow EMA and a strong breakout bar); scale out of the position in fifths
as it runs (+50 / +100 / +150 / +200 / +250 bps above the entry close)
and let the remainder ride behind an 80 bps trailing stop, with a 100 bps
hard stop, a wide 400 bps take-profit and a 360-bar time exit.

The race window is expected to be quiet chop for roughly its first 17
hours, then volatile around the 1 December 10:00 ET data cluster (US ISM
Manufacturing PMI, JOLTS job openings, and Fed Vice Chair Bowman
testifying). The dev window that selected these parameters is the same
shape — flat chop with one dip-and-recovery swing — and the sweep behind
them showed that only wide-trail trend riding makes money on it: tight
scalping bleeds the ~26-43 bps round-trip cost, EMA crosses whipsaw
(win rate ~5%), and dip-buying loses. This bot is built to survive the
chop and strike when a large move starts.

Deterministic: float64 only, no clock, no network, no files, no randomness.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
BPS = 10_000

# --- strategy parameters (selected by a grade-local sweep on the dev window) ---
HIGH_N = 20            # recent-high lookback (bars, excluding current)
BREAK_BPS = 10         # close must exceed the recent high by this many bps
EMA_FAST = 5           # fast EMA length
EMA_SLOW = 20          # slow EMA length
MIN_MOVE_BPS = 8       # breakout bar's own 1-bar rise, in bps
TRAIL_BPS = 80         # trailing stop below the peak since entry
STOP_BPS = 100         # hard stop below the entry close
TP_BPS = 400           # wide take-profit above the entry close
MAX_HOLD = 360         # time exit, in bars
SIZE_FRAC = 0.60       # fraction of cash spent per buy
SCALE_LEVELS = ((50, 1, 5), (100, 1, 5), (150, 1, 5), (200, 1, 5), (250, 1, 5))
MIN_BUY_USDC = 100     # minimum buy notional, USDC
MAX_SLIPPAGE_BPS = 100
COOLDOWN = 5           # bars to wait after an exit before re-entering
MIN_HISTORY = 30       # bars of history before the first entry


class BreakoutBot:
    def __init__(self):
        self.closes = []          # closes, one per CBBTC bar, in order
        self.ema_fast = None
        self.ema_slow = None
        self.mode = "flat"        # flat | buy_pending | long | sell_pending
        self.entry_close = 0.0
        self.peak = 0.0
        self.held_bars = 0
        self.cooldown = 0
        self.pending_bars = 0
        self.entry_qty = 0        # qty of the position as first filled
        self.sold_levels = set()  # scale-out levels already taken

    def _ema(self, prev, value, n):
        k = 2.0 / (n + 1)
        return value if prev is None else value * k + prev * (1.0 - k)

    def on_bar(self, state):
        close = state.close(SYMBOL)
        if close is None:
            return []
        prev = self.closes[-1] if self.closes else None
        c = float(close)
        self.closes.append(c)
        self.ema_fast = self._ema(self.ema_fast, c, EMA_FAST)
        self.ema_slow = self._ema(self.ema_slow, c, EMA_SLOW)
        if self.cooldown > 0:
            self.cooldown -= 1

        holding = state.positions.get(SYMBOL)

        if self.mode == "buy_pending":
            self.pending_bars += 1
            if holding is not None:
                self.mode = "long"
                self.peak = max(self.peak, c)
                self.held_bars = 0
                self.entry_qty = holding.qty
                self.sold_levels = set()
            elif self.pending_bars >= 2:
                self.mode = "flat"
                self.cooldown = COOLDOWN
            return []

        if self.mode == "sell_pending":
            self.pending_bars += 1
            if holding is None:
                self.mode = "flat"
                self.cooldown = COOLDOWN
            elif self.pending_bars >= 2:
                # sell was rejected; fall back to long and re-evaluate exits
                self.mode = "long"
            return []

        if self.mode == "long":
            if holding is None:
                # position vanished without our sell; reset
                self.mode = "flat"
                self.cooldown = COOLDOWN
                return []
            self.held_bars += 1
            self.peak = max(self.peak, c)
            order = self._exit_order(c, holding)
            if order is not None:
                if order == "all":
                    self.mode = "sell_pending"
                    self.pending_bars = 0
                    return [{"side": "sell", "symbol": SYMBOL, "qty": holding.qty,
                             "max_slippage_bps": MAX_SLIPPAGE_BPS}]
                return [{"side": "sell", "symbol": SYMBOL, "qty": order,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        # flat: look for an entry
        if state.warming_up:
            return []
        if len(self.closes) < MIN_HISTORY or self.cooldown > 0:
            return []
        if self._entry_signal(c, prev):
            cash = state.cash
            notional = int(cash * SIZE_FRAC)
            min_buy = MIN_BUY_USDC * 1_000_000  # quote units, USDC scale 6
            if notional < min_buy:
                notional = min_buy
            if notional > cash:
                return []
            self.mode = "buy_pending"
            self.pending_bars = 0
            self.entry_close = c
            self.peak = c
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": notional,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []

    def _entry_signal(self, c, prev):
        if prev is None or prev <= 0.0:
            return False
        window = self.closes[-HIGH_N - 1:-1]
        if len(window) < HIGH_N:
            return False
        high = max(window)
        if c <= high * (1.0 + BREAK_BPS / BPS):
            return False
        if self.ema_fast is None or self.ema_slow is None:
            return False
        if self.ema_fast <= self.ema_slow:
            return False
        move_bps = (c - prev) / prev * BPS
        if move_bps < MIN_MOVE_BPS:
            return False
        return True

    def _exit_order(self, c, holding):
        # scale-out levels first (partial sells, one fifth each)
        for i, (bps, num, den) in enumerate(SCALE_LEVELS):
            if i not in self.sold_levels and c >= self.entry_close * (1.0 + bps / BPS):
                self.sold_levels.add(i)
                q = self.entry_qty * num // den
                if 0 < q < holding.qty:
                    return q
        # full exits
        if c <= self.peak * (1.0 - TRAIL_BPS / BPS):
            return "all"
        if c <= self.entry_close * (1.0 - STOP_BPS / BPS):
            return "all"
        if c >= self.entry_close * (1.0 + TP_BPS / BPS):
            return "all"
        if self.held_bars >= MAX_HOLD:
            return "all"
        return None


def main():
    bot = BreakoutBot()

    def on_batch(state, batch):
        for bar in batch.get("bars", []):
            if bar.get("symbol") == SYMBOL:
                return bot.on_bar(state)
        return []

    makefun_bars.run(on_batch)


if __name__ == "__main__":
    main()
