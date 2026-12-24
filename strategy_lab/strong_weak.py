"""Buy the strongest coins and short the weakest, rebalanced weekly.

Usage: python strategy_lab/strong_weak.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-strongweak-v1) before scoring.
"""
import os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
from coin_compare import COINS
from carry_test import CASH

FEE, PICK = 0.00055, 8                       # 8 of 32 coins on each side
CASES = {"base": dict(slip=0.0005, delay=0), "stress": dict(slip=0.0010, delay=1)}
VARIANTS = ["S1 7-day return", "S2 28-day return", "S3 28-day return / volatility"]
MAX_P = (0.05 / (38 + len(VARIANTS))) ** 0.5
SPANS = {"select": ("2021", "2023"), "check": ("2024", "2025")}
WEEK = 7 * 24


def panel(data_dir):
    def one(c):
        k, f = p.load(data_dir, c + "USDT", fill_gaps=True)
        return c, k.o, k.v, f.groupby(level=0).sum()
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(one, COINS))
    o, v, f = (pd.DataFrame({g[0]: g[i] for g in got}) for i in (1, 2, 3))
    return o, v.reindex(o.index), f.reindex(o.index).fillna(0.0)


def scores(o, v, name):
    """Known at open[t]: uses opens up to t and volume of closed bars only. NaN = not tradable."""
    n = WEEK if "7-day" in name else 4 * WEEK
    s = o / o.shift(n) - 1
    if "volatility" in name:
        s = s / np.log(o).diff().rolling(n).std()
    return s.where(v.shift().rolling(WEEK).min().notna() & (v.shift().rolling(24).sum() > 0))


def weights(row, order=None):
    """+0.5 of capital across the strongest PICK coins, -0.5 across the weakest."""
    w = np.zeros(len(row))
    ok = np.flatnonzero(np.isfinite(row))
    if len(ok) < 2 * PICK:
        return w
    rank = ok[np.argsort(row[ok], kind="stable")] if order is None else order.permutation(ok)
    w[rank[-PICK:]], w[rank[:PICK]] = 0.5 / PICK, -0.5 / PICK
    return w


def simulate(o, f, sc, slip, delay):
    P = o.ffill().to_numpy()                 # a delisted coin is closed at its last price
    F, S = f.to_numpy(), sc.to_numpy()
    start = np.flatnonzero((o.index.weekday == 0) & (o.index.hour == 0))
    start = start[start >= 4 * WEEK + 24]    # same first trade for every version
    eq, val = np.ones(len(P)), 1.0
    held, gross_week, cost_total, fund_total = np.zeros(P.shape[1]), [], 0.0, 0.0
    for i, t in enumerate(start):
        a = t + delay
        b = start[i + 1] + delay if i + 1 < len(start) else len(P) - 1
        w = weights(S[t])
        cost = np.abs(w - held).sum() * (FEE + slip)
        rel = P[a:b + 1] / P[a]
        rel = np.nan_to_num(rel, nan=1.0)
        fund = np.cumsum(np.vstack([np.zeros(len(w)), rel[1:] * F[a + 1:b + 1]]), axis=0)
        path = 1 - cost + (rel - 1) @ w - fund @ w
        eq[a:b + 1] = val * path
        gross_week.append((a, (rel[-1] - 1) - fund[-1]))
        cost_total += cost
        fund_total -= fund[-1] @ w
        val *= path[-1]
        held = w * rel[-1] / path[-1]
    return pd.Series(eq, o.index), gross_week, cost_total, fund_total


def random_p(sc, weeks, index, span, delay, draws=1000):
    """Chance that randomly picked coins, same weeks and sizes, earn as much before trading costs."""
    rng = np.random.default_rng(7)
    S = sc.to_numpy()
    lo, hi = index.get_slice_bound(span[0], "left"), index.get_slice_bound(span[1], "right")
    real, rand = 0.0, np.zeros(draws)
    for a, r in weeks:
        if lo <= a < hi:
            row = S[a - delay]
            real += r @ weights(row)
            rand += [r @ weights(row, rng) for _ in range(draws)]
    return float((rand >= real - 1e-12).mean())


def main():
    data_dir, out = sys.argv[1:3]
    o, v, f = panel(data_dir)
    last = o.apply(lambda c: c.last_valid_index())
    print("coins ending early:", last[last < o.index[-24]].dt.date.to_dict())
    btc = (o.BTC / o.BTC.iloc[0])
    rows, yearly = [], {}
    for name in VARIANTS:
        sc = scores(o, v, name)
        for case, kw in CASES.items():
            eq, weeks, cost, fund = simulate(o, f, sc, **kw)
            ends = eq.groupby(eq.index.year).last()
            yearly[name, case] = ends / ends.shift(fill_value=1.0) - 1
            for label, (a, b) in SPANS.items():
                rec = {"variant": name, "case": case, "period": label}
                for tag, curve in (("", eq), ("btc_", btc)):
                    e = curve.loc[a:b]
                    tot, years = e.iloc[-1] / e.iloc[0], len(e) / p.H_YEAR
                    rec[tag + "net_total"] = tot - 1
                    rec[tag + "net_per_year"] = tot ** (1 / years) - 1
                    rec[tag + "max_drawdown"] = (e / e.cummax() - 1).min()
                yrs = [y for y in CASH if int(a) <= y <= int(b)]
                rec["cash_per_year"] = np.prod([1 + CASH[y] / 100 for y in yrs]) ** (1 / len(yrs)) - 1
                rec["random_p"] = random_p(sc, weeks, o.index, (a, b), kw["delay"])
                rows.append({**rec, "trading_cost_total": cost, "funding_total": fund})
    df = pd.DataFrame(rows)
    df.round(5).to_csv(os.path.join(out, "strong_weak_results.csv"), index=False)
    yr = pd.DataFrame(yearly).T
    yr.round(5).to_csv(os.path.join(out, "strong_weak_yearly.csv"), index_label=["variant", "case"])
    print(df.round(4).to_string(index=False))
    print((yr * 100).round(1).to_string())
    print(f"random p needed in each period: {MAX_P:.4f}")
    for name in VARIANTS:
        d = df[df.variant == name]
        checks = {"net profit": (d.net_total > 0).all(), "beats cash": (d.net_per_year > d.cash_per_year).all(),
                  "better than BTC for its drop": (d.net_per_year / -d.max_drawdown
                                                    > d.btc_net_per_year / -d.btc_max_drawdown).all(),
                  "not luck": (d.random_p < MAX_P).all()}
        print(name, "PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()})


if __name__ == "__main__":
    main()
