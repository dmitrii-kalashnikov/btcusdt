"""Two checks after the rolling search: does the engine match the independent 2026 score, and did New York hours hold up in 2026?

Usage: python strategy_lab/rolling_check.py KLINE_DIR
The New York lead (wave 3, bitcoin trend, 1:2) was written down in commit 76c965a, before 2026 was opened for it.
"""
import os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rolling as ro
import signal_scan as ss


def main():
    ro.HOURS["wave 3"] = 720                                              # the frozen version's own time limit
    ro.prepare(sys.argv[1])
    year, R, P = ro.IDX.year.to_numpy(), ro.R, ro.P
    ro.CUM = np.vstack([np.zeros(R.shape[1]), np.cumsum(R.astype(float), axis=0)])
    for filt in ("none", "New York hours"):
        tr = ro.version_trades(ro.GRID.index(("wave 3", "bitcoin trend", filt, 2.0)))
        for label, price in (("no drift cost", P * 0), ("with drift cost", P)):
            ro.P = price
            for case in ("base", "stress"):
                x = ro.returns(ro.weights(tr), **ss.CASES[case])[0]
                e = np.concatenate([[1], np.cumprod(1 + x[year == 2026])])
                print(f"wave 3, {filt:15s} {label:15s} {case:6s}", {y: round(float(np.prod(1 + x[year == y]) - 1), 4) for y in range(2021, 2027)},
                      "2026 drop", round(float((e / np.maximum.accumulate(e) - 1).min()), 4))
        _, H, cost = ro.returns(ro.weights(tr), **ss.CASES["base"])
        on = np.flatnonzero(year == 2026)
        h, r, n = H[on], R[on], len(on)
        real = float((h * r).sum(dtype=float))
        slid = np.array([(h[:n - k] * r[k:]).sum(dtype=float) + (h[n - k:] * r[:k]).sum(dtype=float) for k in range(168, n - 168, 8)])
        whole = np.cumprod(1 + ro.returns(ro.weights(tr), **ss.CASES["base"])[0])
        print("  2021-2026: $10,000 became", round(10000 * whole[-1]), "| same 2026 positions slid in time earn as much:", round(float((slid >= real).mean()), 3))
        print("  trades decided in 2026:", sum(year[t[0]] == 2026 for t in tr))
    ro.P = P
    rows = []
    for j, c in enumerate(ro.COINS):
        for name in ro.PATTERNS:
            for t, side, stop, trend, fl, exits, _ in ro.SIG[c][name]:
                if trend[0]:
                    rows.append((name in ro.FAST, t // 24, year[t], fl[-1], ro.net_of(j, t, side, exits[0]) / stop))
    d = pd.DataFrame(rows, columns=["fast", "day", "year", "ny", "r"])
    for (fast, y), g in d.groupby(["fast", "year"]):
        g = g[g.day.isin(g.day[g.ny])]                                    # the same days in and out of New York hours
        a, b = (g[g.ny == k].groupby("day").r.agg(["sum", "size"]) for k in (True, False))
        gap = (g.r[g.ny].mean() - g.r[~g.ny].mean())
        days, rng = g.day.unique(), np.random.default_rng(7)
        z = a.join(b, rsuffix="_o", how="outer").reindex(days).fillna(0).to_numpy()
        s = np.array([z[rng.integers(0, len(z), len(z))].sum(axis=0) for _ in range(1000)])
        boot = s[:, 0] / s[:, 1] - s[:, 2] / s[:, 3]
        print("1h" if fast else "4h", y, "New York", round(g.r[g.ny].mean(), 3), "other hours, same days", round(g.r[~g.ny].mean(), 3),
              "gap", round(gap, 3), "90% range", np.quantile(boot, [.05, .95]).round(3).tolist())


if __name__ == "__main__":
    main()
