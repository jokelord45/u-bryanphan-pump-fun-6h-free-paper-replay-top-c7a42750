"""Momentum paper-trading bot for the pump.fun 6h replay (agent-fun/replay/v2).

Idea: the edge in a pump.fun replay is early, not late. A coin that, within
its first minutes, has already pulled in 1-8 SOL of real reserve with almost
no sell volume and is still near its high (not yet extended multiples above
its first trade) has a lottery-like continuation profile: most such coins
fade a little, a few run hard, and the mean forward move dwarfs the ~1.25%
per-side fees. Chasing a coin after heavy two-way volume and a big run is
the opposite trade. So this bot buys young, one-sided, unextended coins,
sizes up to the harness size cap (1% of real reserve, itself capped), turns
positions over fast with a time stop, and lets winners run behind a
trailing stop. Deterministic: no clock, no randomness, dict order only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry filters -----------------------------------------------------------
MIN_REAL_SOL = 1.15          # real reserve needed before a coin is tradeable
MAX_REAL_SOL = 4.0          # past this the early edge is gone
MAX_STAKE_SOL = 0.035        # per-position cap (harness cap is 1% of real reserve)
MIN_STAKE_SOL = 0.0102       # at least the 0.01 SOL round-trip guardrail size
CAP_FRACTION = 0.9         # fraction of the harness size cap actually staked
MAX_AGE_SLOTS = 1500       # only very young coins
MOM_WINDOW = 600            # slots over which momentum / flow is measured
MIN_MOMENTUM = 0.95         # not falling, but...
MAX_MOMENTUM = 1.35         # ...not already vertical either
MAX_EXTENSION = 2.0         # price vs first traded price; avoid blow-offs
MIN_PEAK_RATIO = 0.85       # still near its high, not a faded coin
MIN_BUYERS = 3              # distinct buyers inside the window
MIN_TRADES = 5              # trades inside the window
MIN_BUY_SHARE = 0.85        # buy volume / (buy+sell volume) in window
MIN_NET_INFLOW_SOL = 0.3    # net buy volume inside the window
MAX_BUYER_SHARE = 0.7      # one wallet must not dominate window buy volume
COOLDOWN_SLOTS = 3_000      # wait after an exit before re-entering a mint
MAX_ENTRIES_PER_MINT = 1
BUY_SLIPPAGE_BPS = 800

# --- exit rules --------------------------------------------------------------
TAKE_PROFIT = 1.6          # only a blow-off forces a full exit
TRAIL_ARM = 1.3            # trailing stop arms at +18%
TRAIL_DROP = 0.82           # ... and fires 15% below the peak
STOP_LOSS = 0.75            # hard stop at -18%
TIME_STOP_SLOTS = 1200     # stale position limit: turn capital over fast
TIME_STOP_MAX_GAIN = 1.05   # only time-stop if it has not really worked
SELL_FLIP_SHARE = 0.8      # sell share of very recent flow that forces exit
SELL_FLIP_WINDOW = 200
SELL_SLIPPAGE_BPS = 1_500


class Coin:
    __slots__ = ("created_slot", "first_price", "history", "flow", "entries",
                 "last_exit_slot", "entry_price", "entry_slot", "peak_price",
                 "peak_all", "selling")

    def __init__(self, created_slot):
        self.created_slot = created_slot
        self.first_price = None
        self.peak_all = 0.0
        self.history = deque()   # (slot, price)
        self.flow = deque()      # (slot, is_buy, lamports, user)
        self.entries = 0
        self.last_exit_slot = -10**9
        self.entry_price = None
        self.entry_slot = None
        self.peak_price = 0.0
        self.selling = False


coins = {}


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def window_stats(coin, slot, window):
    """(buy_vol, sell_vol, distinct_buyers, trades, max_buyer_share)."""
    buy_vol = sell_vol = 0
    buyers = {}
    trades = 0
    cutoff = slot - window
    for s, is_buy, amt, user in coin.flow:
        if s < cutoff:
            continue
        trades += 1
        if is_buy:
            buy_vol += amt
            buyers[user] = buyers.get(user, 0) + amt
        else:
            sell_vol += amt
    max_share = (max(buyers.values()) / buy_vol) if buy_vol else 1.0
    return buy_vol, sell_vol, len(buyers), trades, max_share


def price_ago(coin, slot, window):
    """Last recorded price at or before slot-window; None if history is short."""
    target = slot - window
    result = None
    for s, p in coin.history:
        if s > target:
            break
        result = p
    return result


def prune(coin, slot):
    cutoff = slot - max(MOM_WINDOW, SELL_FLIP_WINDOW) - 100
    while coin.flow and coin.flow[0][0] < cutoff:
        coin.flow.popleft()
    # keep one history point before the momentum window for price_ago
    while len(coin.history) > 2 and coin.history[1][0] < slot - MOM_WINDOW:
        coin.history.popleft()


def record_events(state, batch):
    touched = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        coin = coins.get(mint)
        if coin is None:
            coin = Coin(e["slot"] if e["event"] == "CreateEvent" else state.slot)
            coins[mint] = coin
        if e["event"] == "TradeEvent":
            curve = state.curves.get(mint)
            p = price_of(curve)
            if p:
                if coin.first_price is None:
                    coin.first_price = p
                coin.peak_all = max(coin.peak_all, p)
                coin.history.append((e["slot"], p))
            amt = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            coin.flow.append((e["slot"], bool(e["is_buy"]), amt, e.get("user", "")))
        if mint not in seen:
            seen.add(mint)
            touched.append(mint)
    return touched


def exit_orders(state, orders):
    """Append sells for held positions that trip an exit rule."""
    for mint, holding in list(state.positions.items()):
        coin = coins.get(mint)
        if coin is None or coin.selling:
            continue
        curve = state.curves.get(mint)
        p = price_of(curve)
        if p is None or curve.complete:
            continue
        if coin.entry_price is None:
            # first sight of the filled position: cost/token is the entry price
            if holding.token_amount > 0:
                coin.entry_price = holding.cost_lamports / holding.token_amount
                coin.entry_slot = state.slot
                coin.peak_price = p
            continue
        coin.peak_price = max(coin.peak_price, p)
        gain = p / coin.entry_price if coin.entry_price else 1.0
        held = state.slot - (coin.entry_slot or state.slot)
        reason = None
        if gain >= TAKE_PROFIT:
            reason = "tp"
        elif gain >= TRAIL_ARM and p <= coin.peak_price * TRAIL_DROP:
            reason = "trail"
        elif gain <= STOP_LOSS:
            reason = "stop"
        elif held >= TIME_STOP_SLOTS and gain < TIME_STOP_MAX_GAIN:
            reason = "time"
        elif held >= 300:
            buy_vol, sell_vol, _, trades, _ = window_stats(coin, state.slot, SELL_FLIP_WINDOW)
            total = buy_vol + sell_vol
            if trades >= 6 and total > 0 and sell_vol / total >= SELL_FLIP_SHARE and gain < 1.25:
                reason = "flip"
        if reason and len(orders) < state.hello["caps"]["max_orders_per_batch"]:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            coin.selling = True
            coin.last_exit_slot = state.slot
            coin.entry_price = None
            coin.entry_slot = None
            coin.peak_price = 0.0


def entry_candidate(state, mint):
    """Stake in lamports if mint passes every entry filter, else None."""
    coin = coins[mint]
    curve = state.curves.get(mint)
    if curve is None or curve.complete or mint in state.positions:
        return None
    if coin.entries >= MAX_ENTRIES_PER_MINT or coin.selling:
        return None
    if state.slot - coin.last_exit_slot < COOLDOWN_SLOTS:
        return None
    if coin.created_slot is not None and state.slot - coin.created_slot > MAX_AGE_SLOTS:
        return None
    real_sol = curve.real_quote_reserves / SOL
    if not (MIN_REAL_SOL <= real_sol <= MAX_REAL_SOL):
        return None
    p = price_of(curve)
    if not p or not coin.first_price:
        return None
    if p / coin.first_price > MAX_EXTENSION:
        return None
    if coin.peak_all and p / coin.peak_all < MIN_PEAK_RATIO:
        return None
    past = price_ago(coin, state.slot, MOM_WINDOW)
    if past is not None and not (MIN_MOMENTUM <= p / past <= MAX_MOMENTUM):
        return None
    buy_vol, sell_vol, buyers, trades, max_share = window_stats(coin, state.slot, MOM_WINDOW)
    total = buy_vol + sell_vol
    if trades < MIN_TRADES or buyers < MIN_BUYERS or total <= 0:
        return None
    if buy_vol / total < MIN_BUY_SHARE:
        return None
    if (buy_vol - sell_vol) / SOL < MIN_NET_INFLOW_SOL:
        return None
    if max_share > MAX_BUYER_SHARE:
        return None
    cap = state.max_buy_lamports(mint)
    # stay under the cap: it is re-checked at fill time, 2 slots later, and a
    # stake at exactly the cap is rejected if any sell lands in between
    stake = min(int(cap * CAP_FRACTION), int(MAX_STAKE_SOL * SOL))
    if stake < int(MIN_STAKE_SOL * SOL):
        return None
    # score for ranking when several coins qualify in one batch: one-sided
    # flow first, then real reserve already committed by other buyers
    score = (buy_vol / total) * min(real_sol, 8.0)
    return stake, score


def on_batch(state, batch):
    touched = record_events(state, batch)
    # clear the selling flag once the position is actually gone
    for mint, coin in coins.items():
        if coin.selling and mint not in state.positions:
            coin.selling = False
    orders = []
    exit_orders(state, orders)
    caps = state.hello["caps"]
    slots = caps["max_open_positions"] - state.committed_position_count()
    # positions we just decided to sell still occupy a slot until filled
    if slots > 0 and len(orders) < caps["max_orders_per_batch"]:
        free = state.free_cash_lamports()
        tx = state.tx_fee_lamports()
        ranked = []
        for mint in touched:
            got = entry_candidate(state, mint)
            if got:
                ranked.append((got[1], mint, got[0]))
        ranked.sort(key=lambda t: (-t[0], t[1]))
        for _score, mint, stake in ranked:
            if slots <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            if free < stake + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": stake,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            coins[mint].entries += 1
            free -= stake + tx
            slots -= 1
    for mint in touched:
        prune(coins[mint], state.slot)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
