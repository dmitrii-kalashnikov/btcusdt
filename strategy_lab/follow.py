"""Trade a coin while watching bitcoin: lag, gap, correlation and early breakouts, on bars from 1 minute to 4 hours. Method in NEUTRAL_METHOD.md.

Usage: python strategy_lab/follow.py MINUTE_DIR FUNDING_DIR OUT_DIR
"""
import functools, glob, itertools, multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from neutral import FOLDS, PASS_LUCK, PASS_T, drop, grow, t_weekly
from pilot_scan import _read
from sessions import in_session

COINS = "ETH SOL XRP BNB DOGE ADA LINK LTC AVAX DOT BCH".split()
START, END = pd.Timestamp("2020-12-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC")
MINUTES, DAYS = int((END - START) / pd.Timedelta("1min")), (END - START).days
FRAMES = (1, 5, 15, 60, 240)
KINDS = ("catch up with bitcoin", "gap to bitcoin", "correlation returns", "bitcoin breaks out first")
LEVELS = {KINDS[0]: (2.0, 3.0), KINDS[1]: (2.0, 3.0), KINDS[2]: (.3, .2), KINDS[3]: (48, 96)}
HOLDS = (3, 12, 48)                                                      # bars
CELLS = [(k, v, f, h, trend, hedge) for k in range(4) for v in range(2) for f in range(5) for h in range(3) for trend in range(2) for hedge in range(2)]
FILTERS = ("none", "New York", "London", "Asia", "weekend", "coin volume surge", "bitcoin volume surge", "wild bitcoin", "calm bitcoin")
EXITS = ((None, None), (1.0, None), (1.0, 2.0), (1.0, 3.0))              # stop in usual moves over the holding time, target in stops
FEE, SLIP, BTC_SLIP = .00055, {"base": .0005, "stress": .0010}, {"base": .0002, "stress": .0004}
TWIN_T, WORTH = 3.0, .3                                                   # a coin alone needs its hedged twin to work; twice the cost over the usual move
DELAY = {"base": 1, "stress": 5}                                          # whole minutes between the signal bar's close and the fill
ROUND = 2 * (FEE + SLIP["base"])
MIN_T, COST_TIMES = 3.0, 2.0
MIN_N, BEST_WEEKS, COIN_SHARE, NEIGHBOURS, MIN_KEPT, GAIN = 200, 5, .6, 2 / 3, 100, .05
MOST, RUNS = 5, 1000
WEEKS = DAYS // 7 + 1


def minutes(folder, rates, coin):
    """Open, close and volume of every minute, and funding paid up to every hour."""
    d = pd.concat([_read(f).iloc[:, [0, 1, 4, 5]].set_axis([*"tocv"], axis=1) for f in sorted(glob.glob(f"{folder}/{coin}USDT-1m-*.zip"))])
    at = (d.t.to_numpy("int64") - int(START.timestamp() * 1000)) // 60000
    if at.max() >= MINUTES:
        raise ValueError("December 2026 must stay closed")
    ok = at >= 0
    o, c, v = (np.full(MINUTES, np.nan) for _ in range(3))
    o[at[ok]], c[at[ok]], v[at[ok]] = d.o[ok], d.c[ok], d.v[ok]
    c = pd.Series(c).ffill().to_numpy()
    f = pd.concat([_read(x).iloc[:, [0, 2]].set_axis(["t", "r"], axis=1) for x in sorted(glob.glob(f"{rates}/{coin}USDT-fundingRate-*.zip"))])
    hour = (f.t.to_numpy("int64") - int(START.timestamp() * 1000)) // 3600000
    ok = (hour >= 0) & (hour <= MINUTES // 60)
    paid = np.cumsum(np.bincount(hour[ok], f.r.to_numpy(float)[ok], MINUTES // 60 + 1))
    return np.where(np.isfinite(o), o, c), c, np.nan_to_num(v), paid


def moved(data, a, b):
    """Return of a long from the open of minute a to the open of minute b, funding included."""
    o, _, _, paid = data
    return o[b] / o[a] - 1 - (paid[b // 60] - paid[a // 60])


def roll(x, n, how, least=None):
    r = pd.Series(x).rolling(n, min_periods=least or n)
    return getattr(r, how)().to_numpy()


def bars(c, v, size):
    n = MINUTES // size
    return c.reshape(n, size)[:, -1], v.reshape(n, size).sum(axis=1)


def beta_of(bc, cc):
    """Beta of the coin to bitcoin over the 500 bars before each bar."""
    x, y = (pd.Series(np.log(c)).diff() for c in (bc, cc))
    return (x.rolling(500).cov(y) / x.rolling(500).var()).shift().to_numpy()


def raw_signals(kind, level, bc, cc):
    """+1, -1 or 0 at every closed bar. bc, cc: closes of bitcoin and the coin. Uses bars up to and with that one."""
    rb, rc = np.log(bc[1:] / bc[:-1]), np.log(cc[1:] / cc[:-1])
    rb, rc = np.r_[np.nan, rb], np.r_[np.nan, rc]
    before = lambda x: np.r_[np.nan, x[:-1]]
    x, y = pd.Series(rb), pd.Series(rc)
    beta = beta_of(bc, cc)
    if kind == 0:                                                        # a large bitcoin bar of which the coin has done less than half
        due = beta * rb
        return np.where((np.abs(rb) > level * before(roll(rb, 500, "std"))) & (np.sign(due) * (due - rc) > .5 * np.abs(due)), np.sign(rb), 0)
    if kind == 1:                                                        # the coin has moved away from what bitcoin explains
        gap = rc - beta * rb
        z = roll(gap, 12, "sum") / (before(roll(gap, 500, "std", 400)) * np.sqrt(12))
        return np.where(np.abs(z) > level, np.sign(z), 0)
    if kind == 2:                                                        # correlation is back above 0.6 after a break; side of bitcoin's move
        corr = x.rolling(48).corr(y).to_numpy()
        back = (corr > .6) & (before(corr) <= .6) & (roll(corr, 48, "min") < level)
        return np.where(back, np.sign(np.r_[np.full(48, np.nan), bc[48:] / bc[:-48] - 1]), 0)
    n = int(level)                                                       # bitcoin makes a new high or low and the coin has not yet
    high, low = before(roll(bc, n, "max")), before(roll(bc, n, "min"))
    up = (bc > high) & (before(bc) <= before(high)) & (cc < before(roll(cc, n, "max")))
    down = (bc < low) & (before(bc) >= before(low)) & (cc > before(roll(cc, n, "min")))
    return np.where(up, 1, np.where(down, -1, 0))


def thin(at, hold):
    keep, free = [], -1
    for i in at:
        if i >= free:
            keep.append(i)
            free = i + hold
    return np.array(keep, int)


@functools.lru_cache(maxsize=2 * len(COINS))
def prepared(k, v, f, coin):
    """Signals, bars and the side of bitcoin's longer trend. Kept in memory because twelve cells in a row share them."""
    size = FRAMES[f]
    bclose, bvol = bars(DATA["BTC"][1], DATA["BTC"][2], size)
    close, cvol = bars(DATA[coin][1], DATA[coin][2], size)
    above = np.sign(bclose / roll(bclose, min(1200, 50 * 1440 // size), "mean") - 1)
    s = np.nan_to_num(raw_signals(k, LEVELS[KINDS[k]][v], bclose, close)).astype(np.int8)
    return s, close, cvol, bclose, bvol, above, np.clip(np.nan_to_num(beta_of(bclose, close), nan=1.0), 0, 2)


def cell_events(i, case="base", extra=False):
    """Trades of one cell: day, coin, return before costs in the direction of the signal. With extra: filter flags and results for each exit too."""
    k, v, f, h, trend, hedge = CELLS[i]
    size, hold, delay = FRAMES[f], HOLDS[h], DELAY[case]
    out = []
    for j, coin in enumerate(COINS):
        s, close, cvol, bclose, bvol, above, beta = prepared(k, v, f, coin)
        o, bo = DATA[coin][0], DATA["BTC"][0]
        if trend:
            s = np.where(s == above, s, 0)
        at = np.flatnonzero(s)
        at = thin(at[(at >= 600) & ((at + 1 + hold) * size + delay < MINUTES) & (cvol[at] > 0)], hold)
        if not len(at):
            continue
        fill = (at + 1) * size + delay                                   # the bar closes at (at + 1) * size; the order fills this much later
        out_at = (at + 1 + hold) * size + delay
        side = s[at]
        x, b = moved(DATA[coin], fill, out_at), moved(DATA["BTC"], fill, out_at)
        beta = beta[at] * hedge                                          # bitcoin sold for every unit of the coin
        ret = side * (x - beta * b)
        cost = 2 * (FEE + SLIP[case]) + beta * 2 * (FEE + BTC_SLIP[case])
        row = [fill // 1440, np.full(len(at), j), ret, cost]
        if extra:
            usual = roll(np.diff(np.log(close), prepend=np.nan), 500, "std", 400)[at] * np.sqrt(hold)
            path = (close[at[:, None] + 1 + np.arange(hold)] / o[fill][:, None] - 1)
            if hedge:
                path = path - beta[:, None] * (bclose[at[:, None] + 1 + np.arange(hold)] / bo[fill][:, None] - 1)
            res = [ret]
            for stop, goal in EXITS[1:]:
                for way in (1, -1):                                       # with the signal, against it
                    move = way * side[:, None] * path
                    hit = move <= -stop * usual[:, None]
                    if goal:
                        hit |= move >= goal * stop * usual[:, None]
                    first = np.where(hit.any(axis=1), hit.argmax(axis=1), hold - 1)
                    e = np.minimum((at + 2 + first) * size + delay, MINUTES - 1)
                    y, z = moved(DATA[coin], fill, e), moved(DATA["BTC"], fill, e)
                    res.append(way * side * (y - beta * z))
            when = pd.DatetimeIndex(START + pd.to_timedelta(fill, unit="min"))
            ses = in_session(when.floor("h"))
            wild = roll(np.diff(np.log(bclose), prepend=np.nan), 48, "std") / roll(np.diff(np.log(bclose), prepend=np.nan), 500, "std", 400)
            flags = [np.ones(len(at), bool), ses["New York"], ses["London"], ses["Asia"], ses["weekend"], cvol[at] > 1.5 * roll(cvol, 48, "mean")[at],
                     bvol[at] > 1.5 * roll(bvol, 48, "mean")[at], wild[at] > 1, wild[at] <= 1]
            row += [np.stack(flags, axis=1), np.stack(res, axis=1), beta]
        out.append(row)
    if not out:
        return [np.zeros(0, int), np.zeros(0, int), np.zeros(0), np.zeros(0)] + ([np.zeros((0, len(FILTERS)), bool), np.zeros((0, 7)), np.zeros(0)] if extra else [])
    return [np.concatenate(z) for z in zip(*out)]


def weekly(i):
    if not WORTHWHILE[CELLS[i][2], CELLS[i][3]]:
        return tuple(np.zeros((WEEKS, len(COINS)), t) for t in (np.float32, np.float32, np.int32))
    d, j, r, c = cell_events(i)
    return (np.bincount(d // 7 * len(COINS) + j, r, WEEKS * len(COINS)).reshape(WEEKS, -1).astype(np.float32),
            np.bincount(d // 7 * len(COINS) + j, c, WEEKS * len(COINS)).reshape(WEEKS, -1).astype(np.float32),
            np.bincount(d // 7 * len(COINS) + j, minlength=WEEKS * len(COINS)).reshape(WEEKS, -1).astype(np.int32))


def worthwhile():
    """Stage 0, from the size of moves before 2023 only: holding times whose usual move is too small for the cost."""
    end = int((FOLDS[0] - START) / pd.Timedelta("1min"))
    out = np.zeros((len(FRAMES), len(HOLDS)), bool)
    for f, size in enumerate(FRAMES):
        for h, hold in enumerate(HOLDS):
            usual = np.median([np.std(np.diff(np.log(DATA[c][1][131040:end][::size * hold]))) for c in COINS])
            out[f, h] = 2 * ROUND <= WORTH * usual
    return out


def neighbours(i):
    k, v, f, h, trend, hedge = CELLS[i]
    near = [(k, 1 - v, f, h, trend, hedge), (k, v, f, h, 1 - trend, hedge)]
    near += [(k, v, q, h, trend, hedge) for q in (f - 1, f + 1) if 0 <= q < 5] + [(k, v, f, q, trend, hedge) for q in (h - 1, h + 1) if 0 <= q < 3]
    return [CELLS.index(c) for c in near]


NEAR = [neighbours(i) for i in range(len(CELLS))]
CACHE = {}


def full(i):
    if i not in CACHE:
        CACHE[i] = cell_events(i, extra=True)
    return CACHE[i]


def funnel(sign):
    """The whole search with every week's returns before costs multiplied by sign."""
    hedged = np.array([c[5] for c in CELLS])
    twin = np.array([CELLS.index((*c[:5], 1)) for c in CELLS])
    counts, chosen_all, series = [], [], np.zeros(DAYS)
    G = SUMS * sign[None, :, None]
    at = [(x - START).days for x in FOLDS] + [DAYS]
    for b, z in zip(at, at[1:]):
        w = (b - 9) // 7                                                  # trades last up to 8 days and must be over
        g, n = G[:, 13:w], NUMS[:, 13:w]                                  # from March 2021
        per_week, num = g.sum(axis=2, dtype=float), n.sum(axis=2)
        total, count = per_week.sum(axis=1), num.sum(axis=1)
        mean, pay = total / np.maximum(count, 1), PAID[:, 13:w].sum(axis=(1, 2), dtype=float) / np.maximum(count, 1)
        t = t_weekly(per_week)
        enough = count >= MIN_N
        one = enough & (np.abs(t) >= MIN_T) & ((hedged == 1) | (np.sign(total) * t[twin] >= TWIN_T)) & (np.abs(mean) >= COST_TIMES * pay)
        two, three, four = [], [], []
        for i in np.flatnonzero(one):
            d = 1 if total[i] > 0 else -1
            net = d * per_week[i] - PAID[i, 13:w].sum(axis=1)
            half, coin = len(net) // 2, d * g[i].sum(axis=0, dtype=float) - PAID[i, 13:w].sum(axis=0)
            if net[:half].sum() <= 0 or net[half:].sum() <= 0 or np.sort(net)[:-BEST_WEEKS].sum() <= 0 or (coin[n[i].sum(axis=0) > 0] > 0).mean() < COIN_SHARE:
                continue
            two.append(i)
            votes = [d * mean[q] > pay[q] for q in NEAR[i] if enough[q]]
            if len(votes) < 2 or np.mean(votes) < NEIGHBOURS - 1e-9:
                continue
            three.append(i)
            day, _, _, cost, flag, res, _ = full(i)
            m = (day // 7 >= 13) & (day // 7 < w)
            s, mid, best = sign[day[m] // 7], day[m] // 7 < 13 + half, None
            for e in range(len(EXITS)):
                x = (d * res[m, 0] if e == 0 else res[m, 2 * e - 1 + (d < 0)]) * s - cost[m]
                win = x > 0
                for q in range(len(FILTERS)):
                    on = flag[m, q]
                    gap = lambda y: on[y & win].sum() / max((y & win).sum(), 1) - on[y & ~win].sum() / max((y & ~win).sum(), 1)
                    need = max(GAIN, 2 * np.sqrt(.25 / max(win.sum(), 1) + .25 / max((~win).sum(), 1)))
                    if on.sum() < MIN_KEPT or x[on & mid].sum() <= 0 or x[on & ~mid].sum() <= 0 or (q and (gap(np.ones(len(x), bool)) < need or gap(mid) <= 0 or gap(~mid) <= 0)):
                        continue
                    if best is None or x[on].sum() > best[0]:
                        best = (float(x[on].sum()), int(i), d, e, q)
            if best:
                four.append(best)
        chosen, seen = [], set()
        for x in sorted(four, reverse=True):
            if CELLS[x[1]][0] not in seen and len(chosen) < MOST:
                seen.add(CELLS[x[1]][0])
                chosen.append(x)
        for x in chosen:
            day, r = version(x, sign)
            m = (day >= b) & (day < z)
            series += np.bincount(day[m], r[m], DAYS) / len(COINS) / len(chosen)
        counts.append((int(enough.sum()), int(one.sum()), len(two), len(three), len(four), len(chosen)))
        chosen_all.append(chosen)
    return np.array(counts), chosen_all, series


def version(x, sign, case="base"):
    """Day and net return of every trade of a chosen version, as a share of the equity set aside for that coin. The hedge comes out of the same share."""
    _, i, d, e, q = x
    day, _, _, cost, flag, res, beta = full(i) if case == "base" else cell_events(i, case, True)
    r = (d * res[:, 0] if e == 0 else res[:, 2 * e - 1 + (d < 0)]) * sign[day // 7] - cost
    return day[flag[:, q]], r[flag[:, q]] / (1 + beta[flag[:, q]])


def run(seed):
    counts, _, series = funnel(np.random.default_rng(seed).choice([-1.0, 1.0], WEEKS))
    return counts.sum(axis=0), grow(series)


def load(folder, rates):
    global DATA
    with ProcessPoolExecutor(4) as ex:
        DATA = dict(zip(["BTC", *COINS], ex.map(minutes, itertools.repeat(folder), itertools.repeat(rates), ["BTC", *COINS])))


def main():
    global SUMS, PAID, NUMS, WORTHWHILE
    folder, rates, out = sys.argv[1:4]
    if not globals().get("DATA"):
        load(folder, rates)
    WORTHWHILE = worthwhile()
    kept = [f"{size} min x {h}" for f, size in enumerate(FRAMES) for q, h in enumerate(HOLDS) if WORTHWHILE[f, q]]
    print("stage 0 keeps", len(kept), "of", WORTHWHILE.size, "bar and holding pairs:", kept, "| cells", sum(bool(WORTHWHILE[c[2], c[3]]) for c in CELLS), flush=True)
    ctx = multiprocessing.get_context("fork")
    with ProcessPoolExecutor(4, ctx) as ex:
        got = list(ex.map(weekly, range(len(CELLS)), chunksize=12))
    SUMS, PAID, NUMS = (np.stack([g[i] for g in got]) for i in range(3))
    print("trades", int(NUMS.sum()), "| cells", len(CELLS), "| full versions", len(CELLS) * 2 * len(FILTERS) * len(EXITS), flush=True)
    counts, chosen, series = funnel(np.ones(WEEKS))
    total = grow(series)
    with ProcessPoolExecutor(4, ctx) as ex:
        fake = list(ex.map(run, range(RUNS), chunksize=20))
    null, real = np.array([x[0] for x in fake]), counts.sum(axis=0)
    at_least = lambda x, y: (1 + (x >= y).sum(axis=0)) / (1 + RUNS)
    t = pd.DataFrame({"stage": ["enough data", "1 edge", "2 breadth", "3 neighbours", "4 filters", "5 traded"], "real": real, "scrambled_median": np.median(null, axis=0),
                      "scrambled_95th": np.quantile(null, .95, axis=0), "luck_p": at_least(null, real), **{x.strftime("%Y-%m"): counts[i] for i, x in enumerate(FOLDS)}})
    t.round(4).to_csv(os.path.join(out, "follow_funnel.csv"), index=False)
    print(t.round(3).to_string(index=False))
    luck = float(at_least(np.array([x[1] for x in fake]), total))
    print("net profit on new half-years: real", round(total, 3), "scrambled 95th", round(float(np.quantile([x[1] for x in fake], .95)), 3), "luck p", round(luck, 4))
    n = NUMS[:, 13:].sum(axis=(1, 2))
    all_ = pd.DataFrame([{"signal": KINDS[k], "level": LEVELS[KINDS[k]][v], "bar_minutes": FRAMES[f], "hold_bars": HOLDS[h], "with_bitcoin_trend": trend, "hedged": hedge}
                         for k, v, f, h, trend, hedge in CELLS])
    all_["trades"], all_["average_before_costs"], all_["t"] = n, SUMS[:, 13:].sum(axis=(1, 2), dtype=float) / np.maximum(n, 1), t_weekly(SUMS[:, 13:].sum(axis=2, dtype=float))
    all_["cost"] = PAID[:, 13:].sum(axis=(1, 2), dtype=float) / np.maximum(n, 1)
    all_ = all_[all_.trades > 0]
    all_.round(6).to_csv(os.path.join(out, "follow_cells.csv"), index=False)
    res, on = [], (FOLDS[0] - START).days
    year = pd.date_range(START, periods=DAYS, freq="D").year.to_numpy()
    at = [(x - START).days for x in FOLDS] + [DAYS]
    for case in SLIP:
        x, used = np.zeros(DAYS), 0.0
        for b, z, c in zip(at, at[1:], chosen):
            for v in c:
                day, r = version(v, np.ones(WEEKS), case)
                m = (day >= b) & (day < z)
                x += np.bincount(day[m], r[m], DAYS) / len(COINS) / len(c)
                used += m.sum() * HOLDS[CELLS[v[1]][3]] * FRAMES[CELLS[v[1]][2]] / 1440 / len(COINS) / len(c) / (DAYS - on)
        steady = float(t_weekly(np.add.reduceat(x[on:], np.arange(0, DAYS - on, 7))))
        res.append({"case": case, "net": grow(x[on:]), "worst_drop": drop(x[on:]), **{str(y): grow(x[year == y]) for y in range(2023, 2027)}, "most_exposure": used, "weekly_t": steady})
    r = pd.DataFrame(res)
    r.round(4).to_csv(os.path.join(out, "follow_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    rows = [{"scored_from": FOLDS[f].strftime("%Y-%m"), **all_.loc[i][["signal", "level", "bar_minutes", "hold_bars", "with_bitcoin_trend", "hedged"]], "direction": "with the signal" if d > 0 else "against it",
             "exit": str(EXITS[e]), "filter": FILTERS[q], "sum_when_chosen": was} for f, c in enumerate(chosen) for was, i, d, e, q in c]
    pd.DataFrame(rows, columns=["scored_from", "signal", "level", "bar_minutes", "hold_bars", "with_bitcoin_trend", "hedged", "direction", "exit", "filter", "sum_when_chosen"]).round(4).to_csv(os.path.join(out, "follow_picks.csv"), index=False)
    print(pd.DataFrame(rows).to_string(index=False) if rows else "nothing chosen")
    checks = {"profit": bool((r.net > 0).all()), "beats bills on money in use": bool((r.net > .194 * r.most_exposure).all()), "not luck": luck < PASS_LUCK, "steady": bool(r.weekly_t[0] >= PASS_T)}
    print("PASS" if all(checks.values()) else "FAIL", checks)


if __name__ == "__main__":
    main()
