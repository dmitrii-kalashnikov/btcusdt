"""Look-ahead, cost and data checks on 2021-2025. usage: audit.py DATA_DIR"""
import sys

import numpy as np

import engine as e
from fetch import COINS
from reproduce import END, book, cut, d, ms, res

N = len(d["c"])
when = lambda j: str(np.datetime64(ms(2021) + int(j) * e.HOUR, "ms"))[:16]

# 1. Look-ahead: scramble every price after a cut-off; decisions up to it must not move.
rng = np.random.default_rng(0)
worst = 0
for stop in rng.integers(8000, N - 2000, 6):
    stop = int(stop) // 4 * 4
    fake = {k: v.copy() for k, v in d.items()}
    noise = np.exp(np.cumsum(rng.normal(0, .02, (N - stop, len(COINS))), 0))
    for f in "ohlc":
        fake[f][stop:] = d[f][stop:] * noise
    tr = e.bitcoin_trend(fake, 0)
    for k in range(len(COINS)):
        t = e.trades(fake, k, e.signals(fake, k, tr))
        early = lambda ts: [(j, x if x < stop else None, s, a) for j, x, s, a, _ in ts if j < stop]
        worst += early(t) != early(book[k])
print("coins whose past decisions changed when the future was scrambled:", worst, "of", 6 * len(COINS))

# 2. Data: gaps, delistings, trades closed because data ended.
for k, coin in enumerate(COINS):
    live = d["real"][:, k] & (d["v"][:, k] > 0)
    first, last = np.flatnonzero(live)[[0, -1]]
    gaps = int((~live[first:last + 1]).sum())
    if first or last < N - 1 or gaps:
        forced = [when(j) for j, x, *_ in book[k] if x == last]
        print(f"{coin}: first {when(first)} last {when(last)} missing or no-volume hours inside {gaps}; forced exits {forced}")
    q = d["f"][:last + 1, k] != 0
    hole = np.diff(np.flatnonzero(q)).max()
    if hole > 24:
        print(f"{coin}: longest run without a funding payment {hole} h")

# 3. Costs, 2023-2025 base.
s = cut(2023, 2026)
w = e.book_weights(d, book, 1)
nxt = np.vstack([d["o"][1:], d["c"][-1:]])
mv = np.nan_to_num(nxt / d["o"] - 1)
turn = np.abs(np.diff(np.vstack([np.zeros((1, w.shape[1])), w]), axis=0)).sum(1)
gross = (w * mv).sum(1)
fund = (w * d["f"][1:]).sum(1)
r = res["base"]
drift = np.abs(w * (mv - r[:, None])).sum(1) * (e.FEE + .0003)
print("2023-2025 no costs", f"{e.total(gross[s]):+.2%}", "| fees+slippage only", f"{e.total((gross - turn * .00085)[s]):+.2%}",
      "| all costs", f"{e.total(r[s]):+.2%}", "| also charging the hourly re-sizing", f"{e.total((r - drift)[s]):+.2%}")
print("turnover x equity", turn[s].sum(), "hours at the 100% cap", f"{(np.abs(w).sum(1)[s] > .999999).mean():.1%}")
for side in (1, -1):
    part = np.where(np.sign(w) == side, w, 0)
    alone = (part * (mv - d["f"][1:])).sum(1) - np.abs(np.diff(np.vstack([np.zeros((1, w.shape[1])), part]), axis=0)).sum(1) * .00085
    n = sum(j >= s.start and z == side for ts in book for j, _, z, *_ in ts)
    print("long" if side == 1 else "short", f"{e.total(alone[s]):+.2%}", "trades", n)
btc = (mv - d["f"][1:])[:, 0]
print("bitcoin perpetual with funding", f"{e.total(btc[s]):+.2%} dd {e.drawdown(btc[s]):.2%}", "| price only", f"{e.total(mv[s, 0]):+.2%} dd {e.drawdown(mv[s, 0]):.2%}")

# 4. Losses past the stop, because stops are read on hourly closes.
over = []
for k, ts in enumerate(book):
    for j, x, side, a, z in ts:
        if j >= s.start:
            m = side * (nxt[x, k] / d["c"][j, k] - 1) / (2 * a)
            if m <= -1:
                over.append(-m)
over = np.array(over)
print("stopped trades", len(over), "mean loss in R", over.mean().round(3), "worst", over.max().round(2))
