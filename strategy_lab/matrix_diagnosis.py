"""Why the matrix rejected everything: which test failed, how large an edge it could have seen, and the best cells over all years.

Usage: python strategy_lab/matrix_diagnosis.py DATA_DIR OUT_DIR
Written after the matrix result. It changes no threshold and chooses nothing to trade.
"""
import multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matrix as mx

SPANS = {"all years": (mx.FIRST, mx.FIRST + mx.SPAN)}


def cells(shift, spans):
    """Signals, average return, lift over the trend alone and its t-statistic for every cell and span of days."""
    out, G = [], mx.place(shift)
    week = np.arange(mx.DAYS) // 7
    for (f, a, s), g in zip(mx.GROUPS, G):
        for r in range(3):
            for z in range(5 if f < 2 else 1):
                m = g["rule"][r] & g["sess"][:, z]
                v, n = np.bincount(g["day"][m], g["x"][m, 1], mx.DAYS), np.bincount(g["day"][m], minlength=mx.DAYS)
                p = mx.PLAIN[f, s, r, z]
                row = []
                for i, (a0, b0) in enumerate(spans):
                    b0 = b0 - mx.HOLD[list(mx.FRAMES)[f]] // 24
                    k, q = n[a0:b0].sum(), v[a0:b0].sum()
                    base = (p[0, b0] - p[0, a0]) / max(p[1, b0] - p[1, a0], 1)
                    d = np.bincount(week[a0:b0], v[a0:b0] - base * n[a0:b0])
                    se = np.sqrt((d ** 2).sum()) / max(k, 1)
                    row.append((k, q / max(k, 1), q / max(k, 1) - base, (q / max(k, 1) - base) / max(se, 1e-9), se))
                out.append(row)
    return np.array(out)


def best(shift):
    x = cells(shift, list(SPANS.values()))[:, 0]
    ok = x[:, 0] >= 200
    return x[ok, 3].max(), int(((x[:, 3] >= 3) & (x[:, 1] >= mx.EDGE) & (x[:, 2] >= mx.EDGE) & ok).sum()), int(((x[:, 3] >= 3) & (x[:, 2] > 0) & ok).sum())


def main():
    data_dir, out = sys.argv[1:3]
    mx.prepare(data_dir, os.path.join(out, "universe.csv"))
    frame = np.array([c[0] for c in mx.CELLS])
    x = cells(0, [w[:2] for w in mx.windows()])
    n, mean, lift, t, se = (x[:, :, i] for i in range(5))
    ok = n >= np.array(mx.MIN_N)[frame][:, None]
    print("cells with enough signals", ok.sum())
    for name, q in {"return above twice the cost": mean >= mx.EDGE, "lift above twice the cost": lift >= mx.EDGE, "t of at least 3": t >= 3, "t of at least 2": t >= 2,
                    "both returns": (mean >= mx.EDGE) & (lift >= mx.EDGE), "both returns and t of at least 2": (mean >= mx.EDGE) & (lift >= mx.EDGE) & (t >= 2),
                    "all of stage 1": (mean >= mx.EDGE) & (lift >= mx.EDGE) & (t >= 3)}.items():
        print(f"  {name:34s}", int((ok & q).sum()), (ok & q).sum(axis=0).tolist())
    for f, name in enumerate(mx.FRAMES):
        z = ok & (frame == f)[:, None]
        print(name, "| edge needed for t of 3, middle cell and most precise tenth:", np.quantile(3 * se[z], [.5, .1]).round(4).tolist(), "| highest t", t[z].max().round(2))
    a = cells(0, list(SPANS.values()))[:, 0]
    rows = pd.DataFrame([{"frame": list(mx.FRAMES)[f], "pattern": mx.PATTERNS[p], "side": "long" if s == 0 else "short", "trend": mx.REGIMES[r], "session": mx.SESSIONS[z],
                          "signals": int(v[0]), "avg_return": v[1], "lift_over_trend": v[2], "t": v[3]} for (f, p, s, r, z), v in zip(mx.CELLS, a)])
    rows = rows[rows.signals >= 200].sort_values("t", ascending=False)
    rows.round(5).to_csv(os.path.join(out, "matrix_cells.csv"), index=False)
    print("all years, best cells")
    print(rows.head(12).round(4).to_string(index=False))
    print("average return below the cost of", mx.ROUND, ":", round(float((rows.avg_return < mx.ROUND).mean()), 3), "of", len(rows), "cells")
    real = best(0)
    shifts = 7 * np.random.default_rng(7).choice(np.arange(5, mx.SPAN // 7 - 5), mx.RUNS, replace=False)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        fake = np.array(list(ex.map(best, shifts.tolist(), chunksize=5)))
    print("all years: highest t, cells through stage 1, cells with t of at least 3")
    print("  real", real, "| scrambled median", np.median(fake, axis=0).tolist(), "95th", np.quantile(fake, .95, axis=0).round(2).tolist(),
          "| luck p", ((1 + (fake >= np.array(real)).sum(axis=0)) / (1 + mx.RUNS)).round(3).tolist())


if __name__ == "__main__":
    main()
