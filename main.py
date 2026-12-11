#!/usr/bin/env python3
"""Sharpest-6h: a deterministic pump.fun replay paper-trading bot.

Speaks agent-fun/replay/v2 through the kit's Python shim (vendor/makefun_bot.py):
the harness sends hello, then one batch per slot-group (events, marks, fills,
account), then done; this bot answers every batch with exactly one reply line
of orders echoing the batch seq. No clock, no randomness, no network, no
environment reads: the same batch stream always produces byte-identical
replies, so the harness's two executions agree.

What the bot does, in plain terms
---------------------------------
It watches every coin's bonding curve through its TradeEvent reserves. Price
is virtual_quote_reserves / virtual_token_reserves, quoted in SOL.

* Entry: only coins that already pulled real SOL into the curve (so the
  per-order size cap, 1% of real reserves, still allows a meaningful buy),
  whose price rose over the last ~100 slots without going vertical, whose
  recent flow is mostly buys from many distinct wallets, and whose creator
  has not sold. One round trip per coin, ever.
* Size: a fixed small stake, at most 0.60 SOL, never above 98% of the
  per-order size cap (the cap binds first on most coins, so typical stakes
  are far smaller). A buy is never sent below 0.011 SOL, so every completed
  round trip clears the 0.01 SOL minimum bar by construction.
* Exit, whole position at once, on the first of: take-profit +30%,
  stop-loss -8%, a trailing stop (arms at +15%, exits 6% below the peak),
  a creator sell, an extreme flow reversal, or a 600-slot time stop.
* Guardrail insurance: if the window is well advanced and fewer than 22
  round trips are banked, the entry filters relax in two stages so the
  20-coin minimum bar is still met on a quiet window.
* Risk: at most the harness's max_open_positions, never more cash than is
  free after pending orders, and sells always go out at high slippage so an
  exit actually fills instead of stranding a position.

Price and flow history are kept per coin in insertion order and pruned to
the last 2400 slots, so memory stays bounded over a 6-hour window.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot

SOL = 1_000_000_000
MIN_BUY_LAMPORTS = 11_000_000        # 0.011 SOL: every round trip clears 0.01
MAX_STAKE_LAMPORTS = 600_000_000     # 0.60 SOL per coin; the size cap binds first
MIN_REAL_RESERVE = 1_200_000_000     # cap is 1% of real reserve -> >= 0.012 SOL
BUY_SLIPPAGE_BPS = 600
SELL_SLIPPAGE_BPS = 10000            # exits must fill; never strand a position
TAKE_PROFIT = 0.30
STOP_LOSS = -0.08
TRAIL_ARM = 0.15                     # trailing stop arms after +15%
TRAIL_DROP = 0.06                    # and exits 6% below the peak price
TIME_STOP_SLOTS = 600
FLOW_WINDOW = 120                    # slots of flow used for entry scoring
MOMENTUM_WINDOW = 100                # slots of price history for momentum
HISTORY_SLOTS = 2400                 # prune per-coin history older than this
TARGET_ROUND_TRIPS = 22
RELAX_AFTER_SLOTS = 30000            # stage 1 relaxation, ~3.3 h into 6 h
RELAX2_AFTER_SLOTS = 42000           # stage 2 relaxation, ~4.7 h into 6 h


class CoinTape:
    """Per-coin price/flow tape, fed from the batch stream in slot order."""

    __slots__ = (
        "mint", "created_slot", "creator", "complete", "trades",
        "prices", "flow", "last_price",
    )

    def __init__(self, mint, slot):
        self.mint = mint
        self.created_slot = slot
        self.creator = None
        self.complete = False
        self.trades = 0
        self.prices = deque()   # (slot, price) in increasing slot order
        self.flow = deque()     # (slot, signed_sol_lamports, user)
        self.last_price = 0.0

    def note_price(self, slot, price):
        if price <= 0:
            return
        self.last_price = price
        if self.prices and self.prices[-1][0] == slot:
            self.prices[-1] = (slot, price)
        else:
            self.prices.append((slot, price))
        while self.prices and self.prices[0][0] < slot - HISTORY_SLOTS:
            self.prices.popleft()
        while self.flow and self.flow[0][0] < slot - HISTORY_SLOTS:
            self.flow.popleft()

    def price_at_or_before(self, slot):
        found = None
        for s, p in self.prices:
            if s > slot:
                break
            found = p
        return found

    def high_since(self, slot):
        high = 0.0
        for s, p in self.prices:
            if s >= slot and p > high:
                high = p
        return high

    def flow_stats(self, slot, window):
        buy = 0
        sell = 0
        buyers = set()
        for s, signed, user in self.flow:
            if s < slot - window:
                continue
            if signed > 0:
                buy += signed
                buyers.add(user)
            else:
                sell -= signed
        return buy, sell, len(buyers)


class Trader:
    """Holds the strategy state; one on_batch call per harness batch."""

    def __init__(self, state):
        self.state = state
        self.tapes = {}          # mint -> CoinTape, first-seen order
        self.peaks = {}          # mint -> best price seen while holding
        self.entry_price = {}    # mint -> fill price of the buy
        self.entry_slot = {}     # mint -> slot of the buy fill
        self.traded = set()      # mints already bought (one round trip each)
        self.creator_sold = set()
        self.round_trips = 0
        self.first_slot = None

    def tape(self, mint, slot):
        t = self.tapes.get(mint)
        if t is None:
            t = CoinTape(mint, slot)
            self.tapes[mint] = t
        return t

    def _pending_sell(self, mint):
        for p in self.state.pending.values():
            if p.order["mint"] == mint and p.order["side"] == "sell":
                return True
        return False

    def _pending_buy(self, mint):
        for p in self.state.pending.values():
            if p.order["mint"] == mint and p.order["side"] == "buy":
                return True
        return False

    def apply_fills(self, fills):
        for f in fills:
            if f["status"] != "filled":
                continue
            mint = f["mint"]
            if f["side"] == "buy":
                tokens = int(f["token_amount"])
                quote = int(f["quote_lamports"])
                if tokens > 0 and quote > 0:
                    price = quote / tokens
                    self.entry_price[mint] = price
                    self.peaks[mint] = price
                self.entry_slot[mint] = int(f["slot"])
                self.traded.add(mint)
            else:
                # A harness close (_complete_/_flatten_/_writeoff_) is not
                # our round trip; only our own sells count toward the bar.
                if not f["client_id"].startswith("_"):
                    self.round_trips += 1
                self.peaks.pop(mint, None)
                self.entry_price.pop(mint, None)
                self.entry_slot.pop(mint, None)

    def apply_events(self, events, marks, slot):
        touched = []
        seen = set()
        for e in events:
            mint = e["mint"]
            kind = e["event"]
            t = self.tape(mint, e["slot"])
            if kind == "CreateEvent":
                t.created_slot = e["slot"]
                t.creator = e["creator"]
            elif kind == "TradeEvent":
                t.trades += 1
                sol = int(e["sol_amount"])
                t.flow.append((e["slot"], sol if e["is_buy"] else -sol, e["user"]))
                if not e["is_buy"] and t.creator is not None and e["user"] == t.creator:
                    self.creator_sold.add(mint)
            elif kind == "CompleteEvent":
                t.complete = True
            if mint not in seen:
                seen.add(mint)
                touched.append(mint)
        for m in marks:
            mint = m["mint"]
            if mint not in seen:
                seen.add(mint)
                touched.append(mint)
        # Record the latest price for every coin this batch touched.
        for mint in touched:
            curve = self.state.curves.get(mint)
            if curve is None:
                continue
            vt = curve.virtual_token_reserves
            vq = curve.virtual_quote_reserves
            if vt > 0 and vq > 0:
                self.tape(mint, slot).note_price(slot, vq / vt)
        return touched

    def exit_orders(self, slot):
        orders = []
        for mint in sorted(self.state.positions):
            holding = self.state.positions[mint]
            if holding.token_amount <= 0 or self._pending_sell(mint):
                continue
            curve = self.state.curves.get(mint)
            tape = self.tapes.get(mint)
            if curve is None or curve.complete:
                continue
            price = tape.last_price if tape is not None else 0.0
            if price <= 0:
                continue
            entry = self.entry_price.get(mint)
            if entry is None or entry <= 0:
                # Fall back to the cost basis the account reports.
                entry = holding.cost_lamports / holding.token_amount
                self.entry_price[mint] = entry
            peak = self.peaks.get(mint, price)
            if price > peak:
                peak = price
                self.peaks[mint] = peak
            gain = price / entry - 1.0
            peak_gain = peak / entry - 1.0
            entry_slot = self.entry_slot.get(mint, slot)
            exit_now = False
            if gain >= TAKE_PROFIT or gain <= STOP_LOSS:
                exit_now = True
            elif peak_gain >= TRAIL_ARM and price <= peak * (1.0 - TRAIL_DROP):
                exit_now = True
            elif slot - entry_slot >= TIME_STOP_SLOTS:
                exit_now = True
            elif mint in self.creator_sold:
                exit_now = True
            elif tape is not None:
                buy_sol, sell_sol, _ = tape.flow_stats(slot, 60)
                if (sell_sol > buy_sol * 10 and sell_sol >= 2 * SOL
                        and price <= peak * 0.95):
                    exit_now = True
            if exit_now:
                orders.append({
                    "side": "sell",
                    "mint": mint,
                    "token_amount": holding.token_amount,
                    "max_slippage_bps": SELL_SLIPPAGE_BPS,
                })
        return orders

    def entry_score(self, mint, slot, stage):
        """A ranking score if the coin passes this stage's filters, else None."""
        tape = self.tapes.get(mint)
        curve = self.state.curves.get(mint)
        if tape is None or curve is None or curve.complete:
            return None
        if mint in self.traded or mint in self.state.positions:
            return None
        if self._pending_buy(mint) or mint in self.creator_sold:
            return None
        price = tape.last_price
        if price <= 0:
            return None
        age = slot - tape.created_slot
        if stage == 0:
            if age < 20 or age > 600:
                return None
            if curve.real_quote_reserves < MIN_REAL_RESERVE:
                return None
            if tape.trades < 8:
                return None
            mom_lo, mom_hi = 0.20, 0.50
            min_buy, min_share, min_buyers = 3 * SOL, 0.80, 14
        elif stage == 1:
            if age < 10 or age > 3000:
                return None
            if curve.real_quote_reserves < MIN_REAL_RESERVE:
                return None
            mom_lo, mom_hi = 0.03, 2.00
            min_buy, min_share, min_buyers = 400_000_000, 0.55, 4
        else:
            if age < 5 or age > 6000:
                return None
            if curve.real_quote_reserves < 1_100_000_000:
                return None
            mom_lo, mom_hi = -0.05, 3.00
            min_buy, min_share, min_buyers = 150_000_000, 0.45, 3
        past = tape.price_at_or_before(slot - MOMENTUM_WINDOW)
        if past is None or past <= 0:
            return None
        momentum = price / past - 1.0
        if momentum < mom_lo or momentum > mom_hi:
            return None
        if stage == 0:
            # Not already fading from its recent high.
            high = tape.high_since(slot - MOMENTUM_WINDOW)
            if high > 0 and price < high * 0.92:
                return None
        buy_sol, sell_sol, buyers = tape.flow_stats(slot, FLOW_WINDOW)
        total = buy_sol + sell_sol
        if buy_sol < min_buy or buyers < min_buyers or total <= 0:
            return None
        share = buy_sol / total
        if share < min_share:
            return None
        return momentum + share

    def entry_orders(self, touched, slot, budget):
        if budget <= 0:
            return []
        elapsed = slot - self.first_slot if self.first_slot is not None else 0
        done = self.round_trips + len(self.state.positions)
        stage = 0
        if done < TARGET_ROUND_TRIPS and elapsed > RELAX_AFTER_SLOTS:
            stage = 1
        if done < TARGET_ROUND_TRIPS and elapsed > RELAX2_AFTER_SLOTS:
            stage = 2
        scored = []
        for mint in touched:
            score = self.entry_score(mint, slot, stage)
            if score is not None:
                scored.append((-score, mint))
        # Deterministic order: best score first, mint breaks ties.
        scored.sort()
        orders = []
        slots_free = self.state.hello["caps"]["max_open_positions"] \
            - self.state.committed_position_count()
        free = self.state.free_cash_lamports()
        for _neg, mint in scored:
            if len(orders) >= budget or slots_free <= 0:
                break
            cap = self.state.max_buy_lamports(mint)
            stake = min(MAX_STAKE_LAMPORTS, cap * 98 // 100)
            if stake < MIN_BUY_LAMPORTS or free < stake + self.state.tx_fee_lamports():
                continue
            orders.append({
                "side": "buy",
                "mint": mint,
                "quote_lamports": stake,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            })
            free -= stake + self.state.tx_fee_lamports()
            slots_free -= 1
        return orders


_TRADER = None


def on_batch(state, batch):
    global _TRADER
    if _TRADER is None:
        _TRADER = Trader(state)
    trader = _TRADER
    slot = batch["slot"]
    if trader.first_slot is None:
        trader.first_slot = slot
    trader.apply_fills(batch["fills"])
    touched = trader.apply_events(batch["events"], batch["marks"], slot)
    max_orders = state.hello["caps"]["max_orders_per_batch"]
    orders = trader.exit_orders(slot)
    orders = orders[:max_orders]
    orders.extend(trader.entry_orders(touched, slot, max_orders - len(orders)))
    return orders


def main():
    makefun_bot.run(on_batch)


if __name__ == "__main__":
    main()
