"""Long, short and both, with several risk-to-reward ratios and filters, chosen walk-forward.

Usage: python strategy_lab/grid.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-grid-v1) before scoring.

Settings are picked by total net profit on earlier years and scored on the next year.
"""
import itertools, multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
import signal_scan as ss
from carry_test import CASH
from coin_compare import COINS
from elliott import MAX_HOURS, indicators, setups

ENTRIES = ["wave 3", "wave 5", "20-day breakout", "55-day breakout", "RSI reversal", "squeeze breakout"]
SIDES = {"long": (1,), "short": (-1,), "both": (1, -1)}
STOPS, REWARDS = (2.0, 5.0), (1.0, 2.0, 3.0, 5.0)     # stop in 4-hour ATRs; target as a multiple of the stop
FILTERS = ["none", "coin trend", "strong signal", "high volatility", "bitcoin trend"]
GRID = list(itertools.product(ENTRIES, SIDES, STOPS, REWARDS, FILTERS))
RISK, MAX_TRADE, MAX_GROSS = 0.01, 0.25, 1.0          # equity risked per trade; caps on one trade and on all
YEARS = [2021, 2022, 2023, 2024, 2025]
FOLDS = [([2021, 2022], 2023), ([2021, 2022, 2023], 2024), ([2021, 2022, 2023, 2024], 2025)]
MIN_TRADES, TOP, SHIFTS, MAX_P = 100, 5, 2000, 0.01
STEP = 4                                               # hours per step in the shuffled-timing check
R, F4, IDX, TRADES = None, None, None, None


def entries(b):
    """{entry: [(4-hour bar, side)]}, decided at that bar's close."""
    c, up, dn = b.c, {}, {}
    cross = lambda level, s: (s * c > s * level) & (s * c.shift() <= s * level)
    for d in (20, 55):
        up[f"{d}-day breakout"] = cross(b.h.rolling(d * 6).max().shift(), 1)
        dn[f"{d}-day breakout"] = cross(b.l.rolling(d * 6).min().shift(), -1)
    r = p.rsi(c, 14)
    up["RSI reversal"], dn["RSI reversal"] = (r < 30) & (r.shift() >= 30), (r > 70) & (r.shift() <= 70)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    w = sd / mid
    tight = w.shift() < w.shift().rolling(120).quantile(.25)
    up["squeeze breakout"], dn["squeeze breakout"] = tight & cross(mid + 2 * sd, 1), tight & cross(mid - 2 * sd, -1)
    out = {n: sorted([(i, 1) for i in np.flatnonzero(up[n])] + [(i, -1) for i in np.flatnonzero(dn[n])]) for n in up}
    for n in (3, 5):
        out[f"wave {n}"] = [(s[0], s[1]) for s in setups(b, n, with_trend=False)]
    return out


def coin_trades(k, btc_gap):
    """{entry: rows of (hour decided, side, stop share, filter flags, exit hour per stop/reward)}."""
    b = p.bars(k, "4h")
    atr, gap, strong = indicators(b)
    c4, c = b.c.to_numpy(), k.c.to_numpy()
    rel = pd.Series(atr / c4, b.index)
    wild = (rel > rel.rolling(540).median()).to_numpy()
    bg = btc_gap.reindex(b.index).to_numpy()
    at = k.index.get_indexer(b.index + pd.Timedelta("3h"))
    out = {}
    for name, found in entries(b).items():
        rows = []
        for i, side in found:
            t = at[i]
            if i < 330 or t < 0:                      # the same warm-up for every version
                continue
            end = min(t + MAX_HOURS, len(c))
            move = side * (c[t:end] / c4[i] - 1)
            exits = []
            for s in STOPS:
                cut = s * atr[i] / c4[i]
                for m in REWARDS:
                    hit = np.flatnonzero((move <= -cut) | (move >= m * cut))
                    exits.append(t + hit[0] if len(hit) else end)
            flags = [True, side * gap[i] > 0, bool(strong[i]), bool(wild[i]), side * bg[i] > 0]
            rows.append((t, side, atr[i] / c4[i], flags, exits))
        out[name] = rows
    return out


def load_coin(args):
    data_dir, c = args
    k, fund = p.load(data_dir, c + "USDT", fill_gaps=True)
    kb = p.load(data_dir, "BTCUSDT", fill_gaps=True)[0]
    bb = p.bars(kb, "4h")
    held = k.o.shift(-1) / k.o - 1 - fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    return c, held, coin_trades(k, bb.c - bb.c.rolling(300).mean())


def exposure(trades, cfg, hours):
    """Decided weight per hour and coin, plus the hour of every trade taken."""
    entry, sides, stop, reward, filt = cfg
    x = STOPS.index(stop) * len(REWARDS) + REWARDS.index(reward)
    fi, W, starts = FILTERS.index(filt), np.zeros((hours, len(COINS)), np.float32), []
    for j, c in enumerate(COINS):
        free = 0
        for t, side, atr, flags, exits in trades[c][entry]:
            if side in SIDES[sides] and flags[fi] and t >= free:
                W[t:exits[x], j] = side * min(RISK / (stop * atr), MAX_TRADE)
                free = exits[x] + 1
                starts.append(t)
    gross = np.abs(W).sum(axis=1, keepdims=True)
    return W / np.maximum(gross / MAX_GROSS, 1.0), np.array(starts, int)


def net_returns(W, held, slip, delay):
    """W decided at each hourly close is held from the next open (one hour later under stress)."""
    lag = 1 + delay
    H = np.zeros_like(W)
    H[lag:] = W[:-lag]
    cost = np.abs(np.diff(H, axis=0, prepend=np.zeros((1, H.shape[1]), H.dtype))).sum(axis=1) * (ss.FEE + slip)
    return (H * held).sum(axis=1) - cost, H, cost


def score(cfg_id):
    W, starts = exposure(TRADES, GRID[cfg_id], len(IDX))
    base, H, cost = net_returns(W, R, **ss.CASES["base"])
    stress, _, _ = net_returns(W, R, **ss.CASES["stress"])
    # the same positions slid to other start times, yearly profit for each slide
    w4, c4 = H[::STEP], np.add.reduceat(cost, np.arange(0, len(cost), STEP))
    fw, fc = np.fft.rfft(w4, axis=0), np.fft.rfft(c4)
    yr4 = IDX.year[::STEP]
    slid = np.empty((len(YEARS), len(yr4)), np.float32)
    for n, y in enumerate(YEARS):
        profit = np.fft.irfft((np.conj(fw) * F4[n]).sum(axis=1), len(yr4))
        paid = np.fft.irfft(np.conj(fc) * np.fft.rfft((yr4 == y).astype(float)), len(yr4))
        slid[n] = profit - paid
    trades = np.array([(IDX.year[starts] == y).sum() for y in YEARS])
    return base.astype(np.float32), stress.astype(np.float32), slid, trades


def pick(profit, trades, train):
    """Best settings by total profit over the training years, best first."""
    n = [YEARS.index(y) for y in train]
    total = np.where(trades[:, n].sum(axis=1) >= MIN_TRADES, profit[:, n].sum(axis=1), -np.inf)
    return np.argsort(-total, kind="stable")


def walk(profit, trades, top):
    return sum(profit[pick(profit, trades, tr)[:top], YEARS.index(te)].mean() for tr, te in FOLDS)


def prepare(data_dir):
    global R, F4, IDX, TRADES
    with ProcessPoolExecutor(4) as ex:
        got = list(ex.map(load_coin, [(data_dir, c) for c in COINS]))
    IDX = got[0][1].index
    R = pd.DataFrame({c: h for c, h, _ in got}).reindex(IDX).fillna(0.0).to_numpy(np.float32)
    TRADES = {c: t for c, _, t in got}
    r4 = np.add.reduceat(R.astype(float), np.arange(0, len(R), STEP), axis=0)
    F4 = [np.fft.rfft(r4 * (IDX.year[::STEP] == y)[:, None], axis=0) for y in YEARS]


def main():
    data_dir, out = sys.argv[1:3]
    prepare(data_dir)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:      # workers inherit the data
        res = list(ex.map(score, range(len(GRID)), chunksize=20))
    base, stress = (np.stack([r[i] for r in res]) for i in (0, 1))
    slid, trades = np.stack([r[2] for r in res]), np.stack([r[3] for r in res])
    year = IDX.year.to_numpy()
    logs = {k: np.stack([np.log1p(x[:, year == y]).sum(axis=1) for y in YEARS], axis=1) for k, x in (("base", base), ("stress", stress))}
    plain = np.stack([base[:, year == y].sum(axis=1, dtype=float) for y in YEARS], axis=1)

    def total(x):
        return np.prod(1 + x) - 1

    def drop(x):
        e = np.concatenate([[1.0], np.cumprod(1 + x)])
        return (e / np.maximum.accumulate(e) - 1).min()
    table = pd.DataFrame(GRID, columns=["entry", "side", "stop_atr", "reward", "filter"])
    for n, y in enumerate(YEARS):
        table[f"net_{y}"], table[f"trades_{y}"] = np.expm1(logs["base"][:, n]), trades[:, n]
    table["net_all"] = np.expm1(logs["base"].sum(axis=1))
    table["drop_all"] = [drop(x) for x in base]
    table.round(4).to_csv(os.path.join(out, "grid_results.csv"), index=False)
    print("profitable over 2021-2025:", int((table.net_all > 0).sum()), "of", len(table))
    print(table.groupby("side").net_all.describe().round(3).to_string())
    for col in ("entry", "reward", "stop_atr", "filter"):
        print(table.pivot_table(index=col, columns="side", values="net_all", aggfunc="median").round(3).to_string())

    rng = np.random.default_rng(7)
    gap = 30 * 24 // STEP
    shifts = rng.choice(np.arange(gap, slid.shape[2] - gap), SHIFTS, replace=False)
    rows, picks = [], []
    btc = np.nan_to_num(R[:, COINS.index("BTC")].astype(float))
    for top in (1, TOP):
        series = {"base": [], "stress": []}
        for tr, te in FOLDS:
            best = pick(logs["base"], trades, tr)[:top]
            for k, x in (("base", base), ("stress", stress)):
                series[k].append(x[best][:, year == te].mean(axis=0))
            for g in best:
                n = [YEARS.index(y) for y in tr]
                picks.append({"portfolio": f"top {top}", "chosen_on": f"{tr[0]}-{tr[-1]}", "scored_on": te, **table.iloc[g][["entry", "side", "stop_atr", "reward", "filter"]],
                              "net_when_chosen": np.expm1(logs["base"][g, n].sum()), "net_scored": table.loc[g, f"net_{te}"],
                              "trades_scored": trades[g, YEARS.index(te)]})
        # the versions actually reported, on the same simple yearly sums as the shuffled runs
        real = sum(plain[pick(logs["base"], trades, tr)[:top], YEARS.index(te)].mean() for tr, te in FOLDS)
        fake = np.array([walk(slid[:, :, s], trades, top) for s in shifts])
        for k in series:
            x = np.concatenate(series[k])
            rows.append({"portfolio": f"top {top}", "case": k, "net_2023_2025": total(x), "worst_drop": drop(x),
                         **{f"net_{te}": total(s) for (_, te), s in zip(FOLDS, series[k])},
                         "shuffled_p": (fake >= real).mean(), "shuffled_median": np.median(fake), "real_sum": real})
    ref = year >= 2023
    summary = pd.DataFrame(rows)
    summary["cash"], summary["hold_btc"] = np.prod([1 + CASH[y] / 100 for y in (2023, 2024, 2025)]) - 1, total(btc[ref])
    summary["hold_btc_drop"] = drop(btc[ref])
    summary.round(5).to_csv(os.path.join(out, "grid_walkforward.csv"), index=False)
    picks = pd.DataFrame(picks)
    picks.round(4).to_csv(os.path.join(out, "grid_picks.csv"), index=False)
    print(summary.round(4).T.to_string())
    print(picks.round(3).to_string(index=False))
    for name, d in summary.groupby("portfolio"):
        checks = {"net profit": (d.net_2023_2025 > 0).all(), "beats cash": (d.net_2023_2025 > d.cash).all(),
                  "not luck": (d.shuffled_p < MAX_P).all()}
        print(name, "PASS" if all(checks.values()) else "FAIL", {a: bool(b) for a, b in checks.items()})


if __name__ == "__main__":
    main()
