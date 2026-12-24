"""Phase 3 pilot: five fixed entry filters on P3 (buy forced-selling flush, 72h), 15 coins.

Usage: python strategy_lab/flush_filters.py KLINE_DIR POSITION_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-filters-v1) before scoring.
"""
import os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
import signal_scan as ss
from coin_compare import timing_p
from flush_replication import COINS as WIDER, SPANS

COINS = ss.COINS + WIDER
VARIANTS_TRIED = 18 + 12 + 5                    # textbook patterns, new signals, these filters
MAX_P = (0.05 / VARIANTS_TRIED) ** 0.5          # needed in each period, so both together stay below 5%
MIN_TRADES = 100


def targets(k, btc, fund, x):
    """name -> target. Every filter acts at entry only and uses closed bars."""
    r = np.log(k.c).diff()
    flush = (ss.z(np.log(x.oi).diff(24)) < -2) & (np.log(k.c).diff(24) < 0)
    paid = fund.groupby(level=0).sum().rolling(3).mean().reindex(k.index).ffill(limit=12)
    filters = {
        "no filter": pd.Series(True, k.index),
        "A bitcoin above its 50-day average": btc.c > btc.c.rolling(50 * 24).mean(),
        "B coin above its 200-day average": k.c > k.c.rolling(200 * 24).mean(),
        "C unusually high volatility": ss.z(r.rolling(24).std()) > 1,
        "D volume spike": ss.z(np.log(k.v.rolling(24).sum().replace(0, np.nan))) > 2,
        "E funding zero or negative": paid <= 0,
    }
    never = pd.Series(False, k.index)
    return {n: ss.held_for(flush & f, never, 72) for n, f in filters.items()}


def one(args):
    kdir, pdir, c = args
    k, fund = p.load(kdir, c + "USDT", fill_gaps=True)
    btc = p.load(kdir, "BTCUSDT", fill_gaps=True)[0].reindex(k.index)
    x = ss.load_position(pdir, c, k.index, premium=False)
    fn = fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    sims = {(n, case): p.simulate(k, fund, "1h", t, fee=ss.FEE, **kw)
            for n, t in targets(k, btc, fund, x).items() for case, kw in ss.CASES.items()}
    return c, (k.o.shift(-1) / k.o - 1).fillna(0.0) - fn, sims


def main():
    kdir, pdir, out = sys.argv[1:4]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, [(kdir, pdir, c) for c in COINS]))
    held = pd.DataFrame({c: h for c, h, _ in res}).fillna(0.0)
    rows = []
    for n, case in res[0][2]:
        net, pos = (pd.DataFrame({c: s[n, case][col] for c, _, s in res}).fillna(0.0) for col in ("net", "pos"))
        for label, (a, b) in SPANS.items():
            for group, cs in {"15 coins": COINS, "BTC ETH SOL": ss.COINS}.items():
                port = pd.DataFrame({"net": net[cs].mean(axis=1), "gross": 0.0, "pos": 1.0})
                s = p.score(port, (a, b))
                trades = sum(p.score(r[2][n, case], (a, b))["trades"] for r in res if r[0] in cs)
                rows.append({"filter": n, "case": case, "period": label, "group": group, "trades": trades,
                             "net_per_trade": net.loc[a:b, cs].to_numpy().sum() / max(trades, 1),
                             **{key: s[key] for key in ("net_total", "net_per_year", "max_drawdown", "sharpe")},
                             "timing_p": timing_p(pos.loc[a:b, cs], held.loc[a:b, cs])})
    df = pd.DataFrame(rows)
    df.round(5).to_csv(os.path.join(out, "filter_results.csv"), index=False)
    print(f"timing p needed in each period: {MAX_P:.4f}")
    print(df.round(3).sort_values(["group", "case"]).to_string(index=False))
    main_set = df[df.group == "15 coins"].set_index(["filter", "case", "period"])
    for n in dict.fromkeys(df["filter"]):
        d, base = main_set.loc[n], main_set.loc["no filter"]
        checks = {"net profit": (d.net_total > 0).all(), "trades": (d.trades >= MIN_TRADES).all(),
                  "timing": (d.timing_p < MAX_P).all(),
                  "better per trade": (d.net_per_trade > base.net_per_trade).all(),
                  "smaller drop": (d.max_drawdown > base.max_drawdown).all()}
        print(n, "PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()})


if __name__ == "__main__":
    main()
