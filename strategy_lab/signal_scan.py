"""Phase 2 pilot: positioning, lead-lag and order-flow signals on BTC, ETH and SOL.

Usage: python strategy_lab/signal_scan.py KLINE_DIR POSITION_DIR OUT_DIR
POSITION_DIR holds met/ (Binance daily "metrics" zips) and prem/ (premium index 1h zips).

Rules and pass mark are registered in EXPERIMENT_LEDGER.md (strategy-lab-signals-v1) before scoring.
"""
import glob, os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
from coin_compare import timing_p

COINS = ["BTC", "ETH", "SOL"]
LEADER = {"BTC": "ETH", "ETH": "BTC", "SOL": "BTC"}
FEE = 0.00055                       # the dearer of Binance (0.05%) and Bybit (0.055%) taker
CASES = {"base": dict(slip=0.0003, delay=0), "stress": dict(slip=0.0005, delay=1)}
WINDOW = 30 * 24                    # trailing hours for every z-score
SPANS = {"select": ("2021", "2023"), "check": ("2024", "2025")}
POSITION_START = "2022-01-01"       # open interest and account ratios start in December 2021


def z(x):
    r = x.rolling(WINDOW, min_periods=WINDOW * 3 // 4)
    return (x - r.mean()) / r.std()


def held_for(long, short, hours):
    """+1/-1 for `hours` after a signal; a newer signal replaces the old one."""
    s = pd.Series(np.nan, long.index)
    s[long.fillna(False)] = 1.0
    s[short.fillna(False)] = -1.0
    return s.ffill(limit=hours - 1).fillna(0.0)


def load_position(d, coin, index, premium=True):
    """Metrics known five minutes before each hourly bar closes; stale after two hours."""
    m = pd.concat([p._read(f) for f in sorted(glob.glob(f"{d}/met/{coin}USDT-metrics-*.zip"))])
    m.index = pd.to_datetime(m.create_time, utc=True) + pd.Timedelta("5min")
    m = m.sort_index()
    m = m[~m.index.duplicated()].iloc[:, 2:].astype(float).replace(0, np.nan)
    m = m.reindex(index + pd.Timedelta("1h"), method="ffill", tolerance=pd.Timedelta("2h"))
    m.index = index
    out = pd.DataFrame({"oi": m.sum_open_interest, "crowd": m.count_long_short_ratio,
                        "top": m.sum_toptrader_long_short_ratio, "prem": np.nan})
    if not premium:
        return out
    q = pd.concat([p._read(f).iloc[:, [0, 4]].set_axis(["t", "c"], axis=1)
                   for f in sorted(glob.glob(f"{d}/prem/{coin}USDT-1h-*.zip"))])
    prem = pd.Series(q.c.to_numpy(float), pd.to_datetime(q.t, unit="ms", utc=True))
    return out.assign(prem=prem.reindex(index))


def signals(k, lead, x):
    """name -> target decided at each hourly close. k, lead: price bars; x: positioning."""
    r1, r24 = np.log(k.c).diff(), np.log(k.c).diff(24)
    l1, l24 = np.log(lead.c).diff(), np.log(lead.c).diff(24)
    beta = (r1.rolling(WINDOW).cov(l1) / l1.rolling(WINDOW).var()).shift()
    zp, zoi = z(x.prem.rolling(24).mean()), z(np.log(x.oi).diff(24))
    zc, zt = z(np.log(x.crowd)), z(np.log(x.top))
    flow = lambda n: (2 * k.tb.rolling(n).sum() / k.v.rolling(n).sum().replace(0, np.nan) - 1)
    f24, f1 = z(flow(24)), z(flow(1))
    lag1, lag24 = beta * l1 - r1, beta * l24 - r24
    return {
        "P1 fade futures premium, 72h": held_for(zp < -2, zp > 2, 72),
        "P2 fade crowded build-up, 72h": held_for((zoi > 2) & (r24 < 0), (zoi > 2) & (r24 > 0), 72),
        "P3 buy forced-selling flush, 72h": held_for((zoi < -2) & (r24 < 0), zoi != zoi, 72),
        "P4 fade retail accounts, 72h": held_for(zc < -2, zc > 2, 72),
        "P5 follow top traders, 72h": held_for(zt > 2, zt < -2, 72),
        "L1 catch up with leader, 1h move, 4h": held_for((z(l1) > 3) & (lag1 > 0), (z(l1) < -3) & (lag1 < 0), 4),
        "L2 catch up with leader, 24h move, 24h": held_for((z(l24) > 1) & (lag24 > 0), (z(l24) < -1) & (lag24 < 0), 24),
        "L3 follow leader's 1h move, 4h": held_for(z(l1) > 3, z(l1) < -3, 4),
        "F1 follow 24h buying pressure, 24h": held_for(f24 > 2, f24 < -2, 24),
        "F2 fade 24h buying pressure, 24h": held_for(f24 < -2, f24 > 2, 24),
        "F3 absorbed pressure, 24h": held_for((f24 < -2) & (r24 >= 0), (f24 > 2) & (r24 <= 0), 24),
        "F4 follow 1h buying burst, 4h": held_for(f1 > 3, f1 < -3, 4),
    }


def main():
    kdir, pdir, out = sys.argv[1:4]
    data = {c: p.load(kdir, c + "USDT", fill_gaps=True) for c in COINS}
    rows, pos, held = [], {}, {}
    for c in COINS:
        k, fund = data[c]
        fn = fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
        held[c] = (k.o.shift(-1) / k.o - 1).fillna(0.0) - fn
        for name, tgt in signals(k, data[LEADER[c]][0], load_position(pdir, c, k.index)).items():
            for case, kw in CASES.items():
                r = p.simulate(k, fund, "1h", tgt, fee=FEE, **kw)
                if case == "base":
                    pos[name, c] = r.pos
                for label, (a, b) in SPANS.items():
                    a = POSITION_START if label == "select" and name[:2] in ("P2", "P3", "P4", "P5") else a
                    s = p.score(r, (a, b))
                    x = r.loc[a:b]
                    rows.append({"signal": name, "coin": c, "case": case, "period": label, "start": a, **s,
                                 "gross_bp_per_trade": 1e4 * x.gross.sum() / max(s["trades"], 1)})
    df = pd.DataFrame(rows)
    names = list(dict.fromkeys(df.signal))
    H = pd.DataFrame(held)
    summary = []
    for n in names:
        d = df[df.signal == n]
        rec = {"signal": n}
        for case in CASES:
            w = d[d.case == case].pivot(index="coin", columns="period", values="net_total")
            rec[f"coins_ok_{case}"] = int((w > 0).all(axis=1).sum())
        P = pd.DataFrame({c: pos[n, c] for c in COINS})
        for label, (a, b) in SPANS.items():
            q = d[(d.case == "base") & (d.period == label)]
            a = q.start.iloc[0]
            rec[f"timing_p_{label}"] = timing_p(P.loc[a:b], H.loc[a:b])
            rec[f"trades_{label}"] = q.trades.sum()
            rec[f"gross_bp_{label}"] = (q.gross_bp_per_trade * q.trades).sum() / max(q.trades.sum(), 1)
            rec[f"avg_net_{label}"] = q.net_total.mean()
        rec["pass"] = (min(rec["coins_ok_base"], rec["coins_ok_stress"]) >= 2
                       and max(rec["timing_p_select"], rec["timing_p_check"]) < 0.05)
        summary.append(rec)
    sm = pd.DataFrame(summary)
    df.round(4).to_csv(os.path.join(out, "signal_results.csv"), index=False)
    sm.round(4).to_csv(os.path.join(out, "signal_summary.csv"), index=False)
    print(sm.round(3).to_string(index=False))
    print(df[df.case == "base"].pivot(index="signal", columns=["coin", "period"], values="net_total").round(2).to_string())


if __name__ == "__main__":
    main()
