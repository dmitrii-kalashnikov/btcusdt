"""Market-neutral search: strongest coins against weakest by information that candles do not show. Method in NEUTRAL_METHOD.md.

Usage: python strategy_lab/neutral.py DATA_DIR OUT_DIR
DATA_DIR holds panel.npz made by neutral_data.py.
"""
import itertools, multiprocessing, os, sys, warnings
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

LOOKBACKS, HOLDS, LISTS = (1, 3, 7, 14, 30), (1, 3, 7), ("all coins", "larger half")
SIGNALS = {  # name: family
    "perp buying": "flow", "perp buying not in price": "flow", "trade size": "flow", "unusual volume": "volume",
    "open interest change": "open interest", "open interest to volume": "open interest", "open interest with price": "open interest",
    "top traders' shift": "positioning", "crowd long": "positioning", "top traders against crowd": "positioning",
    "funding": "funding", "premium": "funding", "funding change": "funding",
    "spot buying": "spot", "spot against perp buying": "spot", "spot share": "spot",
    "strength against bitcoin": "price", "own volatility": "risk", "largest jump": "risk", "age": "age",
    "correlation with bitcoin": "bitcoin link", "correlation change": "bitcoin link", "beta change": "bitcoin link"}
CELLS = [(s, k, h, u) for s in SIGNALS for k in (LOOKBACKS if s != "age" else (1,)) for h in HOLDS for u in range(2)]
WAYS = ("fifths", "tenths", "with the coin's trend")                    # how coins are picked; the first one decides stages 1 to 3
STATES = ("always", "bitcoin up", "bitcoin down", "wild market", "calm market", "coins far apart", "coins close together")
FEE, MAKER, BIG = .00055, .0002, 40
SLIP = {"base": (.0005, .0010), "stress": (.0010, .0020)}               # 40 largest coins, the rest
FOLDS = [pd.Timestamp(f"{y}-{m:02d}-01", tz="UTC") for y in range(2023, 2027) for m in (1, 7)]
MIN_DAYS, MIN_COINS = 365, 20
MOST_IN_ONE, LEAST_A_SIDE = .10, 3                                       # share of equity in one coin; coins needed on each side
PASS_LUCK, PASS_T = .025, 2.0                                            # two parts share 5%; weekly t of the net profit on new half-years
MIN_T, COST_TIMES = 3.0, 2.0                                             # stage 1
BEST_WEEKS, BEST_COINS = 5, 5                                            # stage 2
NEIGHBOURS = 2 / 3                                                       # stage 3
MOST = 10                                                                # stage 5
RUNS = 1000
warnings.filterwarnings("ignore", message="Mean of empty slice")         # days before the first coins are listed


def mean_of(x, n, least=.8):
    return pd.DataFrame(x).rolling(n, min_periods=max(1, int(np.ceil(n * least)))).mean().to_numpy()


def signal(name, k, p):
    """Score of every coin at 00:00 of each day from days already over. Row t of the inputs is the day that ended at t."""
    ago = lambda x, n: np.vstack([np.full((n, x.shape[1]), np.nan), x[:-n]])
    ratio = lambda a, b: mean_of(a, k) / np.where(mean_of(b, k) > 0, mean_of(b, k), np.nan)
    long = max(30, 3 * k)
    ret = p["close"] / ago(p["close"], k) - 1
    buying = ratio(2 * p["buy"] - p["volume"], p["volume"])
    if name == "perp buying":
        return buying
    if name == "perp buying not in price":
        a, b = buying - np.nanmean(buying, axis=1, keepdims=True), ret - np.nanmean(ret, axis=1, keepdims=True)
        ok = np.isfinite(a) & np.isfinite(b)
        slope = np.where(ok, a * b, 0).sum(axis=1) / np.maximum(np.where(ok, b * b, 0).sum(axis=1), 1e-12)
        return a - slope[:, None] * b
    if name == "trade size":
        return np.log(ratio(p["volume"], p["trades"]) / (mean_of(p["volume"], long) / mean_of(p["trades"], long)))
    if name == "unusual volume":
        return np.log(mean_of(p["volume"], k) / mean_of(p["volume"], long))
    oi = np.log(np.where(p["oi"] > 0, p["oi"], np.nan))
    if name == "open interest change":
        return oi - ago(oi, k)
    if name == "open interest to volume":
        return np.log(mean_of(p["oi_value"], k) / mean_of(p["volume"], k))
    if name == "open interest with price":
        return (oi - ago(oi, k)) * np.sign(ret)
    top, crowd = np.log(np.where(p["top"] > 0, p["top"], np.nan)), np.log(np.where(p["crowd"] > 0, p["crowd"], np.nan))
    if name == "top traders' shift":
        return mean_of(top, k) - mean_of(top, long)
    if name == "crowd long":
        return mean_of(crowd, k)
    if name == "top traders against crowd":
        return mean_of(top - crowd, k)
    if name == "funding":
        return mean_of(p["funding"], k)
    if name == "premium":
        return mean_of(p["premium"], k)
    if name == "funding change":
        return mean_of(p["funding"], k) - mean_of(p["funding"], long)
    spot = ratio(2 * p["spot_buy"] - p["spot_volume"], p["spot_volume"])
    if name == "spot buying":
        return spot
    if name == "spot against perp buying":
        return spot - buying
    if name == "spot share":
        share = np.log(np.where(p["spot_volume"] > 0, p["spot_volume"], np.nan) / p["volume"])
        return mean_of(share, k) - mean_of(share, long)
    own = p["own"]                                                       # daily return less beta times bitcoin's
    if name == "strength against bitcoin":
        return mean_of(own, k)
    if name == "own volatility":
        return pd.DataFrame(own).rolling(max(k, 3), min_periods=max(k, 3)).std().to_numpy()
    if name == "largest jump":
        return pd.DataFrame(own).rolling(k, min_periods=k).max().to_numpy()
    if name in ("correlation with bitcoin", "correlation change", "beta change"):
        day, n = pd.DataFrame(p["day"]), max(10, 2 * k)                  # a correlation needs at least ten days
        if name == "beta change":
            slope = lambda m: day.apply(lambda s: s.rolling(m).cov(day[0])).div(day[0].rolling(m).var(), axis=0)
            return (slope(n) - slope(90)).to_numpy()
        link = lambda m: day.apply(lambda s: s.rolling(m).corr(day[0])).to_numpy()
        return link(n) - link(90) if name == "correlation change" else link(n)
    return -np.log(p["age"])                                             # new coins score high


def picks(score, allowed, way):
    """+0.5 across the highest scores and -0.5 across the lowest, one row a day."""
    s = np.where(allowed, score, np.nan)
    n = np.isfinite(s).sum(axis=1)
    size = np.maximum(n // (10 if way == 1 else 5), 1)
    line, row, ok = np.sort(np.where(np.isfinite(s), s, np.inf), axis=1), np.arange(len(s)), n >= MIN_COINS
    out = []
    for edge, side in ((line[row, np.maximum(n - size, 0)], 1), (line[row, size - 1], -1)):
        with np.errstate(invalid="ignore"):
            pick = np.isfinite(s) & (side * (s - np.where(np.isfinite(edge), edge, 0)[:, None]) >= 0) & ok[:, None]
        out.append(pick & (pick.sum(axis=1) <= 2 * size)[:, None])       # equal scores enter together; too many of them say nothing
    return out


def weights(cell, way, flip, p):
    """Position at each day's fill: average of the last h daily picks, made neutral to bitcoin, at most 1x in total. flip buys the lowest scores."""
    name, k, h, u = cell
    allowed = p["listed"] & (p["place"] < (.5 if u else 1.1))
    high, low = picks(signal(name, k, p), allowed, way)
    if flip:
        high, low = low, high
    if way == 2:                                                         # buy only above the coin's trend, sell only below it
        high, low = high & (p["trend"] > 0), low & (p["trend"] < 0)
    a, b = high.sum(axis=1, keepdims=True), low.sum(axis=1, keepdims=True)
    w = (.5 * high / np.maximum(a, 1) - .5 * low / np.maximum(b, 1)) * ((a >= LEAST_A_SIDE) & (b >= LEAST_A_SIDE))
    w = np.stack([np.vstack([np.zeros((j, w.shape[1])), w[:len(w) - j]]) for j in range(h)]).mean(axis=0)
    w = np.where(p["alive"], np.clip(w, -MOST_IN_ONE, MOST_IN_ONE), 0.0)
    w[:, 0] -= (w * p["beta"]).sum(axis=1)                               # column 0 is bitcoin
    return w / np.maximum(np.abs(w).sum(axis=1, keepdims=True), 1.0)


def results(w, p, case="base"):
    """Daily return before costs by coin, and daily cost."""
    r = p["late"] if case == "stress" else p["ret"]
    pnl = w * r
    move = np.diff(w, axis=0, prepend=np.zeros((1, w.shape[1])))
    if case == "maker":
        return pnl, np.where(move > 0, move * p["maker_buy"], -move * p["maker_sell"]).sum(axis=1)
    return pnl, (np.abs(move) * (FEE + np.where(p["order"] < BIG, *SLIP[case]))).sum(axis=1)


def states(p):
    """Market states known at 00:00 of each day."""
    btc, own = p["close"][:, 0], p["own"]
    s = lambda x: pd.Series(x)
    trend = (s(btc) / s(btc).rolling(50).mean() - 1).to_numpy()
    vol = s(p["day"][:, 0]).rolling(14).std()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        apart = s(np.nanstd(np.where(p["listed"], own, np.nan), axis=1)).rolling(14).mean()
    wild, wide = (vol > vol.rolling(365, min_periods=90).median()).to_numpy(), (apart > apart.rolling(365, min_periods=90).median()).to_numpy()
    known = np.isfinite(vol.rolling(90).mean().to_numpy())
    return np.stack([np.ones(len(btc), bool), trend > 0, trend < 0, wild & known, ~wild & known, wide & known, ~wide & known])


def one_cell(i):
    """Everything later stages need about one cell: by day before costs and costs per way of picking; by week and coin for the first way."""
    out = []
    for way in range(3):
        for flip in ((0,) if way < 2 else (0, 1)):                       # without the trend rule, flipping only changes the sign
            w = weights(CELLS[i], way, flip, P)
            pnl, cost = results(w, P)
            out.append((pnl.sum(axis=1).astype(np.float32), cost.astype(np.float32)))
            if way == 0:
                coins = np.add.reduceat(pnl, WEEKS, axis=0).astype(np.float32)
                active = np.abs(w).sum(axis=1) > 0
    return out, coins, active


def neighbours(i):
    s, k, h, u = CELLS[i]
    near = []
    if s != "age":
        j = LOOKBACKS.index(k)
        near += [(s, LOOKBACKS[q], h, u) for q in (j - 1, j + 1) if 0 <= q < len(LOOKBACKS)]
    j = HOLDS.index(h)
    near += [(s, k, HOLDS[q], u) for q in (j - 1, j + 1) if 0 <= q < len(HOLDS)] + [(s, k, h, 1 - u)]
    return [CELLS.index(c) for c in near]


NEAR = [neighbours(i) for i in range(len(CELLS))]


def t_weekly(x):
    return x.sum(axis=-1) / np.sqrt(np.maximum((x ** 2).sum(axis=-1), 1e-18))


def funnel(sign):
    """The whole search with each week's result before costs multiplied by sign (+1 everywhere is the real one)."""
    gross, cost, coins, active = DAILY, COSTS, COINWEEK, ACTIVE
    byday = sign[WEEK_OF]
    counts, chosen_all, series = [], [], np.zeros(len(byday))
    wk_g = WEEKLY * sign
    for _, b in SPANS:
        wb = WEEK_OF[b]                                                      # whole weeks before the choice
        g, c = wk_g[:, :wb], WEEKLY_COST[:, :wb]
        total, paid = g.sum(axis=1), c.sum(axis=1)
        enough = active[:, :WEEKS[wb]].sum(axis=1) >= MIN_DAYS
        t = t_weekly(g)
        one = enough & (np.abs(t) >= MIN_T) & (np.abs(total) >= COST_TIMES * paid)
        two, three, four = [], [], []
        for i in np.flatnonzero(one):
            d = 1 if total[i] > 0 else -1
            net = d * g[i] - c[i]
            on = np.flatnonzero(active[i, :WEEKS[wb]])
            half = WEEK_OF[(on[0] + on[-1]) // 2]
            by_coin = d * (coins[i][:wb] * sign[:wb, None]).sum(axis=0)
            groups = [by_coin[HALF == q].sum() - paid[i] / 2 for q in (0, 1)]
            if (net[:half].sum() <= 0 or net[half:].sum() <= 0 or np.sort(net)[:-BEST_WEEKS].sum() <= 0 or min(groups) <= 0
                    or np.sort(by_coin)[:-BEST_COINS].sum() - paid[i] <= 0):
                continue
            two.append(i)
            votes = [d * total[q] - paid[q] > 0 for q in NEAR[i] if enough[q]]
            if len(votes) < 2 or np.mean(votes) < NEIGHBOURS - 1e-9:
                continue
            three.append(i)
            best = None
            for v in range(3):                                           # ways of picking: fifths, tenths, with the trend
                x = d * gross[i, v] if v < 2 else gross[i, 2 if d > 0 else 3]
                x, y = x[:WEEKS[wb]] * byday[:WEEKS[wb]], cost[i, v if v < 2 else (2 if d > 0 else 3)][:WEEKS[wb]]
                h = WEEKS[half]
                for q in range(len(STATES)):
                    on_ = STATE[q][:WEEKS[wb]]
                    n = np.where(on_, x - y, 0.0) - SWITCH[q][:WEEKS[wb]]
                    off = np.where(on_, 0.0, x - y)
                    if n[:h].sum() <= 0 or n[h:].sum() <= 0 or (q and (off[:h].sum() > 0 or off[h:].sum() > 0)):
                        continue
                    if best is None or n.sum() > best[0]:
                        best = (float(n.sum()), int(i), d, v, q)
            if best:
                four.append(best)
        chosen, seen = [], set()
        for x in sorted(four, reverse=True):
            fam = SIGNALS[CELLS[x[1]][0]]
            if fam not in seen and len(chosen) < MOST:
                seen.add(fam)
                chosen.append(x)
        start, stop = NEXT[len(counts)]
        for _, i, d, v, q in chosen:
            j = v if v < 2 else (2 if d > 0 else 3)
            x = (d if v < 2 else 1) * gross[i, j, start:stop] * byday[start:stop] - cost[i, j, start:stop]
            series[start:stop] += (np.where(STATE[q][start:stop], x, 0.0) - SWITCH[q][start:stop]) / len(chosen)
        counts.append((int(enough.sum()), int(one.sum()), len(two), len(three), len(four), len(chosen)))
        chosen_all.append(chosen)
    return np.array(counts), chosen_all, series


def grow(x):
    return float(np.prod(1 + x) - 1)


def drop(x):
    e = np.concatenate([[1.0], np.cumprod(1 + x)])
    return float((e / np.maximum.accumulate(e) - 1).min())


def run(seed):
    sign = np.random.default_rng(seed).choice([-1.0, 1.0], len(WEEKS))
    counts, _, series = funnel(sign)
    return counts.sum(axis=0), grow(series[NEXT[0][0]:])


def setup(p):
    global P, WEEKS, WEEK_OF, HALF, STATE, SWITCH, DAILY, COSTS, COINWEEK, ACTIVE, WEEKLY, WEEKLY_COST, SPANS, NEXT
    P, days = p, p["days"]
    monday = np.flatnonzero(days.dayofweek == 0)
    WEEKS = np.concatenate([[0], monday]) if monday[0] else monday
    WEEK_OF = np.searchsorted(WEEKS, np.arange(len(days)), side="right") - 1
    HALF = np.array([sum(c.encode()) % 2 for c in p["coins"]])
    STATE = states(p)
    SWITCH = np.abs(np.diff(STATE.astype(float), axis=1, prepend=STATE[:, :1])) * (FEE + SLIP["base"][1])
    at = [int(days.searchsorted(f)) for f in FOLDS] + [len(days)]
    SPANS, NEXT = [(0, b) for b in at[:-1]], list(zip(at, at[1:]))
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        got = list(ex.map(one_cell, range(len(CELLS)), chunksize=8))
    DAILY = np.array([[x[0] for x in g[0]] for g in got])
    COSTS = np.array([[x[1] for x in g[0]] for g in got])
    COINWEEK, ACTIVE = np.array([g[1] for g in got]), np.array([g[2] for g in got])
    WEEKLY = np.add.reduceat(DAILY[:, 0], WEEKS, axis=1).astype(float)
    WEEKLY_COST = np.add.reduceat(COSTS[:, 0], WEEKS, axis=1).astype(float)


def position(chosen_all, case):
    """The chosen versions traded together at the level of positions, so that opposite trades cancel before costs."""
    W = np.zeros_like(P["ret"])
    for (start, stop), chosen in zip(NEXT, chosen_all):
        for _, i, d, v, q in chosen:
            w = weights(CELLS[i], v, d < 0, P)
            W[start:stop] += np.where(STATE[q][start:stop, None], w[start:stop], 0.0) / len(chosen)
    pnl, cost = results(W, P, case)
    return pnl.sum(axis=1) - cost, W


def main():
    data_dir, out = sys.argv[1:3]
    f = np.load(os.path.join(data_dir, "panel.npz"), allow_pickle=False)
    p = {k: f[k] for k in f.files}
    p["days"] = pd.DatetimeIndex(p["days"], tz="UTC")
    setup(p)
    print("days", len(p["days"]), "coins", len(p["coins"]), "| cells", len(CELLS), "| full versions", len(CELLS) * 2 * len(WAYS) * len(STATES), flush=True)
    counts, chosen, series = funnel(np.ones(len(WEEKS)))
    total = grow(series[NEXT[0][0]:])
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        fake = list(ex.map(run, range(RUNS), chunksize=20))
    null, real = np.array([x[0] for x in fake]), counts.sum(axis=0)
    at_least = lambda x, y: (1 + (x >= y).sum(axis=0)) / (1 + RUNS)
    t = pd.DataFrame({"stage": ["enough data", "1 edge", "2 breadth", "3 neighbours", "4 filters", "5 traded"], "real": real, "scrambled_median": np.median(null, axis=0),
                      "scrambled_95th": np.quantile(null, .95, axis=0), "luck_p": at_least(null, real), **{x.strftime("%Y-%m"): counts[i] for i, x in enumerate(FOLDS)}})
    t.round(4).to_csv(os.path.join(out, "neutral_funnel.csv"), index=False)
    print(t.round(3).to_string(index=False))
    slid = np.array([x[1] for x in fake])
    luck = float(at_least(slid, total))
    print("net profit on new half-years: real", round(total, 3), "scrambled median and 95th", np.quantile(slid, [.5, .95]).round(3).tolist(), "luck p", round(luck, 4))
    rows = [{"scored_from": FOLDS[f].strftime("%Y-%m"), "signal": CELLS[i][0], "lookback_days": CELLS[i][1], "hold_days": CELLS[i][2], "coins": LISTS[CELLS[i][3]],
             "buys": "high" if d > 0 else "low", "picks": WAYS[v], "market": STATES[q], "profit_when_chosen": was} for f, c in enumerate(chosen) for was, i, d, v, q in c]
    pd.DataFrame(rows, columns=["scored_from", "signal", "lookback_days", "hold_days", "coins", "buys", "picks", "market", "profit_when_chosen"]).round(4).to_csv(os.path.join(out, "neutral_picks.csv"), index=False)
    print(pd.DataFrame(rows).round(3).to_string(index=False) if rows else "nothing chosen")
    on, year, res = np.arange(len(p["days"])) >= NEXT[0][0], p["days"].year.to_numpy(), []
    for case in ("base", "stress", "maker"):
        net, W = position(chosen, case)
        res.append({"case": case, "net": grow(net[on]), "worst_drop": drop(net[on]), **{str(y): grow(net[on & (year == y)]) for y in range(2023, 2027)},
                    "average_exposure": float(np.abs(W[on]).sum(axis=1).mean()), "turnover_a_day": float(np.abs(np.diff(W[on], axis=0)).sum(axis=1).mean())})
    btc, bills = p["ret"][:, 0], {"2023": .0528, "2024": .0518, "2025": .0421, "2026": .0348}
    res += [{"case": "hold bitcoin", "net": grow(btc[on]), "worst_drop": drop(btc[on]), **{str(y): grow(btc[on & (year == y)]) for y in range(2023, 2027)}},
            {"case": "Treasury bills", "net": float(np.prod([1 + v for v in bills.values()]) - 1), **bills}]
    r = pd.DataFrame(res)
    r.round(4).to_csv(os.path.join(out, "neutral_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    steady = float(t_weekly(np.add.reduceat(position(chosen, "base")[0][on], np.arange(0, on.sum(), 7))))
    bar = r.net.iloc[-1] * r.average_exposure[0]                         # Treasury bills on the money in use
    print("weekly t of the net profit", round(steady, 2), "| Treasury bills on the money in use", round(bar, 4))
    checks = {"profit": bool((r.net[:2] > 0).all()), "beats bills on money in use": bool((r.net[:2] > bar).all()), "not luck": luck < PASS_LUCK, "steady": steady >= PASS_T}
    print("PASS" if all(checks.values()) else "FAIL", checks)


if __name__ == "__main__":
    main()
