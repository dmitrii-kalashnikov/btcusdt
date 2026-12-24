"""One test of the order flow lead on days that no search and no test has used. Rules in EXPERIMENT_LEDGER.md, strategy-lab-flow-early-v1.

Usage: python strategy_lab/flow_early.py PRICE_DIR EARLY_DIR CLOSED_PANEL_DIR WORK_DIR OUT_DIR [count]
Part 1: every coin, September 2020 to February 2021, before the universe of the search began. Part 2: the 218 closed coins, March 2021 to December 2022.
"count" shows only how many coins are held, without any return.
"""
import collections, os, re, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import neutral as nt
import neutral_data as nd
from neutral_closed import load
from universe import MIN_AGE, NOT_COINS, volume

VERSIONS = [(("perp buying", 7, 1, 1), 0, 0), (("perp buying", 14, 1, 1), 0, 4), (("perp buying", 14, 1, 1), 0, 0), (("perp buying", 14, 7, 0), 1, 0)]  # every order flow version the search picked: cell, way of picking, market state
SPANS = {"all coins 2020-21": ("2020-09-01", "2021-03-01"), "closed coins 2021-22": ("2021-03-01", "2023-01-01")}


def early_ranks(folder):
    files = collections.defaultdict(list)
    for f in os.listdir(folder):
        m = re.match(r"(.+)USDT-1d-(\d{4}-\d\d)\.zip$", f)
        if m and m[1] not in NOT_COINS and m[2] < "2021-03":
            files[m[1]].append(os.path.join(folder, f))
    q = pd.DataFrame(dict(map(volume, sorted(files.items()))))
    first, rows = q.apply(lambda c: c.first_valid_index()), []
    for m in pd.date_range("2020-09-01", "2021-02-01", freq="MS", tz="UTC"):
        v = q[(q.index < m) & (q.index >= m - pd.DateOffset(months=1))].fillna(0).median()
        v = v[(first[v.index] <= m - pd.Timedelta(MIN_AGE)) & (v > 0)].sort_values(ascending=False)[:100]
        rows += [(m.strftime("%Y-%m"), c, i) for i, c in enumerate(v.index)]
    return pd.DataFrame(rows, columns=["month", "coin", "rank"])


def main():
    price, early, closed, work, out = sys.argv[1:6]
    if not os.path.exists(os.path.join(work, "panel.npz")):
        nd.START, nd.END = pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2021-03-01", tz="UTC")
        nd.DAYS, nd.HOURS = (pd.date_range(nd.START, nd.END, freq=f, inclusive="left") for f in ("D", "h"))
        r = early_ranks(price)
        nd.build(["BTC"] + sorted(set(r.coin) - {"BTC"}), (price, early), "", r, work)
    nt.MIN_COINS = 10
    rows, series = [], {c: [] for c in ("base", "stress")}
    for (name, (a, b)), folder in zip(SPANS.items(), (work, closed)):
        p = load(folder)
        nt.P, state = p, nt.states(p)
        a, b = (int(p["days"].searchsorted(pd.Timestamp(x, tz="UTC"))) for x in (a, b))
        W = np.zeros_like(p["ret"])
        for cell, way, market in VERSIONS:
            w = np.where(state[market][:, None], nt.weights(cell, way, 0, p), 0.0)
            w[:a], w[b:] = 0.0, 0.0
            W += w / len(VERSIONS)
            if "count" in sys.argv[6:]:
                print(name, cell, nt.STATES[market], "days with a position", round((np.abs(w[a:b, 1:]).sum(axis=1) > 0).mean(), 2), "coins held", np.median((w[a:b, 1:] != 0).sum(axis=1)))
        if "count" in sys.argv[6:]:
            continue
        for case in series:
            pnl, cost = nt.results(W, p, case)
            net = (pnl.sum(axis=1) - cost)[a:b]
            series[case].append(net)
            rows.append((name, case, net, pnl[a:b].sum()))
    if not rows:
        return
    rows += [("both", c, np.concatenate(x), np.nan) for c, x in series.items()]
    r = pd.DataFrame([{"part": n, "case": c, "net": nt.grow(x), "worst_drop": nt.drop(x), "weekly_t": float(nt.t_weekly(np.add.reduceat(x, np.arange(0, len(x), 7)))), "days": len(x)} for n, c, x, _ in rows])
    r.round(4).to_csv(os.path.join(out, "flow_early_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    t = r[r.part == "both"]
    print("PASS" if (t.net > 0).all() and t.weekly_t.iloc[0] >= nt.PASS_T else "FAIL")


if __name__ == "__main__":
    main()
