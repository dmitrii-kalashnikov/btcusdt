"""The single 2026 score of strategy_lab/FINAL_SPEC.md. usage: score_2026.py DATA_DIR

Committed before any 2026 price was downloaded. Choices the spec leaves open, fixed here:
- Slide test: the capped base weights of all coins move together, circularly inside the
  window, by every whole number of hours from 1 to T-1. Costs and funding are recharged.
  p = (1 + slides that earn at least as much) / (1 + slides).
- Bitcoin is the perpetual held at constant weight. It is shown with funding and as price
  only; the strategy must beat both on return / worst drop.
- Treasury bills: 3-month discount rate, monthly. July to November from FRED TB3MS; January
  to June set to 3.62, the 13-week auction of 30 March 2026, because those months could not
  be read. Simple interest for 334 days.
- The number of trades is the number decided inside the window.
- Data are the monthly archives as published; gaps are listed, not filled.
"""
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import engine as e
from fetch import COINS

OUT = Path(__file__).with_name("score_2026.txt")
if OUT.exists():
    raise SystemExit("2026 has already been scored")
lines = []


def say(*a):
    lines.append(" ".join(map(str, a)))
    print(lines[-1])


ms = lambda y, m=1, d=1: int(datetime(y, m, d, tzinfo=timezone.utc).timestamp() * 1000)
END = ms(2026, 12)
a = (ms(2026) - e.START) // e.HOUR
d = e.load(sys.argv[1], COINS, END)
T = len(d["c"]) - a
trend = e.bitcoin_trend(d, 0)
book = [e.trades(d, k, e.signals(d, k, trend)) for k in range(len(COINS))]

# The years already matched must come out the same.
frozen = {(r["coin"], int(datetime.fromisoformat(r["decided_at"]).timestamp() * 1000))
          for r in csv.DictReader(open("strategy_lab/frozen_trades.csv"))}
old = {(COINS[k], e.START + (j + 1) * e.HOUR) for k, ts in enumerate(book) for j, *_ in ts if j < a - 1}
assert {t for t in frozen if t[1] < ms(2026)} == {t for t in old if t[1] < ms(2026)}, "earlier years moved"

live = d["real"] & (d["v"] > 0)
for k, coin in enumerate(COINS):
    gone = int((~live[a:, k]).sum())
    if gone:
        i = np.flatnonzero(live[:, k])
        say(f"data: {coin} has {gone} hours without trading in the window; last traded hour",
            np.datetime64(e.START + int(i[-1]) * e.HOUR, "ms"))

nxt = np.vstack([d["o"][1:], d["c"][-1:]])
move = np.nan_to_num(nxt / d["o"] - 1)
carry = move - d["f"][1:]
res = {}
for name, delay, slip in (("base", 1, .0003), ("stress", 2, .0005)):
    w = e.book_weights(d, book, delay)
    r = res[name] = e.hourly(d, w, slip)[a:]
    say(f"{name}: $10,000 -> ${10000 * (1 + e.total(r)):,.0f} ({e.total(r):+.2%}), worst drop {e.drawdown(r):.2%}")
    for side in (1, -1):
        part = np.where(np.sign(w) == side, w, 0)
        turn = np.abs(np.diff(np.vstack([np.zeros((1, w.shape[1])), part]), axis=0)).sum(1)
        alone = ((part * carry).sum(1) - turn * (e.FEE + slip))[a:]
        ts = [t for b in book for t in b if t[0] >= a and t[2] == side]
        say(f"  {'long' if side == 1 else 'short'}: {e.total(alone):+.2%}, trades {len(ts)}")
inside = [t for b in book for t in b if t[0] >= a]
say("trades decided", len(inside), "| carried in", sum(t[0] < a <= t[1] for b in book for t in b),
    "| still open at the end", sum(t[1] >= a + T - 1 for t in inside))
r = res["base"]
month = np.array([datetime.fromtimestamp((ms(2026) + i * e.HOUR) / 1000, timezone.utc).month for i in range(T)])
say("base by month", *(f"{m}:{e.total(r[month == m]):+.1%}" for m in range(1, 12)))

w = e.book_weights(d, book, 1)[a:]
say(f"average exposure {np.abs(w).sum(1).mean():.1%}")
used = np.flatnonzero(np.abs(w).sum(0))
turn = np.abs(w - np.roll(w, 1, 0)).sum(1) * (e.FEE + .0003)
ww, cc = w[:, used], carry[a:][:, used]
slid = np.array([e.total((np.roll(ww, s, 0) * cc).sum(1) - np.roll(turn, s)) for s in range(1, T)])
p = (1 + (slid >= e.total(r)).sum()) / T
say(f"slide test p = {p:.4f} over {T - 1} slides; median slide {np.median(slid):+.2%}")

btc = {"with funding": carry[a:, 0], "price only": move[a:, 0]}
for name, x in btc.items():
    say(f"bitcoin {name}: ${10000 * (1 + e.total(x)):,.0f} ({e.total(x):+.2%}), worst drop {e.drawdown(x):.2%}")
rate = np.mean([3.62] * 6 + [3.73, 3.72, 3.94, 4.05, 4.12]) / 100
bills = rate / (1 - rate * 91 / 360) * 334 / 360
say(f"treasury bills: ${10000 * (1 + bills):,.0f} ({bills:+.2%})")

ratio = lambda x: e.total(x) / -e.drawdown(x)
checks = {"net profit in base and stress": e.total(res["base"]) > 0 and e.total(res["stress"]) > 0,
          "more than Treasury bills": e.total(r) > bills,
          "more return per unit of worst drop than bitcoin": ratio(r) > max(map(ratio, btc.values())),
          "at least 30 trades": len(inside) >= 30,
          "slide test below 5%": p < .05}
for k, ok in checks.items():
    say("PASS" if ok else "FAIL", k)
say("VERDICT:", "PASS" if all(checks.values()) else "FAIL")
OUT.write_text("\n".join(lines) + "\n")
