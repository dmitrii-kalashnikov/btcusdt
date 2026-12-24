"""Funding carry: hold the coin, short the same amount of its perpetual, collect funding.

Usage: python strategy_lab/carry_test.py PERP_DIR SPOT_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-carry-v1) before scoring.

Returns are on all capital: coin plus USDT collateral. Idle cash earns nothing.
"""
import glob, os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p

COINS = ["BTC", "ETH", "SOL"]
PERP_FEE, SPOT_FEE = 0.00055, 0.001
MAINTENANCE = 0.02                       # collateral / notional at which the short is liquidated
CASES = {"base": dict(slip=0.0003, delay=0), "stress": dict(slip=0.0005, delay=1)}
# coin share of capital, collateral/notional band that triggers a rebalance, funding switch (annual on, off)
VARIANTS = {
    "K1 always on, 3x short": dict(share=2 / 3, low=0.20, high=0.70, switch=None),
    "K2 always on, 1x short": dict(share=1 / 2, low=0.50, high=2.00, switch=None),
    "K3 only when funding is high, 3x short": dict(share=2 / 3, low=0.20, high=0.70, switch=(0.10, 0.02)),
}
# 3-month Treasury yield, annual average, percent (FRED RIFLGFCM03NA)
CASH = {2021: 0.04, 2022: 2.09, 2023: 5.28, 2024: 5.18, 2025: 4.21}
MAX_P = (0.05 / 38) ** 0.5               # 38 variants tried in the lab so far, both periods needed
SPANS = {"select": ("2021", "2023"), "check": ("2024", "2025")}


def load_spot(d, coin, index):
    k = pd.concat([p._read(f).iloc[:, [0, 1]].set_axis(["t", "o"], axis=1)
                   for f in sorted(glob.glob(f"{d}/{coin}USDT-1h-*.zip")) if f"-{p.LOCKED}-" not in f])
    t = k.t.where(k.t < 10 ** 14, k.t // 1000)      # microseconds from 2025
    s = pd.Series(k.o.to_numpy(float), pd.to_datetime(t, unit="ms", utc=True))
    return s[~s.index.duplicated()].reindex(index)


def switch_on(fund, index, rule):
    """Known at each hour from settlements already paid: trailing 7-day mean, annualised."""
    if rule is None:
        return np.ones(len(index), bool)
    f = fund.groupby(level=0).sum()
    daily = f.rolling("7D").sum() / 7
    ann = (daily * 365).where(f.index >= f.index[0] + pd.Timedelta("7D"))
    s = pd.Series(np.nan, f.index)
    s[ann < rule[1]] = 0.0
    s[ann > rule[0]] = 1.0
    return s.ffill().fillna(0.0).reindex(index, method="ffill").fillna(0.0).to_numpy(bool)


def carry(spot, perp_open, perp_high, fund_rate, on, share, low, high, slip, delay):
    """Hour by hour. Coin and short sizes are always equal. Returns equity and totals."""
    n = len(spot)
    cash, qty, liq, rebal, paid, got = 1.0, 0.0, 0, 0, 0.0, 0.0
    eq = np.empty(n)
    want_prev = None
    for t in range(n):
        s, f = spot[t], perp_open[t]
        if t:
            cash -= qty * (f - perp_open[t - 1])
        if qty and fund_rate[t]:
            x = qty * f * fund_rate[t]
            cash += x
            got += x
        ratio = cash / (qty * f) if qty else np.inf
        want = "open" if on[t] and not qty else "close" if qty and not on[t] else \
               "rebalance" if qty and not low <= ratio <= high else None
        act, want_prev = (want_prev if delay else want), want
        if act and not (act == "open" and qty) and not (act != "open" and not qty):
            equity = cash + qty * s
            new = 0.0 if act == "close" else share * equity / s
            cost = abs(new - qty) * (s * (SPOT_FEE + slip) + f * (PERP_FEE + slip))
            cash -= (new - qty) * s + cost
            paid += cost
            rebal += act == "rebalance"
            qty = new
        if qty and cash - qty * (perp_high[t] - f) < MAINTENANCE * qty * perp_high[t]:
            liq += 1                                 # collateral lost, coin sold, start again
            cash = qty * s * (1 - SPOT_FEE - slip)
            qty = 0.0
        eq[t] = cash + qty * s
    return eq, dict(liquidations=liq, rebalances=rebal, cost=paid, funding=got)


def stats(eq, bench, span):
    e, b = eq.loc[span[0]:span[1]], bench.loc[span[0]:span[1]]
    d = e.resample("1D").last().pct_change().dropna()
    ex = (d - b.resample("1D").last().pct_change().reindex(d.index)).to_numpy()
    n, L, rng = len(ex), 20, np.random.default_rng(7)
    ix = (rng.integers(0, n, (2000, n // L + 1))[..., None] + np.arange(L)) % n
    years = len(e) / p.H_YEAR
    before = eq.loc[:e.index[0]].iloc[:-1]
    tot = e.iloc[-1] / (before.iloc[-1] if len(before) else 1.0)    # opening costs count
    return {"net_total": tot - 1, "net_per_year": tot ** (1 / years) - 1,
            "cash_per_year": (b.iloc[-1] / b.iloc[0]) ** (1 / years) - 1,
            "max_drawdown": (e / e.cummax() - 1).min(),
            "p_not_better_than_cash": (ex[ix].reshape(2000, -1)[:, :n].mean(1) <= 0).mean()}


def main():
    perp, spot_dir, out = sys.argv[1:4]
    rows, yearly = [], []
    curves, info = {}, {}
    for c in COINS:
        k, fund = p.load(perp, c + "USDT", fill_gaps=True)
        s = load_spot(spot_dir, c, k.index)
        gap = s.isna()
        s = s.fillna(k.o)                            # spot halts: value the coin at the futures price
        rate = fund.groupby(level=0).sum().reindex(k.index).fillna(0.0).to_numpy()
        for name, v in VARIANTS.items():
            on = switch_on(fund, k.index, v["switch"])
            for case, kw in CASES.items():
                eq, inf = carry(s.to_numpy(), k.o.to_numpy(), k.h.to_numpy(), rate, on,
                                v["share"], v["low"], v["high"], **kw)
                curves[name, case, c], info[name, case, c] = pd.Series(eq, k.index), {**inf, "on": on.mean()}
        print(c, "spot gaps filled:", int(gap.sum()))
    idx = curves[next(iter(curves))].index
    r = pd.Series([CASH[y] / 100 / p.H_YEAR for y in idx.year], idx)
    bench = (1 + r).cumprod()
    for name in VARIANTS:
        for case in CASES:
            group = {c: curves[name, case, c] for c in COINS}
            group["MIX"] = sum(group.values()) / len(COINS)
            for c, eq in group.items():
                for label, span in SPANS.items():
                    rows.append({"variant": name, "case": case, "coin": c, "period": label, **stats(eq, bench, span),
                                 **(info[name, case, c] if c != "MIX" else {})})
                ends = eq.groupby(eq.index.year).last()
                y = ends / ends.shift(fill_value=1.0) - 1
                yearly.append({"variant": name, "case": case, "coin": c, **y.to_dict()})
    df, yr = pd.DataFrame(rows), pd.DataFrame(yearly)
    df.round(5).to_csv(os.path.join(out, "carry_results.csv"), index=False)
    yr.round(5).to_csv(os.path.join(out, "carry_yearly.csv"), index=False)
    print(df.round(4).to_string(index=False))
    print((yr.set_index(["variant", "case", "coin"]) * 100).round(2).to_string())
    print("cash", CASH)
    for name in VARIANTS:
        m, y = df[(df.variant == name) & (df.coin == "MIX")], yr[(yr.variant == name) & (yr.coin == "MIX")]
        checks = {"beats cash": (m.net_per_year > m.cash_per_year).all(), "not luck": (m.p_not_better_than_cash < MAX_P).all(),
                  "no losing year": (y.drop(columns=["variant", "case", "coin"]) > 0).all().all(),
                  "drop < 10%": (m.max_drawdown > -.10).all(),
                  "no liquidation": sum(info[name, k, c]["liquidations"] for k in CASES for c in COINS) == 0}
        print(name, "PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()})


if __name__ == "__main__":
    main()
