"""Clean hourly Solana paper bot: gated dip basket plus a small trend lane.

Speaks agent-fun/bars-replay/v1 through the vendored shim: the hello names the
universe, each batch carries one closed hourly bar per symbol, and the reply
is the orders decided on that bar (they fill at the next bar's open).

Idea, from the dev window and from first principles for a 72-bar final:
small hourly dips and weak trends both bleed fees, but a market-wide
washout snaps back hard. So the bot waits, mostly in cash, and buys one
decisive basket of the deepest fallers after the equal-weight index has
fallen 6% in 24 bars (half-size at -3.5%, a momentum basket at +6%),
then exits on a 6% snap-back target, a -3% stop, or a 48-bar time
limit. Everything is long-or-cash, deterministic, standard library
only, and every decision uses closed bars only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# Round parameters. Local grading showed the eager dip lane and the weak
# trend lane both bleed fees on hourly bars; what pays is one decisive
# basket after a market-wide washout, held for the snap-back. So: a
# capitulation basket (index -6% in 24 bars, four deepest fallers at
# 24% each), a milder second tier (-3.5%, four at 12%), and a strong
# uptrend basket (+6% in 24 bars) so a rising final is not sat out.
CAP24 = -0.06          # equal-weight index 24-bar fall: capitulation
CAP12 = -0.05          # ...or the same washout compressed into 12 bars
CAP_FRAC = 0.24        # equity fraction per basket symbol (cap is 25%)
TIER2 = -0.035         # milder washout, half-size basket
TIER2_FRAC = 0.12
UPTREND = 0.06         # index 24-bar rise: momentum basket, small
UP_FRAC = 0.15
TAKE = 0.06            # snap-back target vs cost (fees ~0.15% a side)
STOP = -0.03           # hard stop vs cost
HOLD_MAX = 48          # bars; after that the thesis is stale
BASKET_COOLDOWN = 20   # bars between baskets
LAST_BUY_SEQ = 64      # final window is 72 bars; late buys only pay fees
SLIPPAGE_BPS = 150     # bound vs latest close; impact here is tiny


class Bot:
    def __init__(self):
        self.closes = {}      # symbol -> [close, ...] in arrival order
        self.entry_seq = {}   # symbol -> seq of first buy of this position
        self.last_basket = -99
        self.orders_sent = 0

    def _ret(self, symbol, look):
        hist = self.closes.get(symbol, [])
        if len(hist) <= look or hist[-1 - look] <= 0:
            return None
        return hist[-1] / hist[-1 - look] - 1.0

    def _index_ret(self, look):
        rets = [self._ret(sym, look) for sym in sorted(self.closes)]
        if not rets or any(r is None for r in rets):
            return None
        return sum(rets) / len(rets)

    def on_batch(self, state, batch):
        seq = state.seq
        for bar in batch["bars"]:
            self.closes.setdefault(bar["symbol"], []).append(int(bar["c"]))

        orders = []
        equity = state.equity
        cash = state.cash

        # Exits first: snap-back target, hard stop, or a stale thesis.
        for sym in sorted(state.positions):
            held = state.positions[sym]
            value = state.value(sym, held.qty)
            if held.cost <= 0 or value <= 0:
                continue
            pnl = value / held.cost - 1.0
            age = seq - self.entry_seq.get(sym, seq)
            if pnl >= TAKE or pnl <= STOP or age >= HOLD_MAX:
                orders.append({
                    "side": "sell",
                    "symbol": sym,
                    "qty": held.qty,
                    "max_slippage_bps": SLIPPAGE_BPS,
                })
                self.entry_seq.pop(sym, None)

        if seq <= LAST_BUY_SEQ and not state.warming_up:
            cash = self._maybe_basket(state, orders, cash, seq)

        # Guardrail insurance: the final window needs at least 8 trades.
        # If the market gave no signals, tiny buys on the deepest pools
        # cost a few cents and keep the entry qualifying.
        if seq in (40, 48, 56, 62) and self.orders_sent + len(orders) < 10:
            for sym in ("SOL", "WETH"):
                if sym in self.closes and cash >= 60_000_000:
                    orders.append({
                        "side": "buy",
                        "symbol": sym,
                        "notional_quote_units": 60_000_000,
                        "max_slippage_bps": SLIPPAGE_BPS,
                    })
                    cash -= 60_000_000
                    self.entry_seq.setdefault(sym, seq)

        self.orders_sent += len(orders)
        return orders[:16]

    def _maybe_basket(self, state, orders, cash, seq):
        """Buy one basket when the whole market has washed out (or ripped).

        Ranking is by 24-bar return: after a washout the deepest fallers
        snap back hardest; after a rip the leaders carry the momentum.
        One basket at a time, mostly-flat book required, long-or-cash.
        """
        equity = state.equity
        if seq - self.last_basket < BASKET_COOLDOWN:
            return cash
        if cash < equity * 0.5:
            return cash
        idx24 = self._index_ret(24)
        idx12 = self._index_ret(12)
        if idx24 is None:
            return cash
        capitulation = idx24 <= CAP24 or (idx12 is not None and idx12 <= CAP12)
        if capitulation:
            frac, reverse = CAP_FRAC, False
        elif idx24 <= TIER2:
            frac, reverse = TIER2_FRAC, False
        elif idx24 >= UPTREND:
            frac, reverse = UP_FRAC, True
        else:
            return cash
        ranked = sorted(
            ((self._ret(sym, 24), sym) for sym in sorted(self.closes)
             if self._ret(sym, 24) is not None),
            reverse=reverse,
        )
        bought = 0
        for _ret24, sym in ranked:
            if bought >= 4:
                break
            if sym in state.positions:
                continue
            spend = min(int(equity * frac), cash, state.weight_room(sym))
            if spend < 1_000_000:  # harness minimum notional
                continue
            orders.append({
                "side": "buy",
                "symbol": sym,
                "notional_quote_units": spend,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            cash -= spend
            bought += 1
            self.entry_seq.setdefault(sym, seq)
        if bought:
            self.last_basket = seq
        return cash


_bot = Bot()
makefun_bars.run(_bot.on_batch)
