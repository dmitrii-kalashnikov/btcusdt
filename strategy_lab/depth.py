"""Search signals in the order book: money resting within 1, 2 and 5% of the price. Method in DEPTH_METHOD.md.

Usage: python strategy_lab/depth.py DEPTH_DIR OUT_DIR PRICE_DIR... [closed]
DEPTH_DIR: expected.json with the days the archive offers for each coin, and one npz per coin with days and q[day, hour, 7]: mean money on the bid side within 1, 2, 5%, the same on the ask side, and the number of snapshots, from minutes 0 to 54.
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

LEAD = 384                                                               # 16 days before START, for the averages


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
LIMITS, STOPS, REWARDS = (4, 12, 24, 72), (0.5, 1.0), (1, 1.5, 2, 3)      # candles of one hour; stop in usual moves over the limit; target as a multiple of the stop
ENTRIES = list(itertools.product(range(len(SIGNALS)), range(2), SIDES, range(3), range(len(LIMITS))))
EXITS = list(itertools.product(range(2), range(4)))
VERSIONS = [(*e, *x) for e in ENTRIES for x in EXITS]
FEE, SLIP = .00055, (.0002, .0005, .0010)                                # the 10 largest coins, the next 30, the rest; twice that at a stop
RISK, LARGEST, BUFFER = .01, .10, .005
MIN_TRADES, MIN_T, BEST_WEEKS, COIN_SHARE, NEIGHBOURS, MOST = 200, 3.0, 5, .6, 2 / 3, 3
MOVES = range(9, 9 + 6 * 20, 6)                                          # weeks by which the books are moved against the prices
OPEN_T, FINAL_T, WORST_DROP = 2.0, 1.65, -.35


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
    d = d[(d.index >= -LEAD) & (d.index < HOURS)]
    x = d.reindex(range(-LEAD, HOURS + 1))
    f, t = hourly(sorted(files["fundingRate"]), [0, 2], ["t", "r"])
    paid = f.r.groupby(t).sum().reindex(range(-LEAD, HOURS + 1)).fillna(0)
    q = np.full((HOURS + LEAD + 1, 7), np.nan)
    path = os.path.join(folder, f"{coin}.npz")
    if os.path.exists(path):
        z = np.load(path)
        for day, v in zip(z["days"], z["q"]):
            k = int((pd.Timestamp(str(day), tz="UTC") - START) / pd.Timedelta("1h")) + LEAD
            if 0 <= k <= HOURS + LEAD - 24:
                q[k:k + 24] = v
    month = (START + pd.to_timedelta(np.arange(-LEAD, HOURS + 1), unit="h")).strftime("%Y-%m")
    return dict(o=x.o.to_numpy(), h=x.h.to_numpy(), l=x.l.to_numpy(), c=x.c.to_numpy(), paid=paid.to_numpy(), q=q, rank=pd.Series(month).map(rank).fillna(999).to_numpy())


def past(x, n, how, least=.6):
    """Rolling figure over the n hours before each hour."""
    return getattr(pd.Series(x).rolling(n, min_periods=int(n * least)), how)().shift().to_numpy()


def moved(q, weeks):
    """The coin's own books, moved in a circle by whole days against its prices. Everything about the books stays, except what they knew about these prices."""
    whole = q[:len(q) // 24 * 24].reshape(-1, 24, q.shape[1])
    there = np.flatnonzero(np.isfinite(whole).any(axis=(1, 2)))
    n = len(there)
    k = 7 * weeks % n if n else 0
    if min(k, n - k) < 14:                                                # a coin with a short history
        k = n // 2
    out = np.full_like(whole, np.nan)
    out[there] = whole[np.roll(there, k)]
    return np.r_[out.reshape(-1, q.shape[1]), np.full((len(q) % 24, q.shape[1]), np.nan)]


def score(d, weeks=0):
    """Six signed scores at the close of every hour, from that hour's book and earlier ones."""
    q = moved(d["q"], weeks) if weeks else d["q"]
    q = np.where(q[:, 6:] >= 20, q[:, :6], np.nan)
    side = lambda j: (q[:, j] - q[:, j + 3]) / (q[:, j] + q[:, j + 3])
    z = lambda x: (x - past(x, 168, "mean")) / np.maximum(past(x, 168, "std"), 1e-9)
    im = [side(j) for j in range(3)]
    z1, z2, z5 = (z(x) for x in im)
    now = pd.Series(im[1]).rolling(3, min_periods=3).mean().to_numpy()
    before = pd.Series(im[1]).rolling(24, min_periods=16).mean().shift(3).to_numpy()
    change = (now - before) / np.maximum(past(now - before, 168, "std"), 1e-9)
    thin = -z(np.log(q[:, 1] + q[:, 4]))
    far = z1 - z5
    return np.stack([z1, z2, z5, change, far / np.maximum(past(far, 168, "std"), 1e-9), np.where((np.abs(d["move"]) > .5) & (thin > 0), np.sign(d["move"]) * thin, 0.0)])


def price_twin(d, like):
    """Scores made only from the price move of the last 3 hours, as strong as often as the real ones, with the sign that goes with them. Only for a report."""
    out, m = np.zeros_like(like), np.where(d["fine"], np.nan_to_num(d["move"]), 0)
    for k, x in enumerate(np.where(d["fine"], np.nan_to_num(like), 0)):
        sign = np.sign((x * m).sum()) or 1
        for level in LEVELS:                                              # the higher level last, so that it stays
            n = int((np.abs(x) >= level).sum())
            if n:
                out[k][np.argsort(-np.abs(m))[:n]] = level
        out[k] *= np.sign(m) * sign
    return out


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
    d["fine"] = there & (d["rank"] < TOP) & np.isfinite(d["vol"]) & (np.arange(len(there)) >= LEAD) & (np.arange(len(there)) < len(there) - max(LIMITS) - 5)
    d["move"] = np.log(d["c"] / pd.Series(d["c"]).shift(3).to_numpy()) / (d["vol"] * 3 ** .5)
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
    return at + 1 + late - LEAD, out - LEAD, z, gross * z, cost * z, hit, side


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
    SPAN = [f // 168 + -max(LIMITS) // 168 for f in FOLDS[:-1]] + [WEEKS]      # as many weeks as the longest trade are left out before each choice, so that no trade crosses it
    BY_COIN = np.zeros((len(SPAN), len(VERSIONS), len(DATA)), np.float32)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        for j, (g, c, n, late) in enumerate(ex.map(coin_table, range(len(DATA)))):
            G, C, N, LATE = G + g, C + c, N + n, LATE + late
            for f, w in enumerate(SPAN):
                BY_COIN[f, :, j] = np.where(n[:, :w].sum(axis=1) > 0, (g - c)[:, :w].sum(axis=1), np.nan)


def choose(f):
    """The stages on results before fold f. Returns the counts and up to three versions of different signals."""
    w = SPAN[f]
    net = G[:, :w] - C[:, :w]
    total, t, enough = net.sum(axis=1), t_weekly(net), N[:, :w].sum(axis=1) >= MIN_TRADES
    one = enough & (t >= max(2, MIN_T * (w / WEEKS) ** .5))                # an edge of the same size shows a lower t in a shorter history
    two = one & (net[:, :w // 2].sum(axis=1) > 0) & (net[:, w // 2:].sum(axis=1) > 0)
    for v in np.flatnonzero(two):
        two[v] = np.sort(net[v])[:-BEST_WEEKS].sum() > 0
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


def funnel():
    counts, plan = [], []
    for f in range(len(FOLDS) - 1):
        c, chosen = choose(f)
        counts.append(c)
        plan += [(FOLDS[f], FOLDS[f + 1], v, scale(v, f) / len(chosen)) for v in chosen]
    return np.array(counts), plan


def new_score(job):
    j, weeks = job
    return price_twin(DATA[j], REAL[j]) if weeks is None else score(DATA[j], weeks) if weeks else REAL[j]


def world(data, weeks=0):
    """Uses these coins with their books moved by some weeks (0: the real books, None: a price move instead of the book)."""
    global DATA, REAL
    if [id(d) for d in data] != [id(d) for d in DATA]:
        DATA, REAL = data, [d["score"] for d in data]
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        for d, x in zip(DATA, ex.map(new_score, [(j, weeks) for j in range(len(DATA))], chunksize=4)):
            d["score"] = x
    BOOK.clear()
    SCALE.clear()


DATA, REAL = [], []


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


def by_week(plan, start, case="base"):
    x = account(plan, case)[0][start // 24:]
    return np.add.reduceat(x, np.arange(0, len(x), 7))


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
    offered = json.load(open(os.path.join(depth, "expected.json")))
    for c in set(coins) - set(lost):                                      # every day the archive offers must be here, with its prices and funding
        z = np.load(os.path.join(depth, f"{c}.npz"))
        mine = set(u.month[u.coin == c])
        want = {d for d in offered[c] if d[:7] in mine}
        have = {k: {re.search(r"(\d{4}-\d\d)\.zip$", n)[1] for n in files[c][k]} for k in ("1h", "fundingRate")}
        if want != {str(x) for x in z["days"]} or any({d[:7] for d in want} - x for x in have.values()):
            lost.append(c)
    print("coins", len(coins), "| with something missing:", lost, flush=True)
    coins = [c for c in coins if c not in lost]
    jobs = [(c, dict(files[c]), depth, dict(zip(u.month[u.coin == c], u["rank"][u.coin == c]))) for c in coins]
    with ProcessPoolExecutor(4) as ex:
        data = list(ex.map(load, jobs, chunksize=4))
        btc = data[coins.index("BTC")] if "BTC" in coins else load(("BTC", dict(files["BTC"]), depth, {}))
        return coins, list(ex.map(prepare, data, itertools.repeat(btc["c"]), chunksize=4)), lost


def final(depth, out, folders):
    period(END)
    f, results = json.load(open(os.path.join(out, "depth_frozen.json"))), os.path.join(out, "depth_closed_results.csv")
    assert not os.path.exists(results), "the final test was already run"
    assert f["program"] == fingerprint(), "the program changed after the versions were frozen"
    assert [name(v) for v in f["versions"]] == f["names"], "not the frozen versions"
    coins, every, lost = load_all(depth, folders, (True, False))
    assert not lost, "data is missing: nothing was scored"
    checks, parts, late = {}, [], int((SEARCH_END - START) / pd.Timedelta("1h"))
    for what, data, start in (("closed coins, 2023 on", [d for c, d in zip(coins, every) if closed(c)], 0), ("all coins, June 2026 on", every, late)):
        plan = [(start, HOURS, v, k) for v, k in zip(f["versions"], f["sizes"])]
        world(data)
        real = report(plan, start)
        weekly = {case: by_week(plan, start, case) for case in ("base", "stress")}
        twins = {"base": [], "stress": []}
        for m in MOVES:
            world(data, m)
            for case in twins:
                twins[case].append(by_week(plan, start, case))
        above = {case: weekly[case] - np.mean(twins[case], axis=0) for case in twins}
        world(data, None)
        price = report(plan, start)
        world(data)
        real["above_moved_books"] = [float(above[c].sum()) for c in real.case]
        real["t_above_moved_books"] = [float(t_weekly(above[c])) for c in real.case]
        parts += [real.assign(run=what), price.assign(run=what + ", price move instead of the book")]
        checks[what + ": profit"] = bool((real.net > 0).all())
        checks[what + ": above moved books"] = bool((real.above_moved_books > 0).all())
        checks[what + ": worst drop"] = bool(real.worst_drop[0] >= WORST_DROP)
        if not start:
            checks["steady"] = bool(real.weekly_t[0] >= FINAL_T and real.t_above_moved_books[0] >= FINAL_T)
    r = pd.concat(parts)
    r.insert(0, "run", r.pop("run"))
    r.round(4).to_csv(results, index=False)
    print(r.round(3).to_string(index=False))
    print("PASS" if all(checks.values()) else "FAIL", checks)


def fingerprint():
    return hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()


def main():
    args = [a for a in sys.argv[1:] if a != "closed"]
    depth, out = args[:2]
    if "closed" in sys.argv:
        return final(depth, out, args[2:])
    frozen = os.path.join(out, "depth_frozen.json")
    if os.path.exists(frozen):
        os.remove(frozen)
    coins, data, lost = load_all(depth, args[2:], (False,))
    world(data)
    back = lambda d, n: np.log(d["c"] / pd.Series(d["c"]).shift(n).to_numpy())
    same = lambda x, y: float(np.corrcoef(*np.stack([x, y])[:, np.isfinite(x) & np.isfinite(y)])[0, 1])
    pd.DataFrame({f"past {n}h": [np.nanmean([same(np.where(d["fine"], d["score"][k], np.nan), back(d, n)) for d in DATA if d["fine"].sum() > 500]) for k in range(len(SIGNALS))] for n in (1, 3, 24)}, index=SIGNALS).round(3).pipe(lambda x: print("score against the past move\n", x))
    setup()
    n = N.sum(axis=1)
    table = pd.DataFrame([name(v) for v in range(len(VERSIONS))]).assign(trades=n.astype(int), before_costs=G.sum(axis=1), costs=C.sum(axis=1), net=(G - C).sum(axis=1), net_stress=LATE.sum(axis=1), weekly_t_before_costs=t_weekly(G), weekly_t=t_weekly(G - C))
    table.round(4).to_csv(os.path.join(out, "depth_versions.csv"), index=False)
    print("versions", len(table), "| profit before costs", int((table.before_costs > 0).sum()), "| after costs", int((table.net > 0).sum()), "| after costs with t of 3 before costs", int(((table.net > 0) & (table.weekly_t_before_costs >= 3)).sum()), flush=True)
    counts, plan = funnel()
    forward = report(plan, FOLDS[0])
    t = pd.DataFrame({"stage": ["enough trades", "1 edge after costs", "2 breadth", "3 neighbours", "4 traded"], "all": counts.sum(axis=0), **{str((START + pd.Timedelta(hours=h)).date())[:7]: counts[i] for i, h in enumerate(FOLDS[:-1])}})
    t.to_csv(os.path.join(out, "depth_funnel.csv"), index=False)
    print(t.to_string(index=False))
    rows = [{"scored_from": str((START + pd.Timedelta(hours=a)).date()), **name(v), "size": k} for a, _, v, k in plan]
    pd.DataFrame(rows).round(4).to_csv(os.path.join(out, "depth_picks.csv"), index=False)
    print(pd.DataFrame(rows).round(3).to_string(index=False) if rows else "nothing chosen", flush=True)
    checks = {"half-year choices made money": bool((forward.net > 0).all()), "steady": bool(forward.weekly_t[0] >= OPEN_T), "worst drop": bool(forward.worst_drop[0] >= WORST_DROP)}
    _, last = choose(len(FOLDS) - 1)
    res = [forward.assign(run="chosen each half-year, 2024 on")]
    if last:
        sizes = [scale(v, len(FOLDS) - 1) / len(last) for v in last]
        res.append(report([(0, HOURS, v, k) for v, k in zip(last, sizes)], 0).assign(run="last choice on all search coins"))
    checks["a version to freeze"] = bool(last)
    if plan:
        world(data, None)
        res.append(report(plan, FOLDS[0]).assign(run="half-year choices, price move instead of the book"))
    if all(checks.values()):                                              # the slow check only if all others hold
        nets = []
        for m in MOVES:
            world(data, m)
            setup()
            nets.append(report(funnel()[1], FOLDS[0]).net_same_size[0])
            print("books moved by", m, "weeks:", round(float(nets[-1]), 3), flush=True)
        checks["above all searches on moved books"] = bool(forward.net_same_size[0] > max(nets))
        pd.DataFrame({"weeks": list(MOVES), "net_same_size": nets}).round(4).to_csv(os.path.join(out, "depth_moved_books.csv"), index=False)
    r = pd.concat(res)
    r.insert(0, "run", r.pop("run"))
    r.round(4).to_csv(os.path.join(out, "depth_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    go = all(checks.values())
    print("GO TO THE CLOSED COINS" if go else "STOP HERE", checks)
    if go:
        json.dump({"versions": last, "sizes": sizes, "names": [name(v) for v in last], "program": fingerprint()}, open(frozen, "w"), indent=1)


if __name__ == "__main__":
    main()
