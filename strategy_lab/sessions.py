"""Trend trades split by trading session: wave 3 on 4-hour bars, and faster entries on 1-hour bars.

Usage: python strategy_lab/sessions.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-sessions-v1) before scoring. Scores 2021-2025 only.
"""
import itertools, multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grid as g
import pilot_scan as p
import rr_sweep as rr
from carry_test import CASH
from coin_compare import COINS
from elliott import indicators, setups

# NYSE full closures and 13:00 closes
CLOSED = """2021-01-01 2021-01-18 2021-02-15 2021-04-02 2021-05-31 2021-07-05 2021-09-06 2021-11-25 2021-12-24
2022-01-17 2022-02-21 2022-04-15 2022-05-30 2022-06-20 2022-07-04 2022-09-05 2022-11-24 2022-12-26
2023-01-02 2023-01-16 2023-02-20 2023-04-07 2023-05-29 2023-06-19 2023-07-04 2023-09-04 2023-11-23 2023-12-25
2024-01-01 2024-01-15 2024-02-19 2024-03-29 2024-05-27 2024-06-19 2024-07-04 2024-09-02 2024-11-28 2024-12-25
2025-01-01 2025-01-09 2025-01-20 2025-02-17 2025-04-18 2025-05-26 2025-06-19 2025-07-04 2025-09-01 2025-11-27 2025-12-25
2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25""".split()
EARLY = """2021-11-26 2022-11-25 2023-07-03 2023-11-24 2024-07-03 2024-11-29 2024-12-24
2025-07-03 2025-11-28 2025-12-24 2026-11-27 2026-12-24""".split()
SESSIONS = ["any time", "weekdays", "weekend", "Asia", "London", "New York", "London and New York"]
TRENDS = ["bitcoin trend", "coin trend"]
FAST = ["1h day breakout", "1h pullback", "1h wave 3"]
STOPS, REWARDS, FAST_HOURS = (2.0, 4.0), (2.0, 3.0), 24
FROZEN = ("wave 3", "both", 2.0, 2.0, "bitcoin trend")
FILTERS = [f"{t} | {s}" for t in TRENDS for s in SESSIONS]
GRID = [("wave 3", "both", 2.0, 2.0, f"bitcoin trend | {s}") for s in SESSIONS] + \
       list(itertools.product(FAST, ["both"], STOPS, REWARDS, FILTERS))


def in_session(times):
    """{session: bool per time}. times are UTC hours at which an order is filled in the base case."""
    ny, ldn, tyo = (times.tz_convert(z) for z in ("America/New_York", "Europe/London", "Asia/Tokyo"))
    day = np.array(ny.strftime("%Y-%m-%d"))
    shut = np.where(np.isin(day, EARLY), 13, 16)
    out = {"any time": np.ones(len(times), bool), "weekdays": np.asarray(times.dayofweek < 5)}
    out["weekend"] = ~out["weekdays"]
    out["Asia"] = np.asarray((tyo.dayofweek < 5) & (tyo.hour >= 9) & (tyo.hour < 15))
    out["London"] = np.asarray((ldn.dayofweek < 5) & (ldn.hour >= 8) & (ldn.hour <= 16))     # shuts 16:30
    out["New York"] = np.asarray((ny.dayofweek < 5) & (ny.hour >= 10) & (ny.hour < shut)) & ~np.isin(day, CLOSED)
    out["London and New York"] = out["London"] & out["New York"]
    return out


def fast_entries(k):
    """{entry: [(hourly bar, side)]}, decided at that bar's close."""
    c, r = k.c, p.rsi(k.c, 14)
    hi, lo = k.h.rolling(24).max().shift(), k.l.rolling(24).min().shift()
    up = {FAST[0]: (c > hi) & (c.shift() <= hi.shift()), FAST[1]: (r > 40) & (r.shift() <= 40)}
    dn = {FAST[0]: (c < lo) & (c.shift() >= lo.shift()), FAST[1]: (r < 60) & (r.shift() >= 60)}
    out = {n: sorted([(i, 1) for i in np.flatnonzero(up[n])] + [(i, -1) for i in np.flatnonzero(dn[n])]) for n in up}
    out[FAST[2]] = [(s[0], s[1]) for s in setups(k, 3, with_trend=False)]
    return out


def coin_trades(k, btc_gap):
    """Same rows as grid.coin_trades. Trends come from the last completed 4-hour bar."""
    b, c = p.bars(k, "4h"), k.c.to_numpy()
    done = lambda s: s.set_axis(s.index + pd.Timedelta("3h")).reindex(k.index, method="ffill").to_numpy()
    trend = [done(btc_gap), done(b.c - b.c.rolling(300).mean())]
    sess = in_session(k.index + pd.Timedelta("1h"))
    sess = [sess[s] for s in SESSIONS]
    atr4, atr1 = indicators(b)[0], indicators(k)[0]
    at = k.index.get_indexer(b.index + pd.Timedelta("3h"))
    jobs = {"wave 3": ([(at[s[0]], s[1], atr4[s[0]]) for s in setups(b, 3, with_trend=False) if s[0] >= 330 and at[s[0]] >= 0], g.MAX_HOURS)}
    for n, found in fast_entries(k).items():
        jobs[n] = ([(i, side, atr1[i]) for i, side in found if i >= 330 * 4], FAST_HOURS)
    out = {}
    for name, (found, hours) in jobs.items():
        rows = []
        for t, side, atr in found:
            if not atr > 0:
                continue
            end = min(t + hours, len(c))
            move, exits = side * (c[t:end] / c[t] - 1), []
            for s in STOPS:
                cut = s * atr / c[t]
                for m in REWARDS:
                    hit = np.flatnonzero((move <= -cut) | (move >= m * cut))
                    exits.append(t + hit[0] if len(hit) else end)
            flags = [side * tr[t] > 0 and bool(q[t]) for tr in trend for q in sess]
            rows.append((t, side, atr / c[t], flags, exits))
        out[name] = rows
    return out


def run(data_dir, grid, stops, rewards, filters, builder):
    g.GRID, g.STOPS, g.REWARDS, g.FILTERS, g.coin_trades = grid, stops, rewards, filters, builder
    g.prepare(data_dir)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        res = list(ex.map(g.score, range(len(grid)), chunksize=10))
    year = g.IDX.year.to_numpy()
    y = lambda x: [np.log1p(x[year == n].astype(float)).sum() for n in g.YEARS]
    rng, gap = np.random.default_rng(7), 30 * 24 // g.STEP
    shifts = rng.choice(np.arange(gap, res[0][2].shape[1] - gap), g.SHIFTS, replace=False)
    return dict(base=[r[0] for r in res], stress=[r[1] for r in res], trades=np.stack([r[3] for r in res]),
                log=np.array([y(r[0]) for r in res]), log_stress=np.array([y(r[1]) for r in res]),
                plain=np.array([[r[0][year == n].sum(dtype=float) for n in g.YEARS] for r in res]),
                slid=np.stack([r[2][:, shifts] for r in res]), year=year)


def by_session(new):
    """Average result of each frozen wave 3 trade by the session in which it was filled, before the 1x cap."""
    sess = in_session(g.IDX + pd.Timedelta("1h"))
    cum = np.vstack([np.zeros(len(COINS)), np.cumsum(g.R.astype(float), axis=0)])
    x, rows = STOPS.index(2.0) * len(REWARDS) + REWARDS.index(2.0), []
    for j, c in enumerate(COINS):
        free = 0
        for t, side, atr, flags, exits in g.TRADES[c]["wave 3"]:
            if flags[0] and t >= free:
                e, free = min(exits[x], len(g.IDX) - 1), exits[x] + 1
                net = side * (cum[e + 1, j] - cum[t + 1, j]) - 2 * (g.ss.FEE + .0003)
                rows.append({"t": t, "net": net, "in_R": net / (2 * atr), "years": "2021-2022" if g.IDX[t].year < 2023 else "2023-2025"})
    d = pd.DataFrame(rows)
    parts = []
    for s in SESSIONS:
        q = d[sess[s][d.t]].groupby("years").agg(trades=("net", "size"), net_per_trade=("net", "mean"), in_R=("in_R", "mean"), win=("net", lambda v: (v > 0).mean()))
        parts.append(q.assign(session=s).reset_index())
    return pd.concat(parts)


def main():
    data_dir, out = sys.argv[1:3]
    old_builder, old_filters = g.coin_trades, list(g.FILTERS)
    new = run(data_dir, GRID, STOPS, REWARDS, FILTERS, coin_trades)
    split = by_session(new)
    split.round(5).to_csv(os.path.join(out, "session_split.csv"), index=False)
    print(split.round(4).to_string(index=False))
    old = run(data_dir, rr.ALL, (2.0, 5.0), tuple(float(m) for m in range(1, 11)), old_filters, old_builder)
    assert np.allclose(new["base"][0], old["base"][rr.ALL.index(FROZEN)], atol=1e-7), "frozen version not reproduced"

    t = pd.DataFrame(GRID, columns=["entry", "side", "stop_atr", "reward", "filter"])
    for n, y in enumerate(g.YEARS):
        t[f"net_{y}"], t[f"trades_{y}"] = np.expm1(new["log"][:, n]), new["trades"][:, n]
    t["net_all"], t["stress_all"] = np.expm1(new["log"].sum(axis=1)), np.expm1(new["log_stress"].sum(axis=1))
    t["drop_all"] = [rr.drop(x.astype(float)) for x in new["base"]]
    t.round(4).to_csv(os.path.join(out, "session_results.csv"), index=False)
    print(t.head(len(SESSIONS)).round(3).to_string())
    fast = t.iloc[len(SESSIONS):]
    fast = fast.assign(session=fast["filter"].str.split(" \\| ").str[1])
    print("fast entries profitable:", int((fast.net_all > 0).sum()), "of", len(fast))
    print(fast.pivot_table(index="session", columns="entry", values="net_all", aggfunc="median").round(3).to_string())
    print(fast.sort_values("net_all", ascending=False).head(6).round(3).to_string())

    fresh = slice(1, None)                                     # version 0 is the frozen one, already in the old list
    both = {k: np.concatenate([old[k], new[k][fresh]]) for k in ("trades", "log", "log_stress", "plain", "slid")}
    names = rr.ALL + GRID[1:]
    runs = {"wave 3 by session (7)": (new, GRID, list(range(len(SESSIONS)))), "fast entries (168)": (new, GRID, list(range(len(SESSIONS), len(GRID)))),
            f"all session versions ({len(GRID)})": (new, GRID, list(range(len(GRID)))), f"everything so far ({len(names)})": (both, names, list(range(len(names))))}
    series = {id(new): (new["base"], new["stress"]), id(both): (old["base"] + new["base"][1:], old["stress"] + new["stress"][1:])}
    rows, picks = [], []
    for label, (d, cfgs, ids) in runs.items():
        ids = np.array(ids)
        log, tr, plain, slid = d["log"][ids], d["trades"][ids], d["plain"][ids], d["slid"][ids]
        for top in (1, 5):
            best = [g.pick(log, tr, a)[:top] for a, _ in g.FOLDS]
            x = {k: np.concatenate([np.mean([series[id(d)][i][ids[b]][new["year"] == te] for b in bs], axis=0, dtype=float)
                                    for bs, (_, te) in zip(best, g.FOLDS)]) for i, k in enumerate(("base", "stress"))}
            real = sum(plain[bs, g.YEARS.index(te)].mean() for bs, (_, te) in zip(best, g.FOLDS))
            fake = np.array([g.walk(slid[:, :, s], tr, top) for s in range(slid.shape[2])])
            rows.append({"search": label, "portfolio": f"top {top}", "net_2023_2025": np.prod(1 + x["base"]) - 1, "stress": np.prod(1 + x["stress"]) - 1,
                         "worst_drop": rr.drop(x["base"]), "shuffled_p": (fake >= real).mean(),
                         **{f"net_{te}": np.prod(1 + x["base"][new["year"][new["year"] >= 2023] == te]) - 1 for _, te in g.FOLDS}})
            for bs, (a, te) in zip(best, g.FOLDS):
                picks += [{"search": label, "portfolio": f"top {top}", "scored_on": te, "version": " / ".join(map(str, cfgs[ids[b]])),
                           "net_scored": np.expm1(log[b, g.YEARS.index(te)])} for b in bs]
    s, q = pd.DataFrame(rows), pd.DataFrame(picks)
    s.round(5).to_csv(os.path.join(out, "session_walkforward.csv"), index=False)
    q.round(4).to_csv(os.path.join(out, "session_picks.csv"), index=False)
    print(s.round(3).to_string(index=False))
    print(q[q.portfolio == "top 1"].round(3).to_string(index=False))
    a, z = s[(s.search.str.startswith("all session")) & (s.portfolio == "top 1")].iloc[0], s[s.search.str.startswith("everything") & (s.portfolio == "top 1")].iloc[0]
    n = g.YEARS.index(2023)
    f = [np.expm1(new[k][0, n:].sum()) for k in ("log", "log_stress")]
    print("frozen version", f, "->", "REPLACE" if a.net_2023_2025 > f[0] + 1e-6 and a.stress > f[1] + 1e-6 and z.shuffled_p <= 0.3685 else "KEEP")
    best = int(np.argmax(np.where(new["trades"].sum(axis=1) >= g.MIN_TRADES, new["log"].sum(axis=1), -np.inf)))
    print("most profit over 2021-2025 among session versions:", GRID[best])


if __name__ == "__main__":
    main()
