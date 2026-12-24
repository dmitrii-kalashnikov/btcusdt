"""Repeat signal P3 (buy forced-selling flush, 72h), unchanged, on 12 coins it was not scored on.

Usage: python strategy_lab/flush_replication.py KLINE_DIR POSITION_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-flush-v1) before scoring.
"""
import os, sys
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
import signal_scan as ss
from coin_compare import timing_p

COINS = "XRP LINK LTC DOGE DOT BCH XLM ADA EOS UNI SUSHI YFI".split()
SPANS = {"select": ("2022-01-01", "2023"), "check": ("2024", "2025")}


def one(args):
    kdir, pdir, c = args
    k, fund = p.load(kdir, c + "USDT", fill_gaps=True)
    tgt = ss.signals(k, k, ss.load_position(pdir, c, k.index, premium=False))["P3 buy forced-selling flush, 72h"]
    fn = fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    sims = {case: p.simulate(k, fund, "1h", tgt, fee=ss.FEE, **kw) for case, kw in ss.CASES.items()}
    return c, (k.o.shift(-1) / k.o - 1).fillna(0.0) - fn, sims


def main():
    kdir, pdir, out = sys.argv[1:4]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, [(kdir, pdir, c) for c in COINS]))
    rows = []
    for case in ss.CASES:
        for label, (a, b) in SPANS.items():
            for c, held, sims in res:
                rows.append({"coin": c, "case": case, "period": label, **p.score(sims[case], (a, b)),
                             "timing_p": timing_p(sims[case].pos.loc[a:b], held.loc[a:b])})
            net = pd.DataFrame({c: s[case].net for c, _, s in res}).fillna(0.0)
            pos = pd.DataFrame({c: s[case].pos for c, _, s in res}).fillna(0.0)
            held = pd.DataFrame({c: h for c, h, _ in res}).fillna(0.0)
            port = pd.DataFrame({"net": net.mean(axis=1), "gross": 0.0, "pos": 1.0})
            rows.append({"coin": "BASKET", "case": case, "period": label, **p.score(port, (a, b)),
                         "timing_p": timing_p(pos.loc[a:b], held.loc[a:b])})
    df = pd.DataFrame(rows)
    df.loc[df.coin == "BASKET", ["trades", "in_market", "gross_total"]] = float("nan")
    df.round(4).to_csv(os.path.join(out, "flush_replication.csv"), index=False)
    print(df.pivot(index="coin", columns=["case", "period"], values=["net_total", "timing_p"]).round(3).to_string())
    print(df[df.coin == "BASKET"].round(3).to_string())


if __name__ == "__main__":
    main()
