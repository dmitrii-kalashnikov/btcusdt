"""One score from three weak signals (order flow, funding, order book) in equal parts, trades of 3 to 14 days. Method in COMBINED_METHOD.md.

Usage: python strategy_lab/combined.py DEPTH_DIR OUT_DIR PRICE_DIR... [closed | power]
Uses the exits, costs, account and walk-forward of depth.py. "power" replaces the score by chance and shows the smallest edge the data can prove.
"closed" applies OUT_DIR/combined_frozen.json once to the coins and the months kept closed.
"""
import hashlib, itertools, json, multiprocessing, os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import depth as de
from neutral import t_weekly

PARTS = ("order flow", "funding", "order book")
DAYS, LEAST_COINS = 14, 10                                                # the same look back for every part
SETTINGS = dict(SIGNALS=("three signals in equal parts",), LEVELS=(1, 2), LIMITS=(72, 168, 336), STOPS=(.5, 1.0), REWARDS=(1, 1.5, 2, 3), MIN_TRADES=100, MOST=1)      # level 1: outer fifths of the coins, 2: outer tenths
OPEN_T, FINAL_T = 3.0, 2.0                                                # higher than in depth.py, because the parts were chosen on data already seen
plain_load, plain_prepare = de.load, de.prepare


def load(args):
    """Adds the hourly volume and taker buying of one coin."""
    d = plain_load(args)
    x, t = de.hourly(sorted(args[1]["1h"]), [0, 5, 9], ["t", "volume", "buy"])
    x.index = t
    x = x[~x.index.duplicated()].reindex(range(-de.LEAD, de.HOURS + 1))
    x[x.index >= de.HOURS] = np.nan
    return {**d, "volume": x.volume.to_numpy(), "buy": x.buy.to_numpy()}


def prepare(d, btc):
    """The three parts of one coin at the last hour of every day, from hours already over, each so that a high value speaks for buying."""
    d = plain_prepare(d, btc)
    n, last = 24 * DAYS, np.arange(len(d["o"])) % 24 == 23                 # hour 0 of the arrays is 00:00 UTC
    roll = lambda x, k, how, least=.8: getattr(pd.Series(x).rolling(k, min_periods=int(k * least)), how)().to_numpy()
    mean = lambda c: roll(c, 480, "mean", .75)                            # 20 days
    d["trend"] = np.stack([np.sign(c / mean(c) - 1) for c in (d["c"], btc)])
    flow = roll(2 * d["buy"] - d["volume"], n, "sum") / roll(d["volume"], n, "sum")
    paid = np.where(np.isfinite(d["volume"]), d["paid"], np.nan)
    q = np.where(d["q"][:, 6] >= 20, (d["q"][:, 1] - d["q"][:, 4]) / (d["q"][:, 1] + d["q"][:, 4]), np.nan)
    before = pd.Series(roll(q, n, "mean", .5)).shift(24).to_numpy()
    d["parts"] = np.where(last, np.stack([flow, -roll(paid, n, "sum"), before - roll(q, 24, "mean")]), np.nan)
    d["past"] = np.where(last, d["c"] / pd.Series(d["c"]).shift(n).to_numpy() - 1, np.nan)
    return d


def place(x, fine):
    """Rank among the coins that may be traded, from -1 to 1. x: coins by days."""
    r = pd.DataFrame(np.where(fine, x, np.nan)).rank(pct=False)
    n = r.notna().sum()
    return ((2 * r - n - 1) / (n - 1).clip(lower=1)).to_numpy()


def picks(total):
    """2 for the tenth of the coins with the highest total, 1 for the rest of the highest fifth, minus for the lowest."""
    n = np.isfinite(total).sum(axis=0)
    r = place(total, True)
    out = np.where(np.abs(r) >= .6, 1.0, 0.0) + (np.abs(r) >= .8)
    return np.where(n >= LEAST_COINS, np.nan_to_num(np.sign(r) * out), 0.0)


def combine(data, use=(0, 1, 2), chance=None):
    """Writes the score of every coin into its row. use: which parts; "past": the coin's own past return instead; chance: a random score."""
    day = np.arange(23, len(data[0]["o"]), 24)
    fine = np.stack([d["fine"][day] for d in data])
    if chance is not None:
        total = np.random.default_rng(chance).standard_normal(fine.shape)
        total = np.where(fine, pd.DataFrame(total).T.rolling(DAYS, min_periods=1).mean().T, np.nan)
    elif use == "past":
        total = place(np.stack([d["past"][day] for d in data]), fine)
    else:
        whole = fine & np.isfinite(np.stack([d["parts"][:, day] for d in data])).all(axis=1)
        total = sum(place(np.stack([d["parts"][k, day] for d in data]), whole) for k in use)
    for d, x in zip(data, picks(total)):
        d["score"] = np.zeros((1, len(d["o"])))
        d["score"][0, day] = x
    de.DATA, de.REAL = data, [d["score"] for d in data]
    de.BOOK.clear()
    de.SCALE.clear()


def score(d, weeks=0):
    """The picks of one coin moved by some weeks against its prices."""
    if "own_score" not in d:                                              # while the data is loaded
        return np.zeros((1, len(d["o"])))
    x = np.where(d["fine"], d["own_score"], np.nan)[:, None]
    return np.nan_to_num(de.moved(x, weeks)).T


def moved(data, weeks):
    for d, x in zip(data, de.REAL):
        d["own_score"] = x[0]
    de.world(data, weeks)


def configure():
    """Points depth.py to this search."""
    for k, x in SETTINGS.items():
        setattr(de, k, x)
    de.ENTRIES = list(itertools.product((0,), range(2), (1,), range(3), range(3)))
    de.VERSIONS = [(*e, *x) for e in de.ENTRIES for x in de.EXITS]
    de.INDEX = {v: i for i, v in enumerate(de.VERSIONS)}
    de.NEAR = [de.near(v) for v in range(len(de.VERSIONS))]
    de.load, de.prepare, de.score = load, prepare, score


def name(v):
    x = de.name(v)
    return {"coins": ("outer fifths", "outer tenths")[de.VERSIONS[v][1]], **{k: x[k] for k in ("trend", "candle_limit", "stop_in_usual_moves", "reward_to_risk")}}


def fingerprint():
    return hashlib.sha256(b"".join(open(os.path.join(de.HERE, f), "rb").read() for f in ("combined.py", "depth.py"))).hexdigest()


def others(data, plan, start, what):
    """The same versions with one part alone, and with the coin's past return instead of the score."""
    out = []
    for use, n in [((k,), PARTS[k] + " alone") for k in range(3)] + [("past", "past 14-day return instead of the score")]:
        combine(data, use)
        out.append(de.report(plan, start).assign(run=f"{what}, {n}"))
    combine(data)
    return out


def show(parts, path):
    r = pd.concat(parts)
    r.insert(0, "run", r.pop("run"))
    r.round(4).to_csv(path, index=False)
    print(r.drop(columns=["net_same_size", "candles_to_target", "candles_to_stop"]).round(3).to_string(index=False))


def power(data):
    """Chance picks through every version: what a result must be to be told apart from luck."""
    rows = []
    for seed in range(3):
        combine(data, chance=seed)
        for v in range(len(de.VERSIONS)):
            if de.VERSIONS[v][1:4] == (0, 1, 0) and de.VERSIONS[v][5:] == (1, 2):
                a, _, z, g, c, _, _, _ = de.book(v)
                w = np.bincount(a // 168, g, de.WEEKS)
                rows.append((de.LIMITS[de.VERSIONS[v][4]], len(a) / 3, w.std(), z.mean(), c.sum() / z.sum()))
    t = pd.DataFrame(rows, columns=["candle_limit", "trades", "weekly_sd", "size", "cost"]).groupby("candle_limit").agg(dict(trades="sum", weekly_sd="mean", size="mean", cost="mean"))
    for n, mark, weeks in (("search", OPEN_T, (de.HOURS - de.FOLDS[0]) / 168), ("december", 1.65, 25 / 7), ("one_year", 1.65, 52)):
        year = (mark + .84) * t.weekly_sd / weeks ** .5 * 52
        t["edge_per_trade_" + n] = year / (t.trades / de.WEEKS * 52) / t["size"]
        t["profit_a_year_" + n] = year
    print((t * 1).round(4).T.to_string())


def search(data, out):
    frozen = os.path.join(out, "combined_frozen.json")
    if os.path.exists(frozen):
        os.remove(frozen)
    combine(data)
    de.setup()
    table = pd.DataFrame([name(v) for v in range(len(de.VERSIONS))]).assign(trades=de.N.sum(axis=1).astype(int), before_costs=de.G.sum(axis=1), costs=de.C.sum(axis=1), net=(de.G - de.C).sum(axis=1), net_stress=de.LATE.sum(axis=1), weekly_t_before_costs=t_weekly(de.G), weekly_t=t_weekly(de.G - de.C))
    table.round(4).to_csv(os.path.join(out, "combined_versions.csv"), index=False)
    print("versions", len(table), "| profit before costs", int((table.before_costs > 0).sum()), "| after costs", int((table.net > 0).sum()), "| median weekly t after costs", round(table.weekly_t.median(), 2), "| best", round(table.weekly_t.max(), 2), flush=True)
    counts, plan = de.funnel()
    print(pd.DataFrame(counts, columns=["enough trades", "1 edge", "2 breadth", "3 neighbours", "4 traded"]).to_string(index=False))
    print(pd.DataFrame([{"scored_from": str((de.START + pd.Timedelta(hours=a)).date()), **name(v), "size": k} for a, _, v, k in plan]).to_string(index=False))
    forward, (_, last) = de.report(plan, de.FOLDS[0]), de.choose(len(de.FOLDS) - 1)
    parts = [forward.assign(run="chosen each half-year, 2024 on")]
    if plan:
        parts += others(data, plan, de.FOLDS[0], "half-year choices")
    sizes = [de.scale(v, len(de.FOLDS) - 1) for v in last]
    whole = list(range(len(de.VERSIONS)))
    parts.append(de.report([(a, b, v, de.scale(v, f) / len(whole)) for f, (a, b) in enumerate(zip(de.FOLDS, de.FOLDS[1:])) for v in whole], de.FOLDS[0]).assign(run="all versions in equal parts, no choice, 2024 on"))
    if last:
        parts.append(de.report([(0, de.HOURS, v, k) for v, k in zip(last, sizes)], 0).assign(run="last choice on all search coins"))
    checks = {"half-year choices made money": bool((forward.net > 0).all()), "steady": bool(forward.weekly_t[0] >= OPEN_T), "worst drop": bool(forward.worst_drop[0] >= de.WORST_DROP), "a version to freeze": bool(last)}
    if all(checks.values()):
        nets = []
        for m in de.MOVES:
            moved(data, m)
            de.setup()
            nets.append(de.report(de.funnel()[1], de.FOLDS[0]).net_same_size[0])
        combine(data)
        print("searches on moved scores", np.round(sorted(nets), 3))
        checks["above all searches on moved scores"] = bool(forward.net_same_size[0] > max(nets))
    show(parts, os.path.join(out, "combined_results.csv"))
    print("GO TO THE CLOSED PART" if all(checks.values()) else "STOP HERE", checks)
    if all(checks.values()):
        json.dump({"versions": last, "sizes": sizes, "names": [name(v) for v in last], "program": fingerprint()}, open(frozen, "w"), indent=1)


def final(coins, every, out):
    f, results = json.load(open(os.path.join(out, "combined_frozen.json"))), os.path.join(out, "combined_closed_results.csv")
    assert not os.path.exists(results), "the final test was already run"
    assert f["program"] == fingerprint() and [name(v) for v in f["versions"]] == f["names"], "not the frozen program and versions"
    checks, parts, late = {}, [], int((de.SEARCH_END - de.START) / pd.Timedelta("1h"))
    for what, data, start in (("closed coins, 2023 on", [d for c, d in zip(coins, every) if de.closed(c)], 0), ("all coins, June 2026 on", every, late)):
        plan = [(start, de.HOURS, v, k) for v, k in zip(f["versions"], f["sizes"])]
        combine(data)
        real, weekly, twins = de.report(plan, start), {c: de.by_week(plan, start, c) for c in ("base", "stress")}, {"base": [], "stress": []}
        for m in de.MOVES:
            moved(data, m)
            for c in twins:
                twins[c].append(de.by_week(plan, start, c))
        above = [weekly[c] - np.mean(twins[c], axis=0) for c in real.case]
        real["above_moved_scores"], real["t_above_moved_scores"] = [float(x.sum()) for x in above], [float(t_weekly(x)) for x in above]
        combine(data)
        parts += [real.assign(run=what), *others(data, plan, start, what)]
        checks[what + ": profit"] = bool((real.net > 0).all() and (real.above_moved_scores > 0).all())
        checks[what + ": worst drop"] = bool(real.worst_drop[0] >= de.WORST_DROP)
        if not start:
            checks["steady"] = bool(min(real.weekly_t[0], real.t_above_moved_scores[0]) >= FINAL_T)
    show(parts, results)
    print("PASS" if all(checks.values()) else "FAIL", checks)


def main():
    args = [a for a in sys.argv[1:] if a not in ("closed", "power")]
    side = "closed" in sys.argv
    multiprocessing.set_start_method("fork", force=True)                  # the workers need the settings made here
    configure()
    if side:
        de.period(de.END)
    coins, data, lost = de.load_all(args[0], args[2:], (True, False) if side else (False,))
    assert not lost or not side, "data is missing: nothing was scored"
    if side:
        final(coins, data, args[1])
    elif "power" in sys.argv:
        power(data)
    else:
        search(data, args[1])


if __name__ == "__main__":
    main()
