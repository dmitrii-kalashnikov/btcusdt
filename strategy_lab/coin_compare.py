"""Compare coins on how well the same untuned patterns work, net of costs.

Usage: python strategy_lab/coin_compare.py DATA_DIR OUT_DIR

Universe: every USDT perpetual with a full January 2021 and at least $56M average daily volume
that month (32 coins). Choosing by 2021 volume keeps later losers and delisted coins in, so
results are not flattered by picking today's winners.
Select 2021-2023, check 2024-2025, 2026 locked. Slippage is 0.05% per side for every coin.
"""
import os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p

COINS = ("BTC ETH XRP LINK LTC DOGE DOT BCH XLM ADA EOS UNI SUSHI YFI BNB TRX CRV MKR AAVE GRT "
         "SXP 1INCH ETC XTZ SOL VET IOST AVAX ZEC ATOM ALPHA XMR").split()
SLIP = 0.0005
SPANS = {"select": ("2021", "2023"), "check": ("2024", "2025")}
TREND = "above 50-bar average 1D long"


def timing_p(pos, ret):
    """Chance that the same positions, slid to a random start, earn at least as much."""
    a, b = pos.to_numpy(), ret.to_numpy()
    if not a.any():
        return np.nan
    alls = np.fft.irfft(np.fft.rfft(a, axis=0) * np.conj(np.fft.rfft(b, axis=0)), len(a), axis=0)
    alls = alls.sum(1) if alls.ndim > 1 else alls
    return float((alls >= alls[0] - 1e-12).mean())


def one(args):
    data_dir, coin = args
    k, fund = p.load(data_dir, coin + "USDT", fill_gaps=True)
    rows, keep = [], {}
    fundnext = fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    held = (k.o.shift(-1) / k.o - 1).fillna(0.0) - fundnext
    for name, (rule, tgt) in p.signals(k, fund).items():
        for case, delay in (("base", 0), ("delay1h", 1)):
            r = p.simulate(k, fund, rule, tgt, slip=SLIP, delay=delay)
            for label, span in SPANS.items():
                x = r.loc[span[0]:span[1]]
                rows.append({"coin": coin, "pattern": name, "case": case, "period": label, **p.score(r, span),
                             "timing_p": timing_p(x.pos, held.loc[x.index])})
            if name in (TREND, "buy and hold", "28-day momentum long", "breakout 20/10 4h long",
                        "RSI14 dip buy (<30, exit >50) 1D", "RSI14 dip buy (<30, exit >50) 4h") and case == "base":
                keep[name] = pd.DataFrame({"net": r.net, "pos": r.pos, "held": held})
    return rows, coin, keep


def main():
    data_dir, out = sys.argv[1:3]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, [(data_dir, c) for c in COINS]))
    df = pd.DataFrame([r for rows, _, _ in res for r in rows])
    df.round(4).to_csv(os.path.join(out, "coin_results.csv"), index=False)
    b = df[df.case == "base"]
    t = b[b.pattern == TREND].pivot(index="coin", columns="period",
        values=["net_per_year", "max_drawdown", "sharpe", "timing_p", "trades"])
    h = b[b.pattern == "buy and hold"].pivot(index="coin", columns="period", values=["net_per_year", "max_drawdown", "sharpe"])
    print("50-day rule by coin\n", t.join(h, rsuffix="_hold").sort_values(("sharpe", "check"), ascending=False).round(2).to_string())
    act = b[b.pattern != "buy and hold"]
    w = act.pivot(index=["coin", "pattern"], columns="period", values=["net_total", "sharpe"])
    both = ((w["net_total"] > 0).all(axis=1)).groupby("coin").sum()
    rank = w["sharpe"].groupby("coin").mean()
    print("\npatterns (of 18) profitable in both periods\n", both.sort_values(ascending=False).to_string())
    print("\nDoes a coin's predictability persist? Spearman of mean pattern Sharpe, select vs check:",
          round(rank.rank().corr().iloc[0, 1], 2))
    ps = act.pivot_table(index="pattern", columns="period", values="sharpe")
    share = act.assign(win=act.net_total > 0).pivot_table(index="pattern", columns="period", values="win")
    print("\nby pattern, mean over coins\n", ps.join(share, rsuffix=" share profitable").sort_values("check", ascending=False).round(2).to_string())
    print("\nequal-weight basket of all coins")
    for name in res[0][2]:
        n, q, hh = (pd.DataFrame({c: kp[name][col] for _, c, kp in res}).fillna(0.0) for col in ("net", "pos", "held"))
        for label, (a, z) in SPANS.items():
            port = pd.DataFrame({"net": n.mean(axis=1), "gross": 0.0, "pos": 1.0})
            s = p.score(port, (a, z))
            print(f"{name:32}{label:8}", {x: round(s[x], 3) for x in ("net_total", "net_per_year", "max_drawdown", "sharpe", "p_mean_le_0")},
                  "timing_p", round(timing_p(q.loc[a:z], hh.loc[a:z]), 3))


if __name__ == "__main__":
    main()
