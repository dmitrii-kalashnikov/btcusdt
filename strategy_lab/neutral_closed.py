"""The one test of the frozen market-neutral picks on the closed coins. Rules in NEUTRAL_METHOD.md, picks in neutral_picks.csv.

Usage: python strategy_lab/neutral_closed.py OPEN_PANEL_DIR CLOSED_PANEL_DIR OUT_DIR [count]
"count" shows only how many coins the picks hold, without any return.
"""
import os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import neutral as nt

HERE = os.path.dirname(os.path.abspath(__file__))


def load(folder):
    f = np.load(os.path.join(folder, "panel.npz"), allow_pickle=False)
    p = {k: f[k] for k in f.files}
    p["days"] = pd.DatetimeIndex(p["days"], tz="UTC")
    return p


def frozen():
    """The picks of every half-year as neutral.position() expects them."""
    t, out = pd.read_csv(os.path.join(HERE, "neutral_picks.csv")), []
    for f in nt.FOLDS:
        out.append([(r.profit_when_chosen, nt.CELLS.index((r.signal, r.lookback_days, r.hold_days, nt.LISTS.index(r.coins))), 1 if r.buys == "high" else -1,
                     nt.WAYS.index(r.picks), nt.STATES.index(r.market)) for r in t[t.scored_from == f.strftime("%Y-%m")].itertuples()])
    return out


def prepare(p, least):
    nt.P, nt.STATE, nt.MIN_COINS = p, nt.states(p), least
    at = [int(p["days"].searchsorted(f)) for f in nt.FOLDS] + [len(p["days"])]
    nt.NEXT = list(zip(at, at[1:]))
    return at[0]


def main():
    open_dir, closed_dir, out = sys.argv[1:4]
    picks, series, rows = frozen(), {}, []
    for name, folder, least in (("open", open_dir, 20), ("closed", closed_dir, 10)):
        p = load(folder)
        s = prepare(p, least)
        day = p["days"][s:]
        if "count" in sys.argv[4:]:
            for f, ((a, b), chosen) in enumerate(zip(nt.NEXT, picks)):
                for _, i, d, v, q in chosen:
                    w = nt.weights(nt.CELLS[i], v, d < 0, p)[a:b, 1:][nt.STATE[q][a:b]]
                    held = np.abs(w).sum(axis=1)
                    print(name, nt.FOLDS[f].strftime("%Y-%m"), nt.CELLS[i], "days with a position", round((held > 0).mean(), 2), "coins held", np.median((w != 0).sum(axis=1)), "exposure", round(held.mean(), 2))
            continue
        for case in ("base", "stress", "maker"):
            net, W = nt.position(picks, case)
            net, W = net[s:], W[s:]
            week = np.add.reduceat(net, np.arange(0, len(net), 7))
            series[name, case] = pd.Series(net, day)
            rows.append({"coins": name, "case": case, "net": nt.grow(net), "worst_drop": nt.drop(net), **{str(y): nt.grow(net[day.year == y]) for y in range(2023, 2027)},
                         "weekly_t": float(nt.t_weekly(week)), "average_exposure": float(np.abs(W).sum(axis=1).mean())})
    if not rows:
        return
    r = pd.DataFrame(rows)
    r.round(4).to_csv(os.path.join(out, "neutral_closed_results.csv"), index=False)
    pd.DataFrame({f"{a}_{b}": x for (a, b), x in series.items()}).round(6).to_csv(os.path.join(out, "neutral_closed_daily.csv"), index_label="day")
    print(r.round(3).to_string(index=False))
    a, b = (series[k, "base"].groupby(np.arange(len(series[k, "base"])) // 7).sum() for k in ("open", "closed"))
    print("weekly correlation of open and closed coins", round(a.corr(b), 2))
    c = r[r.coins == "closed"]
    print("PASS" if (c.net[:2] > 0).all() and (c.weekly_t.iloc[0] >= nt.PASS_T) else "FAIL")


if __name__ == "__main__":
    main()
