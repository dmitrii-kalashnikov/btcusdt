"""Follow-up made after seeing the session results: is wave 3 in New York hours better than a random, equally small part of its setups?

Usage: python strategy_lab/session_chance.py KLINE_DIR
Keeps random four-hour slots at the same rate as New York hours, 400 times. Scores 2021-2025 only.
"""
import multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grid as g
import rr_sweep as rr
import sessions as se

RUNS, NY = 400, se.SESSIONS.index("New York")


def result(i):
    base, stress, _, trades = g.score(i)
    year = g.IDX.year.to_numpy()
    new = year >= 2023
    b, s = base.astype(float), stress.astype(float)
    return [np.prod(1 + b) - 1, rr.drop(b), np.prod(1 + b[new]) - 1, rr.drop(b[new]), np.prod(1 + s[new]) - 1, trades.sum(), trades[2:].sum()]


def main():
    g.GRID, g.STOPS, g.REWARDS, g.FILTERS, g.coin_trades = se.GRID[:7], se.STOPS, se.REWARDS, se.FILTERS, se.coin_trades
    g.prepare(sys.argv[1])
    rows = [r for c in g.TRADES.values() for r in c["wave 3"] if r[3][0]]
    rate = np.mean([r[3][NY] for r in rows])
    rng, slots = np.random.default_rng(7), len(g.IDX) // 4 + 1
    keep = rng.random((RUNS, slots)) < rate
    for c in g.TRADES.values():
        c["wave 3"] = [(t, s, a, list(f) + [bool(f[0] and k) for k in keep[:, t // 4]], e) for t, s, a, f, e in c["wave 3"]]
    names = [f"random {n}" for n in range(RUNS)]
    g.FILTERS = se.FILTERS + names
    g.GRID = se.GRID[:7] + [("wave 3", "both", 2.0, 2.0, n) for n in names]
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        x = np.array(list(ex.map(result, range(len(g.GRID)), chunksize=10)))
    print("columns: net 2021-25, drop, net 2023-25, drop, stress 2023-25, trades, trades 2023-25; share of setups kept", round(rate, 3))
    for s, r in zip(se.SESSIONS, x):
        print(f"{s:20s}", r.round(4).tolist())
    ny, rand = x[NY], x[7:]
    print("random median", np.median(rand, axis=0).round(4).tolist())
    print("random as good as New York: net 2021-25", (rand[:, 0] >= ny[0]).mean(), "net 2023-25", (rand[:, 2] >= ny[2]).mean(),
          "return per drop 2021-25", (rand[:, 0] / -rand[:, 1] >= ny[0] / -ny[1]).mean(), "2023-25", (rand[:, 2] / -rand[:, 3] >= ny[2] / -ny[3]).mean())


if __name__ == "__main__":
    main()
