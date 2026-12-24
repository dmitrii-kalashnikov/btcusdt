"""Rebuild 2021-2025 and compare with the frozen trades and daily returns.
usage: reproduce.py DATA_DIR"""
import csv
import sys
from datetime import datetime, timezone

import numpy as np

import engine as e
from fetch import COINS

ms = lambda y, m=1, d=1: int(datetime(y, m, d, tzinfo=timezone.utc).timestamp() * 1000)
at = lambda j: (ms(2021) + (j + 1) * e.HOUR) // 1000
END = ms(2026)

d = e.load(sys.argv[1], COINS, END)
trend = e.bitcoin_trend(d, 0)
book = [e.trades(d, k, e.signals(d, k, trend)) for k in range(len(COINS))]
mine = {(COINS[k], s, at(j)): (at(x), a, abs(z)) for k, ts in enumerate(book) for j, x, s, a, z in ts}
stamp = lambda s: int(datetime.fromisoformat(s).timestamp())
theirs = {(r["coin"], int(r["side"]), stamp(r["decided_at"])):
          (stamp(r["exit_decided_at"]), float(r["atr_share"]), abs(float(r["weight_before_cap"])))
          for r in csv.DictReader(open("strategy_lab/frozen_trades.csv"))}
show = lambda k: (*k[:2], str(datetime.fromtimestamp(k[2], timezone.utc)))
print("trades mine/theirs/common", len(mine), len(theirs), len(mine.keys() & theirs.keys()))
for name, only in (("only mine", mine.keys() - theirs.keys()), ("only theirs", theirs.keys() - mine.keys())):
    print(name, len(only), [show(k) for k in sorted(only, key=lambda k: k[2])[:8]])
both = mine.keys() & theirs.keys()
bad = [k for k in both if mine[k][0] != theirs[k][0]]
print("different exits", len(bad), [(show(k), (mine[k][0] - theirs[k][0]) / 3600) for k in bad[:8]])
if both:
    print("largest gap: atr", max(abs(mine[k][1] - theirs[k][1]) for k in both),
          "weight", max(abs(mine[k][2] - theirs[k][2]) for k in both))

daily = list(csv.DictReader(open("strategy_lab/frozen_daily.csv")))
res = {}
for label, delay, slip in (("base", 1, .0003), ("stress", 2, .0005)):
    w = e.book_weights(d, book, delay)
    r = res[label] = e.hourly(d, w, slip)
    day = np.prod(1 + r.reshape(-1, 24), axis=1) - 1
    gap = np.abs(day - np.array([float(q[label]) for q in daily]))
    print(label, "largest daily gap", gap.max(), "on", daily[int(gap.argmax())]["day"][:10], "days over 1e-6:", int((gap > 1e-6).sum()))
    if label == "base":
        print("average exposure", np.abs(w).sum(1).mean())
cut = lambda a, b: slice((ms(a) - ms(2021)) // e.HOUR, (ms(b) - ms(2021)) // e.HOUR)
for a, b in ((2021, 2022), (2022, 2023), (2023, 2024), (2024, 2025), (2025, 2026), (2023, 2026)):
    n = sum(ms(a) <= k[2] * 1000 < ms(b) for k in mine)
    print(a, b - 1, *(f"{x} {e.total(res[x][cut(a, b)]):+.4%} dd {e.drawdown(res[x][cut(a, b)]):.4%}" for x in res), "trades", n)
