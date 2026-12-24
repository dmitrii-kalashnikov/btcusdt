"""Classic Turtle Trading rules on crypto perpetuals, with and without a strict signal filter.

Usage: python strategy_lab/turtle_rules.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-turtle-v1) before scoring.

Channels and N use completed days. Breakouts, adds and stops are read on hourly closes and filled
at the next hourly open, so a gap through a stop costs what it would really cost.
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
from elliott import MIN_ADX, MIN_VOLUME, indicators

RISK, ADD, STOP = 0.01, 0.5, 2.0       # one unit moves equity 1% per N; add every N/2; stop at 2N
PER_COIN, PER_SIDE = 4, 6              # unit limits; 6 is the classic limit for closely related markets
MAX_GROSS = 1.0                        # no leverage
SYSTEMS = {"T1 20-day": (20, 10, True), "T2 55-day": (55, 20, False)}    # entry, exit, skip after a winner
VARIANTS = [f"{s}{f}" for s in SYSTEMS for f in ("", ", strong only")]
MAX_P = (0.05 / 50) ** 0.5
SPANS = {"select": ("2021", "2023"), "check": ("2024", "2025")}


def coin_inputs(k):
    """Everything per hour, from days completed before that hour's day."""
    d = p.bars(k, "1D")
    pc = d.c.shift()
    tr = pd.concat([d.h - d.l, (d.h - pc).abs(), (d.l - pc).abs()], axis=1).max(axis=1)
    out = {"n": tr.ewm(alpha=1 / 20, adjust=False, min_periods=20).mean()}
    for w in (10, 20, 55):
        out[f"hi{w}"], out[f"lo{w}"] = d.h.rolling(w).max(), d.l.rolling(w).min()
    out["strong"] = pd.Series(indicators(d)[2].astype(float), d.index)
    day = k.index.floor("1D")
    f = pd.DataFrame(out).shift().reindex(day).set_axis(k.index)
    return f.assign(o=k.o, c=k.c, live=(k.v.rolling(24, min_periods=1).sum() > 0).astype(float))


def panel(data_dir, coins):
    got, fund = {}, {}
    for c in coins:
        k, f = p.load(data_dir, c + "USDT", fill_gaps=True)
        got[c], fund[c] = coin_inputs(k), f.groupby(level=0).sum()
    idx = got[coins[0]].index
    M = {name: np.column_stack([got[c][name].reindex(idx).to_numpy() for c in coins]) for name in got[coins[0]]}
    for name in ("o", "c"):
        M[name] = pd.DataFrame(M[name]).ffill().to_numpy()
    M["live"] = np.nan_to_num(M["live"]) > 0
    M["f"] = np.column_stack([fund[c].reindex(idx).fillna(0.0).to_numpy() for c in coins])
    return idx, M


def simulate(M, system, strong_only, slip, delay):
    entry_w, exit_w, skip_winner = SYSTEMS[system]
    o, c, n, live, f = (M[x] for x in ("o", "c", "n", "live", "f"))
    T, C = c.shape
    hi, lo, xhi, xlo = M[f"hi{entry_w}"], M[f"lo{entry_w}"], M[f"hi{exit_w}"], M[f"lo{exit_w}"]
    zero = lambda: np.zeros(C)
    side, units, last, size, stopn, want = (zero() for _ in range(6))      # decided state
    s_side, s_entry, s_n, won = (zero() for _ in range(4))                 # every breakout, taken or not
    q, pnl, plan = zero(), zero(), [zero() for _ in range(delay + 1)]      # what is really held
    eq, value, weight, trades = np.empty(T), 1.0, np.zeros((T, C)), []
    rate = ss.FEE + slip
    for t in range(T):
        if t:
            gain = q * (o[t] - o[t - 1]) - q * o[t] * f[t]
            gain[np.isnan(gain)] = 0.0
            value += gain.sum()
            pnl += gain
        new = plan.pop(0)
        cost = np.abs(new - q) * np.nan_to_num(o[t]) * rate
        value -= cost.sum()
        pnl -= cost
        done = (q != 0) & (new == 0)
        trades += [(t, pnl[j] / value) for j in np.flatnonzero(done)]
        pnl[(new == 0)] = 0.0
        q = new
        eq[t], weight[t] = value, q * np.nan_to_num(o[t]) / value
        x, ok = c[t], live[t] & np.isfinite(n[t]) & np.isfinite(hi[t])
        # exits
        out = (side != 0) & (~live[t] | (side * (x - last) <= -STOP * stopn)
                             | np.where(side > 0, x < xlo[t], x > xhi[t]))
        side[out] = units[out] = want[out] = 0.0
        if t and value > 0:
            crossed = lambda up, dn: np.where(ok & (x > up[t]) & (c[t - 1] <= up[t]), 1.0,
                                              np.where(ok & (x < dn[t]) & (c[t - 1] >= dn[t]), -1.0, 0.0))
            brk = crossed(hi, lo)
            allowed = brk * (won == 0) if skip_winner else brk
            if skip_winner:                                     # 55-day breakouts are always taken
                far = crossed(M["hi55"], M["lo55"])
                allowed = np.where(far != 0, far, allowed)
                gone = (s_side != 0) & ((s_side * (x - s_entry) <= -STOP * s_n)
                                        | np.where(s_side > 0, x < xlo[t], x > xhi[t]))
                won[gone] = (s_side * (x - s_entry) > 0)[gone]
                s_side[gone] = 0.0
                fresh = (s_side == 0) & (brk != 0)
                s_side[fresh], s_entry[fresh], s_n[fresh] = brk[fresh], x[fresh], n[t][fresh]
            if strong_only:
                allowed = allowed * (M["strong"][t] > 0)
            def room(j, s, notional):
                return (units[j] < PER_COIN and units[side == s].sum() < PER_SIDE
                        and np.abs(want * np.nan_to_num(x)).sum() + notional <= MAX_GROSS * value)
            adds = np.flatnonzero((side != 0) & ok & ~out & (side * (x - last) >= ADD * stopn))
            for j in adds:
                if room(j, side[j], size[j] * x[j]):
                    units[j] += 1
                    want[j] += side[j] * size[j]
                    last[j] = x[j]
            starts = np.flatnonzero((side == 0) & ~out & (allowed != 0))
            reach = np.abs(x - np.where(allowed > 0, hi[t], lo[t])) / n[t]
            for j in sorted(starts, key=lambda j: -reach[j]):   # strongest breakout first
                z = RISK * value / n[t][j]
                if room(j, allowed[j], z * x[j]):
                    side[j], units[j], size[j], stopn[j], last[j] = allowed[j], 1, z, n[t][j], x[j]
                    want[j] = side[j] * z
        plan.append(want.copy())
    return eq, weight, trades


def one(args):
    data_dir, coins, name = args
    idx, M = panel(data_dir, coins)
    held = np.vstack([M["o"][1:] / M["o"][:-1] - 1 - M["f"][1:], np.zeros(len(coins))])
    held, btc = pd.DataFrame(np.nan_to_num(held), idx), pd.Series(M["o"][:, coins.index("BTC")], idx)
    rows = []
    for case, kw in ss.CASES.items():
        eq, w, tr = simulate(M, name.split(",")[0], "strong" in name, **kw)
        eq, w = pd.Series(eq, idx), pd.DataFrame(w, idx)
        for label, (a, z) in SPANS.items():
            e, b = eq.loc[a:z], btc.loc[a:z]
            tot, years = e.iloc[-1] / e.iloc[0], len(e) / p.H_YEAR
            x = np.array([g for t, g in tr if a <= str(idx[t].year) <= z])
            yrs = [y for y in CASH if int(a) <= y <= int(z)]
            rows.append({"variant": name, "case": case, "group": f"{len(coins)} coins", "period": label,
                         "trades": len(x), "win_rate": (x > 0).mean() if len(x) else np.nan,
                         "net_per_trade_of_equity": x.mean() if len(x) else np.nan,
                         "net_total": tot - 1, "net_per_year": tot ** (1 / years) - 1,
                         "max_drawdown": (e / e.cummax() - 1).min(),
                         "cash_per_year": np.prod([1 + CASH[y] / 100 for y in yrs]) ** (1 / len(yrs)) - 1,
                         "btc_return_per_drop": ((b.iloc[-1] / b.iloc[0]) ** (1 / years) - 1) / -(b / b.cummax() - 1).min(),
                         "avg_gross": w.loc[a:z].abs().sum(axis=1).mean(),
                         "timing_p": timing_p(w.loc[a:z], held.loc[a:z])})
    return rows


def main():
    data_dir, out = sys.argv[1:3]
    jobs = [(data_dir, cs, v) for cs in (COINS, ss.COINS) for v in VARIANTS]
    with ProcessPoolExecutor(4) as ex:
        df = pd.DataFrame([r for rows in ex.map(one, jobs) for r in rows])
    df.round(5).to_csv(os.path.join(out, "turtle_results.csv"), index=False)
    print(df.round(4).to_string(index=False))
    for name in VARIANTS:
        d = df[(df.variant == name) & (df.group == f"{len(COINS)} coins")]
        checks = {"net profit": (d.net_total > 0).all(), "beats cash": (d.net_per_year > d.cash_per_year).all(),
                  "better than BTC for its drop": (d.net_per_year / -d.max_drawdown > d.btc_return_per_drop).all(),
                  "trades": (d.trades >= 100).all(), "timing": (d.timing_p < MAX_P).all()}
        print(name, "PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()})
    print(f"timing p needed {MAX_P:.4f}")


if __name__ == "__main__":
    main()
