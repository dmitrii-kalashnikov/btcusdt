"""Risk-to-reward 1:2 to 1:10 for the wave 3 version, then freeze one version for the 2026 test.

Usage: python strategy_lab/rr_sweep.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-rr-v1) before scoring. Scores 2021-2025 only.
"""
import multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grid as g
from carry_test import CASH
from coin_compare import COINS

SWEEP = [("wave 3", "both", 2.0, float(m), "bitcoin trend") for m in range(2, 11)]
OLD = list(g.GRID)
ALL = OLD + [c for c in SWEEP if c not in OLD]


def drop(x):
    e = np.concatenate([[1.0], np.cumprod(1 + x)])
    return (e / np.maximum.accumulate(e) - 1).min()


def main():
    data_dir, out = sys.argv[1:3]
    g.REWARDS, g.GRID = tuple(float(m) for m in range(1, 11)), ALL
    g.prepare(data_dir)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        res = list(ex.map(g.score, range(len(ALL)), chunksize=20))
    year = g.IDX.year.to_numpy()
    yearly = lambda x: np.array([np.log1p(x[year == y].astype(float)).sum() for y in g.YEARS])
    logs = {k: np.stack([yearly(r[i]) for r in res]) for i, k in enumerate(("base", "stress"))}
    plain = np.stack([[r[0][year == y].sum(dtype=float) for y in g.YEARS] for r in res])
    slid, trades = np.stack([r[2] for r in res]), np.stack([r[3] for r in res])
    own = [ALL.index(c) for c in SWEEP]

    rows = []
    for i, c in zip(own, SWEEP):
        rows.append({"risk_reward": f"1:{int(c[3])}", **{f"net_{y}": np.expm1(logs["base"][i, n]) for n, y in enumerate(g.YEARS)},
                     "net_2021_2025": np.expm1(logs["base"][i].sum()), "stress_2021_2025": np.expm1(logs["stress"][i].sum()),
                     "worst_drop": drop(res[i][0].astype(float)), "trades": trades[i].sum()})
    table = pd.DataFrame(rows)
    table.round(5).to_csv(os.path.join(out, "rr_results.csv"), index=False)
    print(table.round(3).to_string(index=False))

    rng, gap = np.random.default_rng(7), 30 * 24 // g.STEP
    shifts = rng.choice(np.arange(gap, slid.shape[2] - gap), g.SHIFTS, replace=False)
    summary = []
    for label, ids in (("sweep of 9", own), (f"all {len(ALL)} versions", list(range(len(ALL))))):
        ids = np.array(ids)
        best = [ids[g.pick(logs["base"][ids], trades[ids], tr)[0]] for tr, _ in g.FOLDS]
        x = {k: np.concatenate([res[b][i][year == te].astype(float) for b, (_, te) in zip(best, g.FOLDS)])
             for i, k in enumerate(("base", "stress"))}
        real = sum(plain[b, g.YEARS.index(te)] for b, (_, te) in zip(best, g.FOLDS))
        fake = np.array([g.walk(slid[ids][:, :, s], trades[ids], 1) for s in shifts])
        summary.append({"search": label, "picks": " | ".join(f"{te}: {ALL[b][0]} {ALL[b][1]} 1:{int(ALL[b][3])} {ALL[b][4]}" for b, (_, te) in zip(best, g.FOLDS)),
                        **{f"net_{te}": np.expm1(logs["base"][b, g.YEARS.index(te)]) for b, (_, te) in zip(best, g.FOLDS)},
                        **{f"{k}_2023_2025": np.prod(1 + v) - 1 for k, v in x.items()}, "worst_drop": drop(x["base"]),
                        "shuffled_p": (fake >= real).mean(), "cash": np.prod([1 + CASH[y] / 100 for y in (2023, 2024, 2025)]) - 1})
    s = pd.DataFrame(summary)
    s.round(5).to_csv(os.path.join(out, "rr_walkforward.csv"), index=False)
    print(s.round(4).T.to_string())

    # the frozen version: most total profit over all five years
    n = own[int(np.argmax(logs["base"][own].sum(axis=1)))]
    cfg = ALL[n]
    print("FROZEN:", cfg)
    W, _ = g.exposure(g.TRADES, cfg, len(g.IDX))
    x = g.REWARDS.index(cfg[3]) + g.STOPS.index(cfg[2]) * len(g.REWARDS)
    log = []
    for j, c in enumerate(COINS):
        free = 0
        for t, side, atr, flags, exits in g.TRADES[c][cfg[0]]:
            if flags[g.FILTERS.index(cfg[4])] and t >= free:
                log.append({"coin": c, "side": side, "decided_at": g.IDX[t] + pd.Timedelta("1h"),
                            "exit_decided_at": g.IDX[min(exits[x], len(g.IDX) - 1)] + pd.Timedelta("1h"),
                            "atr_share": round(atr, 8), "weight_before_cap": round(min(g.RISK / (cfg[2] * atr), g.MAX_TRADE), 8)})
                free = exits[x] + 1
    pd.DataFrame(log).sort_values(["decided_at", "coin"]).to_csv(os.path.join(out, "frozen_trades.csv"), index=False)
    daily = pd.DataFrame({k: pd.Series(res[n][i].astype(float), g.IDX) for i, k in enumerate(("base", "stress"))})
    daily = (1 + daily).resample("1D").prod() - 1
    daily.round(8).to_csv(os.path.join(out, "frozen_daily.csv"), index_label="day")
    ref = year >= 2023
    f = {k: np.prod(1 + res[n][i][ref].astype(float)) - 1 for i, k in enumerate(("base", "stress"))}
    print("frozen 2023-2025", f, "drop", drop(res[n][0][ref].astype(float)), "trades", trades[n], "yearly base", np.expm1(logs["base"][n]).round(5),
          "yearly stress", np.expm1(logs["stress"][n]).round(5), "avg gross", float(np.abs(W).sum(axis=1).mean()))


if __name__ == "__main__":
    main()
