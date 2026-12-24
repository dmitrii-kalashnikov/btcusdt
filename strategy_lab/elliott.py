"""Elliott waves in the direction of the trend, with and without a strong-signal filter.

Usage: python strategy_lab/elliott.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-elliott-v1) before scoring.

Swing points come from 4-hour bars and exist only from the bar that confirmed them.
"""
import os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
import signal_scan as ss
from carry_test import CASH
from coin_compare import COINS, timing_p

SWING = 3.0                       # a swing is confirmed by a close this many ATRs from its extreme
TREND = 300                       # 4-hour bars in the trend average (50 days)
MAX_HOURS = 30 * 24
MIN_VOLUME, MIN_ADX = 1.5, 25     # strong signal: volume against its 20-bar average, and ADX(14)
VARIANTS = ["E1 wave 3", "E1 wave 3, strong only", "E2 wave 5", "E2 wave 5, strong only"]
MAX_P = (0.05 / 46) ** 0.5
SPANS = {"select": ("2021", "2023"), "check": ("2024", "2025")}


def indicators(b):
    wilder = lambda x: x.ewm(alpha=1 / 14, adjust=False).mean()
    pc = b.c.shift()
    atr = wilder(pd.concat([b.h - b.l, (b.h - pc).abs(), (b.l - pc).abs()], axis=1).max(axis=1))
    up, dn = b.h.diff(), -b.l.diff()
    pdi = wilder(up.where((up > dn) & (up > 0), 0.0)) / atr
    mdi = wilder(dn.where((dn > up) & (dn > 0), 0.0)) / atr
    adx = wilder(((pdi - mdi).abs() / (pdi + mdi)).fillna(0.0)) * 100
    strong = (b.v > MIN_VOLUME * b.v.rolling(20).mean()) & (adx > MIN_ADX)
    return atr.to_numpy(), (b.c - b.c.rolling(TREND).mean()).to_numpy(), strong.to_numpy()


def swings(h, l, c, atr):
    """[(confirmed_at, price, +1 high / -1 low)], alternating."""
    out, way, hi, lo = [], 0, 0, 0
    for i in range(1, len(c)):
        hi, lo = (i if h[i] >= h[hi] else hi), (i if l[i] <= l[lo] else lo)
        if way >= 0 and c[i] < h[hi] - SWING * atr[i]:
            out.append((i, h[hi], 1))
            way, lo = -1, hi + int(np.argmin(l[hi:i + 1]))
            hi = lo
        elif way <= 0 and c[i] > l[lo] + SWING * atr[i]:
            out.append((i, l[lo], -1))
            way, hi = 1, lo + int(np.argmax(h[lo:i + 1]))
            lo = hi
    return out


def setups(b, wave, with_trend=True):
    """[(bar, side, stop, target, strong)] decided at the close of that 4-hour bar."""
    atr, gap, strong = indicators(b)
    h, l, c = b.h.to_numpy(), b.l.to_numpy(), b.c.to_numpy()
    sw, found = swings(h, l, c, atr), []
    for side in (1, -1):                              # shorts are the same rules on mirrored prices
        n, used = 0, None
        for i in range(TREND, len(c)):
            while n < len(sw) and sw[n][0] <= i:
                n += 1
            if n < (3 if wave == 3 else 5) or sw[n - 1][2] != -side or (with_trend and side * gap[i] <= 0):
                continue
            q = [side * s[1] for s in sw[max(0, n - 5):n]]
            x = side * c[i]
            if wave == 3:
                w0, w1, w2 = q[-3:]
                ok = w2 > w0 and .382 <= (w1 - w2) / (w1 - w0) <= .786 and x > w1
                stop, goal = w2, w2 + 1.618 * (w1 - w0)
            else:
                w0, w1, w2, w3, w4 = q
                ok = (sw[n - 1][0] == i and w2 > w0 and w3 > w1 and w4 > w1 and w3 - w2 >= w1 - w0
                      and .236 <= (w3 - w4) / (w3 - w2) <= .5)
                stop, goal = w4, w4 + (w1 - w0)
            if ok and used != n:
                used = n                              # the first qualifying bar only
                if stop < x < goal:
                    found.append((i, side, side * stop, side * goal, bool(strong[i])))
    return sorted(found)


def positions(k, b, found):
    """Exit on an hourly close beyond stop or target, or after 30 days. One trade at a time."""
    c, pos = k.c.to_numpy(), np.zeros(len(k))
    at = k.index.get_indexer(b.index + pd.Timedelta("3h"))   # hourly bar that ends with the 4-hour bar
    free = 0
    for i, side, stop, goal, _ in found:
        t = at[i]
        if t < 0 or t < free:
            continue
        end = min(t + MAX_HOURS, len(c))
        seg = side * c[t:end]
        hit = np.flatnonzero((seg <= side * stop) | (seg >= side * goal))
        stop_at = t + hit[0] if len(hit) else end
        pos[t:stop_at] = side
        free = stop_at + 1
    return pd.Series(pos, k.index)


def one(args):
    kdir, c = args
    k, fund = p.load(kdir, c + "USDT", fill_gaps=True)
    b = p.bars(k, "4h")
    held = (k.o.shift(-1) / k.o - 1).fillna(0.0) - fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    sims, trades = {}, {}
    for name in VARIANTS:
        f = [s for s in setups(b, 3 if "wave 3" in name else 5) if s[4] or "strong" not in name]
        tgt = positions(k, b, f)
        for case, kw in ss.CASES.items():
            r = p.simulate(k, fund, "1h", tgt, fee=ss.FEE, **kw)
            sims[name, case] = r
            start = (r.pos != r.pos.shift(fill_value=0.0)) & (r.pos != 0)
            g = r[r.pos != 0].groupby(start.cumsum()[r.pos != 0])
            trades[name, case] = pd.DataFrame({"t": g.apply(lambda x: x.index[0]), "net": g.net.sum() - (ss.FEE + kw["slip"])}) \
                if start.any() else pd.DataFrame({"t": [], "net": []})
    return c, held, sims, trades


def main():
    kdir, out = sys.argv[1:3]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, [(kdir, c) for c in COINS]))
    idx = res[0][1].index
    held = pd.DataFrame({c: h for c, h, _, _ in res}).reindex(idx).fillna(0.0)
    btc = (1 + held.BTC).cumprod()
    rows = []
    for name in VARIANTS:
        for case in ss.CASES:
            net, pos = (pd.DataFrame({c: s[name, case][col] for c, _, s, _ in res}).reindex(idx).fillna(0.0) for col in ("net", "pos"))
            for group, cs in {"32 coins": COINS, "BTC ETH SOL": ss.COINS}.items():
                tr = pd.concat([t[name, case] for c, _, _, t in res if c in cs and len(t[name, case])])
                port = pd.DataFrame({"net": net[cs].mean(axis=1), "gross": 0.0, "pos": 1.0})
                for label, (a, z) in SPANS.items():
                    s, e = p.score(port, (a, z)), btc.loc[a:z]
                    x = tr[(tr.t >= pd.Timestamp(a, tz="UTC")) & (tr.t < pd.Timestamp(str(int(z) + 1), tz="UTC"))].net
                    yrs = [y for y in CASH if int(a) <= y <= int(z)]
                    rows.append({"variant": name, "case": case, "group": group, "period": label, "trades": len(x),
                                 "win_rate": (x > 0).mean(), "net_per_trade": x.mean(),
                                 **{m: s[m] for m in ("net_total", "net_per_year", "max_drawdown")},
                                 "cash_per_year": np.prod([1 + CASH[y] / 100 for y in yrs]) ** (1 / len(yrs)) - 1,
                                 "btc_return_per_drop": (e.iloc[-1] ** (p.H_YEAR / len(e)) / e.iloc[0] ** (p.H_YEAR / len(e)) - 1)
                                                        / -(e / e.cummax() - 1).min(),
                                 "timing_p": timing_p(pos.loc[a:z, cs], held.loc[a:z, cs])})
    df = pd.DataFrame(rows)
    df.round(5).to_csv(os.path.join(out, "elliott_results.csv"), index=False)
    print(df.sort_values(["group", "case"], kind="stable").round(4).to_string(index=False))
    for name in VARIANTS:
        d = df[(df.variant == name) & (df.group == "32 coins")]
        checks = {"net profit": (d.net_total > 0).all(), "beats cash": (d.net_per_year > d.cash_per_year).all(),
                  "better than BTC for its drop": (d.net_per_year / -d.max_drawdown > d.btc_return_per_drop).all(),
                  "trades": (d.trades >= 100).all(), "timing": (d.timing_p < MAX_P).all()}
        print(name, "PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()})
    print(f"timing p needed {MAX_P:.4f}")


if __name__ == "__main__":
    main()
