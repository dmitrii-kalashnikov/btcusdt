"""One small model over all earlier signals, trained only on the past. No tuning, no second try.

Usage: python strategy_lab/pilot_model.py KLINE_DIR POSITION_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-model-v1) before scoring.
"""
import os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
import signal_scan as ss
from carry_test import CASH
from coin_compare import timing_p
from flush_replication import COINS as WIDER

COINS = ss.COINS + WIDER
SPANS = {"select": ("2022", "2023"), "check": ("2024", "2025")}
HOLD, HURDLE = 72, 0.004                 # hours; predicted move must exceed about twice the round trip
MODEL = dict(max_iter=200, learning_rate=0.05, max_depth=3, min_samples_leaf=200, l2_regularization=1.0,
             early_stopping=False, random_state=7)
MAX_P = (0.05 / 42) ** 0.5
D = 24


def features(k, btc, fund, x):
    """One row per hourly bar, using that closed bar and earlier ones."""
    lc, r = np.log(k.c), np.log(k.c).diff()
    vol = r.rolling(28 * D).std() * D ** .5
    fs = fund.groupby(level=0).sum()
    paid = lambda n: fs.rolling(n).mean().reindex(k.index).ffill(limit=12)
    bc = np.log(btc.c)
    out = {f"ret{n}d": lc.diff(n * D) / (vol * n ** .5) for n in (1, 3, 7, 28)}
    out |= {f"ma{n}d": (lc - np.log(k.c.rolling(n * D).mean())) / vol for n in (20, 50, 200)}
    out |= {"vol": vol, "volz": ss.z(r.rolling(D).std()), "rsi": p.rsi(k.c, 14 * D),
            "volumez": ss.z(np.log(k.v.rolling(D).sum().replace(0, np.nan))),
            "flow": ss.z(2 * k.tb.rolling(D).sum() / k.v.rolling(D).sum().replace(0, np.nan) - 1),
            "oi": ss.z(np.log(x.oi).diff(D)), "crowd": ss.z(np.log(x.crowd)), "top": ss.z(np.log(x.top)),
            "fund1d": paid(3), "fund7d": paid(21),
            "btc1d": bc.diff(D), "btc7d": bc.diff(7 * D), "btcma50d": bc - np.log(btc.c.rolling(50 * D).mean())}
    return pd.DataFrame(out, k.index)


def held_return(k, fund):
    """What a long earns from open[t] to open[t+1], after funding."""
    return k.o.shift(-1) / k.o - 1 - fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)


def target(held):
    """Return over the HOLD hours that start when the signal at bar t can be filled."""
    return held[::-1].rolling(HOLD).sum()[::-1].shift(-1).clip(-.3, .3)


def predict(X, y, first="2022-01-01"):
    """X, y: MultiIndex (time, coin), daily rows. Refit each quarter on rows whose outcome is already known."""
    t = X.index.get_level_values(0)
    pred = pd.Series(np.nan, X.index)
    cuts = pd.date_range(pd.Timestamp(first, tz="UTC"), t.max(), freq="QS")
    for a, b in zip(cuts, [*cuts[1:], t.max() + pd.Timedelta("1D")]):
        train = (t + pd.Timedelta(hours=HOLD + 1) <= a) & y.notna().to_numpy()
        test = (t >= a) & (t < b)
        if test.any():
            pred[test] = HistGradientBoostingRegressor(**MODEL).fit(X[train], y[train]).predict(X[test])
    return pred


def positions(pred, index):
    """Each day's call (+1, 0, -1) is held for three days as one third of the coin's allocation."""
    call = pd.Series(np.where(pred > HURDLE, 1.0, np.where(pred < -HURDLE, -1.0, 0.0)), pred.index)
    return (call.rolling(HOLD // D, min_periods=1).sum() / (HOLD // D)).reindex(index, method="ffill").fillna(0.0)


def one(args):
    kdir, pdir, c = args
    k, fund = p.load(kdir, c + "USDT", fill_gaps=True)
    btc = p.load(kdir, "BTCUSDT", fill_gaps=True)[0].reindex(k.index)
    X = features(k, btc, fund, ss.load_position(pdir, c, k.index, premium=False))
    held = held_return(k, fund)
    daily = X.index.hour == 23
    return c, k, fund, held, X[daily & X.vol.notna()], target(held)[daily & X.vol.notna()]


def main():
    kdir, pdir, out = sys.argv[1:4]
    with ProcessPoolExecutor(4) as ex:
        res = {r[0]: r[1:] for r in ex.map(one, [(kdir, pdir, c) for c in COINS])}
    X = pd.concat({c: r[3] for c, r in res.items()}).swaplevel().sort_index()
    y = pd.concat({c: r[4] for c, r in res.items()}).swaplevel().reindex(X.index)
    pred = predict(X, y)
    idx = res["BTC"][0].index
    held = pd.DataFrame({c: res[c][2] for c in COINS}).reindex(idx).fillna(0.0)
    btc = res["BTC"][0].o
    rows, yearly = [], {}
    for case, kw in ss.CASES.items():
        sims = {c: p.simulate(res[c][0], res[c][1], "1h", positions(pred.xs(c, level=1), res[c][0].index),
                              fee=ss.FEE, **kw) for c in COINS}
        for group, cs in {"15 coins": COINS, "BTC ETH SOL": ss.COINS}.items():
            net = pd.DataFrame({c: sims[c].net for c in cs}).reindex(idx).fillna(0.0)
            pos = pd.DataFrame({c: sims[c].pos for c in cs}).reindex(idx).fillna(0.0)
            port = pd.DataFrame({"net": net.mean(axis=1), "gross": 0.0, "pos": 1.0})
            yearly[case, group] = (1 + port.net).groupby(idx.year).prod() - 1
            for label, (a, b) in SPANS.items():
                s = p.score(port, (a, b))
                e = btc.loc[a:b]
                yrs = [n for n in CASH if int(a) <= n <= int(b)]
                pp, yy = pred.loc[a:b], y.loc[a:b]
                rows.append({"case": case, "group": group, "period": label,
                             "trades": sum(p.score(sims[c], (a, b))["trades"] for c in cs),
                             **{m: s[m] for m in ("net_total", "net_per_year", "max_drawdown", "sharpe")},
                             "cash_per_year": np.prod([1 + CASH[n] / 100 for n in yrs]) ** (1 / len(yrs)) - 1,
                             "btc_return_per_drop": ((e.iloc[-1] / e.iloc[0]) ** (p.H_YEAR / len(e)) - 1)
                                                    / -(e / e.cummax() - 1).min(),
                             "avg_long": pos.loc[a:b].clip(lower=0).mean().mean(),
                             "avg_short": -pos.loc[a:b].clip(upper=0).mean().mean(),
                             "rank_corr": pp.rank().corr(yy.rank()),
                             "timing_p": timing_p(pos.loc[a:b], held.loc[a:b, cs])})
    df = pd.DataFrame(rows)
    df.round(5).to_csv(os.path.join(out, "model_results.csv"), index=False)
    yr = pd.DataFrame(yearly).T
    yr.round(5).to_csv(os.path.join(out, "model_yearly.csv"), index_label=["case", "group"])
    print(df.round(4).to_string(index=False))
    print((yr * 100).round(1).to_string())
    d = df[df.group == "15 coins"]
    checks = {"net profit": (d.net_total > 0).all(), "beats cash": (d.net_per_year > d.cash_per_year).all(),
              "better than BTC for its drop": (d.net_per_year / -d.max_drawdown > d.btc_return_per_drop).all(),
              "trades": (d.trades >= 100).all(), "timing": (d.timing_p < MAX_P).all()}
    print("PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()}, f"p needed {MAX_P:.4f}")


if __name__ == "__main__":
    main()
