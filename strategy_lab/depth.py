"""Search signals in the order book: money resting within 1, 2 and 5% of the price. Method in DEPTH_METHOD.md.

Usage: python strategy_lab/depth.py DEPTH_DIR OUT_DIR PRICE_DIR... [closed]
DEPTH_DIR: one npz per coin with days and q[day, hour, 7]: mean money on the bid side within 1, 2, 5%, the same on the ask side, and the number of snapshots, from minutes 0 to 54.
PRICE_DIR: 1h and funding zips. "closed" applies OUT_DIR/depth_frozen.json once to the coins and the months kept closed, and searches nothing.
"""
import collections, hashlib, heapq, itertools, json, multiprocessing, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from neutral import drop, grow, t_weekly
from pilot_scan import _read

HERE = os.path.dirname(os.path.abspath(__file__))
START, SEARCH_END, END = (pd.Timestamp(x, tz="UTC") for x in ("2023-01-02", "2026-06-01", "2026-11-30"))     # three Mondays


def period(end):
    """The search sees nothing from SEARCH_END on; only the final test does."""
    global HOURS, WEEKS, FOLDS
    hour = lambda x: int((pd.Timestamp(x, tz="UTC") - START) / pd.Timedelta("1h"))
    HOURS = int((end - START) / pd.Timedelta("1h"))
    WEEKS, FOLDS = HOURS // 168, [hour(x) for x in ("2024-01-01", "2024-07-01", "2025-01-01", "2025-07-01", "2026-01-01")] + [HOURS]


period(SEARCH_END)
MAJORS, CLOSED_SHARE, TOP = set("BTC ETH SOL XRP BNB DOGE ADA LINK LTC AVAX DOT BCH".split()), 40, 60
SIGNALS = ("imbalance within 1%", "imbalance within 2%", "imbalance within 5%", "change of imbalance", "near against far", "thin book after a move")
LEVELS, SIDES, TRENDS = (1.5, 2.5), (1, -1), ("any", "own trend", "bitcoin trend")
LIMITS, STOPS, REWARDS = (4, 12, 24, 72), (1.0, 2.0), (1, 1.5, 2, 3)      # candles of one hour; stop in usual moves over the limit; target as a multiple of the stop
ENTRIES = list(itertools.product(range(len(SIGNALS)), range(2), SIDES, range(3), range(len(LIMITS))))
EXITS = list(itertools.product(range(2), range(4)))
VERSIONS = [(*e, *x) for e in ENTRIES for x in EXITS]
FEE, SLIP = .00055, (.0002, .0005, .0010)                                # the 10 largest coins, the next 30, the rest; twice that at a stop
RISK, LARGEST, BUFFER = .01, .10, .005
MIN_TRADES, MIN_T, BEST_WEEKS, COIN_SHARE, NEIGHBOURS, MOST = 200, 3.0, 5, .6, 2 / 3, 3
RUNS, PASS_LUCK, OPEN_T, FINAL_T, WORST_DROP = 1000, .05, 2.0, 1.65, -.35


def closed(coin):
    return coin not in MAJORS and int(hashlib.md5(("depth " + coin).encode()).hexdigest(), 16) % 100 < CLOSED_SHARE


def hourly(files, cols, names):
    d = pd.concat([_read(f).iloc[:, cols].set_axis(names, axis=1) for f in files])
    t = (pd.to_datetime(d.pop("t"), unit="ms", utc=True) - START) // pd.Timedelta("1h")
    return d.astype(float), t.to_numpy()


def load(args):
    """Prices, funding, depth and rank of one coin by hour."""
    coin, files, folder, rank = args
    d, t = hourly(sorted(files["1h"]), [0, 1, 2, 3, 4], [*"tohlc"])
    d.index = t
    d = d[~d.index.duplicated()].sort_index()
    d = d[(d.index >= -400) & (d.index < HOURS)]
    x = d.reindex(range(-400, HOURS + 1))
    f, t = hourly(sorted(files["fundingRate"]), [0, 2], ["t", "r"])
    paid = f.r.groupby(t).sum().reindex(range(-400, HOURS + 1)).fillna(0)
    q = np.full((HOURS + 401, 7), np.nan)
    path = os.path.join(folder, f"{coin}.npz")
    if os.path.exists(path):
        z = np.load(path)
        for day, v in zip(z["days"], z["q"]):
            k = int((pd.Timestamp(str(day), tz="UTC") - START) / pd.Timedelta("1h")) + 400
            if 0 <= k <= HOURS + 376:
                q[k:k + 24] = v
    month = (START + pd.to_timedelta(np.arange(-400, HOURS + 1), unit="h")).strftime("%Y-%m")
    return dict(o=x.o.to_numpy(), h=x.h.to_numpy(), l=x.l.to_numpy(), c=x.c.to_numpy(), paid=paid.to_numpy(), q=q, rank=pd.Series(month).map(rank).fillna(999).to_numpy())


def past(x, n, how, least=.6):
    """Rolling figure over the n hours before each hour."""
    return getattr(pd.Series(x).rolling(n, min_periods=int(n * least)), how)().shift().to_numpy()


def score(d):
    """Six signed scores at the close of every hour, from that hour's book and earlier ones."""
    q = np.where(d["q"][:, 6:] >= 20, d["q"][:, :6], np.nan)
    side = lambda j: (q[:, j] - q[:, j + 3]) / (q[:, j] + q[:, j + 3])
    z = lambda x: (x - past(x, 168, "mean")) / np.maximum(past(x, 168, "std"), 1e-9)
    im = [side(j) for j in range(3)]
    z1, z2, z5 = (z(x) for x in im)
    now = pd.Series(im[1]).rolling(3, min_periods=3).mean().to_numpy()
    before = pd.Series(im[1]).rolling(24, min_periods=16).mean().shift(3).to_numpy()
    change = (now - before) / np.maximum(past(now - before, 168, "std"), 1e-9)
    move = np.log(d["c"] / pd.Series(d["c"]).shift(3).to_numpy()) / (d["vol"] * 3 ** .5)
    thin = -z(np.log(q[:, 1] + q[:, 4]))
    far = z1 - z5
    return np.stack([z1, z2, z5, change, far / np.maximum(past(far, 168, "std"), 1e-9), np.where((np.abs(move) > .5) & (thin > 0), np.sign(move) * thin, 0.0)])


def outcome(d, at, side, limit, stop, reward, late=0):
    """Result before costs, exit hour and whether the stop was hit. The order is filled at the next hour's open. If one candle touches both levels, the stop counts."""
    into = at + 1 + late
    p0, k = d["o"][into], into[:, None] + np.arange(limit)
    s, g = stop[:, None], (stop * reward)[:, None]
    up, down = d["h"][k] / p0[:, None] - 1, d["l"][k] / p0[:, None] - 1
    bad, good = (down, up) if side > 0 else (-up, -down)
    a, b = bad <= -s, good > g
    i, j = np.where(a.any(axis=1), a.argmax(axis=1), limit), np.where(b.any(axis=1), b.argmax(axis=1), limit)
    hit, won = (i <= j) & (i < limit), (j < i)
    n = np.minimum(i, j)
    out = into + n
    open_ = side * (d["o"][np.minimum(out, len(d["o"]) - 1)] / p0 - 1)
    gross = np.where(hit, np.minimum(-stop, open_), np.where(won, stop * reward, open_))
    owed = d["owed"]
    return gross - side * (owed[out] - owed[into]) / p0, out, hit


def prepare(d, btc):
    d["vol"] = past(np.r_[np.nan, np.diff(np.log(d["c"]))], 168, "std")
    d["vol"] = np.r_[d["vol"][1:], np.nan]                                # with the hour that just closed
    d["owed"] = np.cumsum(d["paid"] * np.nan_to_num(d["o"]))
    trend = lambda c: np.sign(c / pd.Series(c).rolling(200, min_periods=150).mean().to_numpy() - 1)
    d["trend"] = np.stack([trend(d["c"]), trend(btc)])
    there = np.isfinite(d["o"]) & np.isfinite(d["c"])
    last = pd.Series(d["c"]).ffill().to_numpy()                           # if trading stops, an open trade ends at the last price
    for x in "ohlc":
        d[x] = np.where(there, d[x], last)
    there = there & np.r_[there[1:], False] & np.r_[there[2:], False, False]
    d["fine"] = there & (d["rank"] < TOP) & np.isfinite(d["vol"]) & (np.arange(len(there)) >= 400) & (np.arange(len(there)) < len(there) - 77)
    d["score"] = score(d)
    return d


def entries(d, e):
    """Hours at which one entry rule opens a trade, one at a time in each coin, and its side."""
    k, level, way, trend, limit = e
    s = np.nan_to_num(d["score"][k])
    side = np.sign(s) * way
    on = d["fine"] & (np.abs(s) >= LEVELS[level])
    if trend:
        on &= side == d["trend"][trend - 1]
    at, free = [], -1
    for t in np.flatnonzero(on):
        if t >= free:
            at.append(t)
            free = t + LIMITS[limit] + 1
    at = np.array(at, int)
    return at, side[at]


def trades(d, v, case="base"):
    """Entry hour, exit hour, size, result before costs and cost, both as a share of equity, for one version in one coin. Hours count from START."""
    e, (s, r) = v[:5], v[5:]
    at, side = entries(d, e)
    n, late = LIMITS[e[4]], int(case == "stress")
    stop = np.clip(STOPS[s] * d["vol"][at] * n ** .5, .004, .5)
    gross, out, hit = np.zeros(len(at)), np.zeros(len(at), int), np.zeros(len(at), bool)
    for w in (1, -1):
        m = side == w
        if m.any():
            gross[m], out[m], hit[m] = outcome(d, at[m], w, n, stop[m], REWARDS[r], late)
    slip = np.array(SLIP)[np.searchsorted((10, 40), d["rank"][at], side="right")] * (2 if late else 1)
    cost = 2 * FEE + slip * np.where(hit, 3, 2)
    z = np.minimum(LARGEST, RISK / (stop + BUFFER))
    return at + 1 + late - 400, out - 400, z, gross * z, cost * z, hit, side


def coin_table(j):
    """Weekly results of every version in one coin, and by half-year for the coin alone."""
    d, n = DATA[j], len(VERSIONS)
    g, c, num, late = (np.zeros((n, WEEKS), np.float32) for _ in range(4))
    for v, x in enumerate(VERSIONS):
        a, _, _, r, cost, _, _ = trades(d, x)
        if len(a):
            w = a // 168
            g[v], c[v], num[v] = (np.bincount(w, y, WEEKS)[:WEEKS] for y in (r, cost, np.ones(len(a))))
            a, _, _, r, cost, _, _ = trades(d, x, "stress")
            late[v] = np.bincount(np.minimum(a // 168, WEEKS - 1), r - cost, WEEKS)
    return g, c, num, late


def near(v):
    k, l, way, trend, n, s, r = VERSIONS[v]
    c = [(k, 1 - l, way, trend, n, s, r), (k, l, way, trend, n, 1 - s, r)] + [(k, l, way, q, n, s, r) for q in range(3) if q != trend] + [(k, l, way, trend, n + d, s, r) for d in (-1, 1)] + [(k, l, way, trend, n, s, r + d) for d in (-1, 1)]
    return [INDEX[x] for x in c if x in INDEX]


INDEX = {v: i for i, v in enumerate(VERSIONS)}
NEAR = [near(v) for v in range(len(VERSIONS))]


def setup():
    global G, C, N, LATE, BY_COIN, SPAN
    G, C, N, LATE = (np.zeros((len(VERSIONS), WEEKS)) for _ in range(4))
    SPAN = [f // 168 - 1 for f in FOLDS[:-1]] + [WEEKS]                    # a week is left out before each choice, so that no trade crosses it
    BY_COIN = np.zeros((len(SPAN), len(VERSIONS), len(DATA)), np.float32)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        for j, (g, c, n, late) in enumerate(ex.map(coin_table, range(len(DATA)))):
            G, C, N, LATE = G + g, C + c, N + n, LATE + late
            for f, w in enumerate(SPAN):
                BY_COIN[f, :, j] = np.where(n[:, :w].sum(axis=1) > 0, (g - c)[:, :w].sum(axis=1), np.nan)


def choose(sign, f):
    """The stages on results before fold f. Returns the counts and up to three versions of different signals."""
    w = SPAN[f]
    net = G[:, :w] * sign[:w] - C[:, :w]
    total, t, enough = net.sum(axis=1), t_weekly(net), N[:, :w].sum(axis=1) >= MIN_TRADES
    one = enough & (t >= MIN_T)
    two = one & (net[:, :w // 2].sum(axis=1) > 0) & (net[:, w // 2:].sum(axis=1) > 0)
    for v in np.flatnonzero(two):
        two[v] = np.sort(net[v])[:-BEST_WEEKS].sum() > 0
    if (sign == 1).all():                                                 # not possible with scrambled weeks, which only makes the luck check stricter
        two &= (LATE[:, :w].sum(axis=1) > 0) & (np.nanmean(np.where(np.isnan(BY_COIN[f]), np.nan, BY_COIN[f] > 0), axis=1) >= COIN_SHARE)
    three = [v for v in np.flatnonzero(two) if np.mean([total[q] > 0 for q in NEAR[v]]) >= NEIGHBOURS - 1e-9]
    ranked = sorted(((float(np.mean([t[v], *t[NEAR[v]]])), int(v)) for v in three), reverse=True)
    chosen, seen = [], set()
    for x, v in ranked:
        family = max(VERSIONS[v][0], 2)                                   # the three plain imbalances are nearly one signal
        if family not in seen and len(chosen) < MOST:
            seen.add(family)
            chosen.append(v)
    return (int(enough.sum()), int(one.sum()), int(two.sum()), len(three), len(chosen)), chosen


def funnel(sign):
    counts, picks, series = [], [], np.zeros(WEEKS)
    for f in range(len(FOLDS) - 1):
        c, chosen = choose(sign, f)
        counts.append(c)
        picks.append(chosen)
        a, b = FOLDS[f] // 168, FOLDS[f + 1] // 168
        for v in chosen:
            series[a:b] += (G[v, a:b] * sign[a:b] - C[v, a:b]) * scale(v, f) / len(chosen)
    return np.array(counts), picks, series[FOLDS[0] // 168:]


def book(v, case="base"):
    """All trades of one version in all coins."""
    if (v, case) not in BOOK:
        rows = [(*x, np.full(len(x[0]), j)) for j, d in enumerate(DATA) for x in [trades(d, VERSIONS[v], case)] if len(x[0])]
        BOOK[v, case] = [np.concatenate(z) for z in zip(*rows)]
    return BOOK[v, case]


BOOK, SCALE = {}, {}


def scale(v, f):
    """Makes the money in use stay within 1x in 99% of the hours of the year before fold f."""
    if (v, f) not in SCALE:
        a, b, z = book(v)[:3]
        end = FOLDS[f]
        m = (a >= end - 8760) & (a < end - 168)
        x = np.zeros(HOURS + 200)
        np.add.at(x, a[m], z[m])
        np.add.at(x, b[m] + 1, -z[m])
        SCALE[v, f] = float(min(1, 1 / max(np.quantile(np.cumsum(x)[max(end - 8760, 0):end - 168], .99), 1e-9)))
    return SCALE[v, f]


def run(seed):
    c, _, s = funnel(np.random.default_rng(seed).choice([-1.0, 1.0], WEEKS))
    return c.sum(axis=0), grow(s)


def account(plan, case):
    """Daily result of versions traded over (first hour, last hour, version, size), booked at the exit, never more than 1x of equity at once."""
    rows = []
    for a, b, v, k in plan:
        x = book(v, case)
        m = (x[0] >= a) & (x[0] < b)
        rows.append(np.column_stack([x[0], x[1], x[2] * k, x[3] * k, x[4] * k, x[5], x[6], x[7], np.full(len(x[0]), v)])[m])
    x = np.concatenate(rows) if rows else np.zeros((0, 9))
    x = x[np.lexsort((x[:, 7], x[:, 0]))]
    keep, now, used = np.zeros(len(x), bool), [], 0.0
    for i, r in enumerate(x):
        while now and now[0][0] < r[0]:
            used -= heapq.heappop(now)[1]
        if used + r[2] <= 1 + 1e-9:
            keep[i] = True
            used += r[2]
            heapq.heappush(now, (r[1], r[2]))
    d = x[keep]
    day = np.bincount(np.minimum(d[:, 1].astype(int) // 24, HOURS // 24 - 1), d[:, 3] - d[:, 4], HOURS // 24)
    return day, d, int((~keep).sum())


def report(plan, start):
    rows, year = [], (START + pd.to_timedelta(np.arange(HOURS // 24), unit="D")).year.to_numpy()
    for case in ("base", "stress"):
        day, d, skipped = account(plan, case)
        on = start // 24
        x, n = day[on:], max(len(d), 1)
        limit = np.array([LIMITS[VERSIONS[int(v)][4]] for v in d[:, 8]])
        time = ((d[:, 1] - d[:, 0]) >= limit) if len(d) else np.zeros(0, bool)
        stop = d[:, 5] > 0
        won = ~stop & ~time
        mid = lambda m: float(np.median((d[:, 1] - d[:, 0])[m] + 1)) if m.any() else np.nan
        rows.append({"case": case, "net": grow(x), "net_same_size": float(x.sum()), "before_costs": float(d[:, 3].sum()), "costs": float(d[:, 4].sum()), "worst_drop": drop(x), **{str(y): grow(x[year[on:] == y]) for y in range(2023, 2027) if (year[on:] == y).any()},
                     "weekly_t": float(t_weekly(np.add.reduceat(x, np.arange(0, len(x), 7)))), "trades": len(d), "won": float((d[:, 3] > d[:, 4]).sum() / n), "by_target": float(won.sum() / n), "by_stop": float(stop.sum() / n), "by_time": float(time.sum() / n),
                     "candles_to_target": mid(won), "candles_to_stop": mid(stop), "average_exposure": float((d[:, 2] * (d[:, 1] - d[:, 0] + 1)).sum() / (HOURS - start)), "skipped": skipped})
    return pd.DataFrame(rows)


def name(v):
    k, l, way, trend, n, s, r = VERSIONS[v]
    return {"signal": SIGNALS[k], "level": LEVELS[l], "direction": "with" if way > 0 else "against", "trend": TRENDS[trend], "candle_limit": LIMITS[n], "stop_in_usual_moves": STOPS[s], "reward_to_risk": REWARDS[r]}


def load_all(depth, folders, sides):
    u = pd.read_csv(os.path.join(HERE, "neutral_universe.csv"), keep_default_na=False)
    u = u[(u.month >= "2023-01") & (u["rank"] < TOP)]
    coins = [c for c in sorted(set(u.coin)) if closed(c) in sides]
    files, seen = collections.defaultdict(lambda: collections.defaultdict(list)), set()
    for d in folders:
        for n in os.listdir(d):
            m = re.match(r"(.+)USDT-(1h|fundingRate)-(\d{4}-\d\d)\.zip$", n)
            if m and n not in seen and "2022-12" <= m[3] <= "2026-11" and (m[1] in coins or m[1] == "BTC"):
                seen.add(n)
                files[m[1]][m[2]].append(os.path.join(d, n))
    lost = [c for c in coins if not files[c]["1h"] or not files[c]["fundingRate"] or not os.path.exists(os.path.join(depth, f"{c}.npz"))]
    print("coins", len(coins), "| without prices, funding or depth:", lost, flush=True)
    coins = [c for c in coins if c not in lost]
    jobs = [(c, dict(files[c]), depth, dict(zip(u.month[u.coin == c], u["rank"][u.coin == c]))) for c in coins]
    with ProcessPoolExecutor(4) as ex:
        data = list(ex.map(load, jobs, chunksize=4))
        btc = data[coins.index("BTC")] if "BTC" in coins else load(("BTC", dict(files["BTC"]), depth, {}))
        return coins, list(ex.map(prepare, data, itertools.repeat(btc["c"]), chunksize=4)), lost


def main():
    global DATA
    args = [a for a in sys.argv[1:] if a != "closed"]
    depth, out, side = args[0], args[1], "closed" in sys.argv
    frozen = os.path.join(out, "depth_frozen.json")
    if side:
        period(END)
        f = json.load(open(frozen))
        assert all(name(v)[k] == x for v, w in zip(f["versions"], f["names"]) for k, x in w.items()), "not the frozen versions"
        coins, every, lost = load_all(depth, args[2:], (True, False))
        assert not lost, "data is missing: nothing was scored"
        parts = []
        for what, data, start in (("closed coins, 2023 on", [d for c, d in zip(coins, every) if closed(c)], 0), ("all coins, June 2026 on", every, int((SEARCH_END - START) / pd.Timedelta("1h")))):
            DATA = data
            BOOK.clear()
            parts.append(report([(start, HOURS, v, k) for v, k in zip(f["versions"], f["sizes"])], start).assign(run=what))
        r = pd.concat(parts)
        r.insert(0, "run", r.pop("run"))
        r.round(4).to_csv(os.path.join(out, "depth_closed_results.csv"), index=False)
        print(r.round(3).to_string(index=False))
        checks = {"profit on closed coins": bool((parts[0].net > 0).all()), "profit in closed months": bool((parts[1].net > 0).all()), "steady": bool(parts[0].weekly_t[0] >= FINAL_T), "worst drop": bool(r.worst_drop.min() >= WORST_DROP)}
        print("PASS" if all(checks.values()) else "FAIL", checks)
        return
    coins, DATA, lost = load_all(depth, args[2:], (False,))
    if os.path.exists(frozen):
        os.remove(frozen)
    setup()
    n = N.sum(axis=1)
    table = pd.DataFrame([name(v) for v in range(len(VERSIONS))]).assign(trades=n.astype(int), before_costs=G.sum(axis=1), costs=C.sum(axis=1), net=(G - C).sum(axis=1), net_stress=LATE.sum(axis=1), weekly_t_before_costs=t_weekly(G), weekly_t=t_weekly(G - C))
    table.round(4).to_csv(os.path.join(out, "depth_versions.csv"), index=False)
    print("versions", len(table), "| profit before costs", int((table.before_costs > 0).sum()), "| after costs", int((table.net > 0).sum()), "| before costs above costs with t of 3", int(((table.net > 0) & (table.weekly_t_before_costs >= 3)).sum()), flush=True)
    counts, picks, series = funnel(np.ones(WEEKS))
    plan = [(FOLDS[f], FOLDS[f + 1], v, scale(v, f) / len(c)) for f, c in enumerate(picks) for v in c]
    forward = report(plan, FOLDS[0])
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        fake = list(ex.map(run, range(RUNS), chunksize=10))
    null, nets = np.array([x[0] for x in fake]), np.array([x[1] for x in fake])
    luck = float((1 + (nets >= min(grow(series), forward.net[0])).sum()) / (1 + RUNS))
    t = pd.DataFrame({"stage": ["enough trades", "1 edge after costs", "2 breadth", "3 neighbours", "4 traded"], "real": counts.sum(axis=0), "scrambled_median": np.median(null, axis=0), "scrambled_95th": np.quantile(null, .95, axis=0),
                      **{str((START + pd.Timedelta(hours=h)).date())[:7]: counts[i] for i, h in enumerate(FOLDS[:-1])}})
    t.round(3).to_csv(os.path.join(out, "depth_funnel.csv"), index=False)
    print(t.round(2).to_string(index=False))
    rows = [{"scored_from": str((START + pd.Timedelta(hours=a)).date()), **name(v), "size": k} for a, _, v, k in plan]
    pd.DataFrame(rows).round(4).to_csv(os.path.join(out, "depth_picks.csv"), index=False)
    print(pd.DataFrame(rows).round(3).to_string(index=False) if rows else "nothing chosen")
    print("luck p", round(luck, 4), "| scrambled 95th", round(float(np.quantile(nets, .95)), 3))
    checks = {"half-year choices made money": bool((forward.net > 0).all()), "steady": bool(forward.weekly_t[0] >= OPEN_T), "not luck": luck < PASS_LUCK, "worst drop": bool(forward.worst_drop[0] >= WORST_DROP)}
    _, last = choose(np.ones(WEEKS), len(FOLDS) - 1)
    res = [forward.assign(run="chosen each half-year, 2024 on")]
    if last:
        sizes = [scale(v, len(FOLDS) - 1) / len(last) for v in last]
        res.append(report([(0, HOURS, v, k) for v, k in zip(last, sizes)], 0).assign(run="last choice on all search coins"))
    checks["a version to freeze"] = bool(last)
    r = pd.concat(res)
    r.insert(0, "run", r.pop("run"))
    r.round(4).to_csv(os.path.join(out, "depth_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    go = all(checks.values())
    print("GO TO THE CLOSED COINS" if go else "STOP HERE", checks)
    if go:
        json.dump({"versions": last, "sizes": sizes, "names": [name(v) for v in last]}, open(frozen, "w"), indent=1)


if __name__ == "__main__":
    main()
