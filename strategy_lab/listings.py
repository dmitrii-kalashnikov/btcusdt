"""Search the first 60 days after a coin's perpetual is listed. Method in LISTINGS_METHOD.md.

Usage: python strategy_lab/listings.py HOURLY_DIR PRICE_DIR OUT_DIR [closed]
HOURLY_DIR: 1h zips of the listings. PRICE_DIR: funding zips of every coin and 1h zips of bitcoin.
"closed" runs the frozen picks in listings_picks.csv once on the listings kept closed, and searches nothing.
"""
import glob, itertools, multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from neutral import FOLDS, PASS_T, drop, grow, t_weekly
from pilot_scan import _read

HERE = os.path.dirname(os.path.abspath(__file__))
START, END = pd.Timestamp("2021-01-04", tz="UTC"), pd.Timestamp("2026-11-30", tz="UTC")                    # two Mondays
HOURS, LIFE = int((END - START) / pd.Timedelta("1h")), 24 * 62
AGES, HOLDS, STOPS = (4, 24, 72, 168, 336, 720), (1, 3, 7, 14, 30), (None, .25, .50)                       # hours after listing; days; adverse move of the coin
WHEN = ("always", "up since listing", "down since listing", "up 30% or more", "down 30% or more", "funding negative", "funding high", "takers buy", "takers sell",
        "bitcoin up", "bitcoin down", "was on spot before", "new to Binance")
FEE, SLIP, BTC_SLIP = .00055, {"base": (.0030, .0020), "stress": (.0060, .0040)}, {"base": .0002, "stress": .0004}      # coin: first 24 hours, later
SHAPES = list(itertools.product(range(len(AGES)), range(len(HOLDS)), range(2), range(len(STOPS)), (1, -1)))              # age, hold, hedged, stop, side
CELLS = [(s, c) for s in range(len(SHAPES)) for c in range(len(WHEN))]
MIN_EVENTS, MIN_T, COST_TIMES, TWIN_T, BEST, NEIGHBOURS, MOST = 40, 3.0, 2.0, 3.0, 5, 2 / 3, 3
SIZE, RUNS, PASS_LUCK = .10, 1000, .05                                    # largest share of equity in one trade, both legs counted


def bars(files):
    d = pd.concat([_read(f).iloc[:, [0, 1, 4, 7, 10]].set_axis(["t", "open", "close", "volume", "buy"], axis=1) for f in sorted(files)]).astype(float)
    d.index = ((pd.to_datetime(d.pop("t"), unit="ms", utc=True) - START) / pd.Timedelta("1h")).astype(int)
    d = d[~d.index.duplicated()].sort_index()
    return d[(d.index >= 0) & (d.index < HOURS)]


def rates(files):
    d = pd.concat([_read(f).iloc[:, [0, 2]].set_axis(["t", "r"], axis=1) for f in sorted(files)])
    return d.r.astype(float).groupby(((pd.to_datetime(d.t, unit="ms", utc=True) - START) // pd.Timedelta("1h")).to_numpy()).sum()


def load(hourly, price, listed):
    """One row per listing. Column k of the arrays is k hours after its first bar; prices stay at the last close after a delisting."""
    b = bars(glob.glob(f"{price}/BTCUSDT-1h-*.zip")).reindex(range(HOURS + 1))
    b["open"] = b.open.fillna(b.close.shift()).ffill()
    btc = b.open.to_numpy(), rates(glob.glob(f"{price}/BTCUSDT-fundingRate-*.zip")).reindex(range(HOURS + 1)).fillna(0).to_numpy(), b.close.ffill().to_numpy()
    rows, keep = [], []
    for r in listed.itertuples():
        files = glob.glob(f"{hourly}/{glob.escape(r.coin)}USDT-1h-*.zip")
        d = bars(files) if files else pd.DataFrame()
        if not len(d) or not (d.volume > 0).any():
            continue
        d = d.loc[d.index[d.volume > 0][0]:d.index[d.volume > 0][-1]]
        first, last = d.index[0], d.index[-1]
        if first + 24 >= HOURS:
            continue
        x = d.reindex(range(first, first + LIFE))
        close = x.close.ffill()
        f = rates(glob.glob(f"{price}/{glob.escape(r.coin)}USDT-fundingRate-*.zip")).reindex(x.index).fillna(0).where(x.index <= last, 0)
        rows.append((x.open.fillna(close.shift()).to_numpy(), close.to_numpy(), f.to_numpy(), x.volume.fillna(0).to_numpy(), x.buy.fillna(0).to_numpy(), first, last - first))
        keep.append((r.coin, r.spot_since))
    e = {k: np.stack([r[i] for r in rows]) for i, k in enumerate(("open", "close", "funding", "volume", "buy", "first", "life"))}
    e["coin"], e["btc_open"], e["btc_funding"], e["btc_close"] = np.array([k[0] for k in keep]), btc[0], btc[1], btc[2]
    spot = pd.to_datetime(pd.Series([k[1] for k in keep]).replace("", None), utc=True)
    e["on_spot"] = (spot <= START + pd.to_timedelta(e["first"], unit="h") - pd.Timedelta("7D")).to_numpy()
    return e


def conditions(e, a):
    """Which listings meet each condition, from bars closed when the coin is AGES[a] hours old."""
    n, now = AGES[a], e["first"] + AGES[a]
    move = e["close"][:, n - 1] / e["close"][:, 0] - 1
    part = slice(max(0, n - 24), n)
    paid = e["funding"][:, max(0, n - 24) + 1:n + 1].sum(axis=1)                                             # settled up to and with this hour
    buying = e["buy"][:, part].sum(axis=1) / np.maximum(e["volume"][:, part].sum(axis=1), 1e-9)
    c = pd.Series(e["btc_close"])
    up = (c > c.rolling(1200, min_periods=240).mean()).to_numpy()[np.clip(now - 1, 0, None)]
    return np.stack([np.ones(len(now), bool), move > 0, move < 0, move >= .3, move <= -.3, paid < 0, paid > .001, buying > .5, buying < .5, up, ~up, e["on_spot"], ~e["on_spot"]])


def trades(shape, e, grid, case="base"):
    """Result before costs of a trade in every listing, split at the hours in grid, as a share of the coin's notional; then cost, first and last hour, and whether it is possible."""
    a, h, hedged, stop, side = shape
    wait = 1 if case == "base" else 2
    into, n = AGES[a] + wait, np.arange(len(e["first"]))
    out = np.full(len(n), into + 24 * HOLDS[h])
    price, close = e["open"], e["close"]
    p0 = price[n, into]
    if STOPS[stop]:
        path = side * (close[:, into:out[0]] / p0[:, None] - 1) <= -STOPS[stop]
        hit = path.any(axis=1)
        out = np.where(hit, np.minimum(into + path.argmax(axis=1) + wait, out), out)
    begin, end = e["first"] + into, np.minimum(e["first"] + out, HOURS)
    marks = np.clip(grid[None, :], begin[:, None], end[:, None])
    k = marks - e["first"][:, None]
    owed = np.cumsum(e["funding"] * price, axis=1)
    value = side * (np.take_along_axis(price, k, 1) - np.take_along_axis(owed, k, 1)) / p0[:, None]
    if hedged:
        o = e["btc_open"]
        owed = np.cumsum(e["btc_funding"] * o)
        value = value - side * (o[marks] - owed[marks]) / o[begin][:, None]
    slip = SLIP[case]
    cost = 2 * FEE + slip[int(into > 24)] + slip[1] + hedged * 2 * (FEE + BTC_SLIP[case])
    return np.diff(value, axis=1), cost, begin, end, (e["life"] > into) & (begin < HOURS - 24) & np.isfinite(p0)


def one_shape(s):
    x, cost, begin, end, ok = trades(SHAPES[s], E, WEEKS)
    return np.where(ok[:, None], np.nan_to_num(x), 0).astype(np.float32), cost, begin, end, ok


def neighbours(i):
    s, c = CELLS[i]
    a, h, hedged, stop, side = SHAPES[s]
    near = [(a + d, h, hedged, stop, side) for d in (-1, 1)] + [(a, h + d, hedged, stop, side) for d in (-1, 1)] + [(a, h, 1 - hedged, stop, side)] + [(a, h, hedged, stop + d, side) for d in (-1, 1)]
    return [SHAPES.index(x) * len(WHEN) + c for x in near if x in INDEX]


INDEX = set(SHAPES)
NEAR = [neighbours(i) for i in range(len(CELLS))]
TWIN = np.array([SHAPES.index((*SHAPES[s][:2], 1, *SHAPES[s][3:])) * len(WHEN) + c for s, c in CELLS])
HEDGED = np.array([SHAPES[s][2] for s, _ in CELLS]).astype(bool)


def setup(e):
    """Weekly results of every cell. RESULT: shape x listing x week. MET: age x condition x listing."""
    global E, WEEKS, RESULT, PAY, BEGIN, STOP, OK, MET, SUMS, PAID, COUNT, HALF, SPANS
    E, WEEKS = e, np.arange(0, HOURS + 1, 168)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        got = list(ex.map(one_shape, range(len(SHAPES)), chunksize=8))
    RESULT, PAY, BEGIN, STOP, OK = (np.stack([g[i] for g in got]) for i in range(5))
    MET = np.stack([conditions(e, a) for a in range(len(AGES))])
    HALF = np.array([sum(c.encode()) % 2 for c in e["coin"]])
    n = len(WEEKS) - 1
    SUMS, PAID, COUNT = (np.zeros((len(CELLS), n)) for _ in range(3))
    for s in range(len(SHAPES)):
        use = (MET[SHAPES[s][0]] & OK[s]).astype(np.float32)
        at = np.eye(n, dtype=np.float32)[np.minimum(BEGIN[s] // 168, n - 1)]                                 # costs are booked in the week of the entry
        k = slice(s * len(WHEN), (s + 1) * len(WHEN))
        SUMS[k], COUNT[k] = use @ RESULT[s], use @ at
        PAID[k] = COUNT[k] * PAY[s]
    SPANS = [int((f - START) / pd.Timedelta("1h")) for f in FOLDS] + [HOURS]


def size(i, before):
    """Share of equity per trade: 10%, or less if more than ten were open at once in the year before."""
    s, c = CELLS[i]
    m = MET[SHAPES[s][0]][c] & OK[s] & (BEGIN[s] >= before - 8760) & (BEGIN[s] < before)
    t = np.concatenate([np.column_stack([BEGIN[s][m], np.ones(m.sum())]), np.column_stack([STOP[s][m], -np.ones(m.sum())])])
    most = np.cumsum(t[np.lexsort((t[:, 1], t[:, 0])), 1]).max() if len(t) else 0
    return min(SIZE, 1 / max(most, 1))


def legs(i):
    return 1 + SHAPES[CELLS[i][0]][2]


def funnel(sign):
    """The whole search with every week's results before costs multiplied by sign."""
    counts, chosen_all, series = [], [], np.zeros(len(WEEKS) - 1)
    signed = SUMS * sign
    for f, (a, b) in enumerate(zip(SPANS, SPANS[1:])):
        w = a // 168                                                        # whole weeks before the choice
        g, c = signed[:, :w], PAID[:, :w]
        total, paid = g.sum(axis=1), c.sum(axis=1)
        enough = COUNT[:, :w].sum(axis=1) >= MIN_EVENTS
        t = t_weekly(g)
        one = np.flatnonzero(enough & (t >= MIN_T) & (total >= COST_TIMES * paid) & (HEDGED | (t[TWIN] >= TWIN_T)))
        two, three = [], []
        for i in one:
            net = g[i] - c[i]
            on = np.flatnonzero(COUNT[i, :w])
            half = np.searchsorted(np.cumsum(COUNT[i, :w]), COUNT[i, :w].sum() / 2)
            s, k = CELLS[i]
            m = MET[SHAPES[s][0]][k] & OK[s] & (BEGIN[s] < w * 168)
            each = (RESULT[s][m][:, :w] * sign[:w]).sum(axis=1) - PAY[s]
            if (len(on) < 2 or net[:half + 1].sum() <= 0 or net[half + 1:].sum() <= 0 or np.sort(net)[:-BEST].sum() <= 0 or np.sort(each)[:-BEST].sum() <= 0
                    or min(each[HALF[m] == q].sum() for q in (0, 1)) <= 0):
                continue
            two.append(i)
            votes = [total[q] - paid[q] > 0 for q in NEAR[i] if enough[q]]
            if len(votes) >= 2 and np.mean(votes) >= NEIGHBOURS - 1e-9:
                three.append((float(net.sum()) * size(i, a) / legs(i), int(i)))
        chosen, ages = [], set()
        for was, i in sorted(three, reverse=True):
            age = SHAPES[CELLS[i][0]][0]
            if age not in ages and len(chosen) < MOST:                      # the best version for each age of the coin
                ages.add(age)
                chosen.append((was, i, size(i, a)))
        for _, i, z in chosen:
            s, k = CELLS[i]
            m = MET[SHAPES[s][0]][k] & OK[s] & (BEGIN[s] >= a) & (BEGIN[s] < b)
            net = (RESULT[s][m] * sign).sum(axis=0) - np.bincount(BEGIN[s][m] // 168, minlength=len(sign))[:len(sign)] * PAY[s]
            series += net * z / legs(i) / len(chosen)
        counts.append((int(enough.sum()), len(one), len(two), len(three), len(chosen)))
        chosen_all.append(chosen)
    return np.array(counts), chosen_all, series


def run(seed):
    counts, _, series = funnel(np.random.default_rng(seed).choice([-1.0, 1.0], len(WEEKS) - 1))
    return counts.sum(axis=0), grow(series[SPANS[0] // 168:])


def account(chosen_all, e, case):
    """Daily result of the chosen versions traded together, never more than 1x of equity at once."""
    grid, rows = np.arange(0, HOURS + 1, 24), []
    for f, chosen in enumerate(chosen_all):
        for _, i, z in chosen:
            s, k = CELLS[i]
            x, cost, begin, end, ok = trades(SHAPES[s], e, grid, case)
            for n in np.flatnonzero(conditions(e, SHAPES[s][0])[k] & ok & (begin >= SPANS[f]) & (begin < SPANS[f + 1])):
                rows.append((begin[n], end[n], z / len(chosen), legs(i), np.nan_to_num(x[n]), cost, e["coin"][n]))
    day, used, now, skipped, done = np.zeros(len(grid) - 1), np.zeros(len(grid) - 1), [], 0, []
    for begin, end, z, n, x, cost, coin in sorted(rows, key=lambda r: (r[0], r[6])):
        now = [r for r in now if r[0] > begin]
        if sum(r[1] for r in now) + z > 1 + 1e-9:
            skipped += 1
            continue
        now.append((end, z))
        day += x * z / n
        day[begin // 24] -= cost * z / n
        used[begin // 24:end // 24 + 1] += z
        done.append((coin, str((START + pd.Timedelta(hours=int(begin))).date()), (x.sum() - cost) / n, z))
    return day, used, skipped, done


def report(chosen_all, e):
    on = SPANS[0] // 24
    year = (START + pd.to_timedelta(np.arange(HOURS // 24), unit="D")).year.to_numpy()[on:]
    rows, bills = [], {2023: .0528, 2024: .0518, 2025: .0421, 2026: .0348}
    for case in ("base", "stress"):
        day, used, skipped, done = account(chosen_all, e, case)
        day = day[on:]
        rows.append({"case": case, "net": grow(day), "worst_drop": drop(day), **{str(y): grow(day[year == y]) for y in bills}, "weekly_t": float(t_weekly(np.add.reduceat(day, np.arange(0, len(day), 7)))),
                     "trades": len(done), "won": float(np.mean([d[2] > 0 for d in done])) if done else 0.0, "skipped": skipped, "average_exposure": float(used[on:].mean())})
        if case == "base":
            table = pd.DataFrame(done, columns=["coin", "day", "result", "size"])
    r = pd.DataFrame(rows)
    bar = (np.prod([1 + v for v in bills.values()]) - 1) * r.average_exposure[0]
    checks = {"profit": bool((r.net > 0).all()), "beats bills on money in use": bool((r.net > bar).all()), "steady": bool(r.weekly_t[0] >= PASS_T)}
    return r, checks, table


def main():
    hourly, price, out = sys.argv[1:4]
    side = int("closed" in sys.argv[4:])
    listed = pd.read_csv(os.path.join(HERE, "listings.csv"), keep_default_na=False)
    e = load(hourly, price, listed[listed.closed == side])
    print("listings", len(e["coin"]), "| cells", len(CELLS), flush=True)
    if side:
        global SPANS
        SPANS = [int((f - START) / pd.Timedelta("1h")) for f in FOLDS] + [HOURS]
        p = pd.read_csv(os.path.join(HERE, "listings_picks.csv"))
        chosen = [[(r.profit_when_chosen, int(r.cell), r.size_) for r in p[p.scored_from == f.strftime("%Y-%m")].rename(columns={"size": "size_"}).itertuples()] for f in FOLDS]
        r, checks, table = report(chosen, e)
        checks.pop("beats bills on money in use")
    else:
        setup(e)
        counts, chosen, series = funnel(np.ones(len(WEEKS) - 1))
        total = grow(series[SPANS[0] // 168:])
        with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
            fake = list(ex.map(run, range(RUNS), chunksize=20))
        null, real, nets = np.array([x[0] for x in fake]), counts.sum(axis=0), np.array([x[1] for x in fake])
        p = lambda x, y: (1 + (x >= y).sum(axis=0)) / (1 + RUNS)
        t = pd.DataFrame({"stage": ["enough data", "1 edge", "2 breadth", "3 neighbours", "4 traded"], "real": real, "scrambled_median": np.median(null, axis=0), "scrambled_95th": np.quantile(null, .95, axis=0),
                          "luck_p": p(null, real), **{f.strftime("%Y-%m"): counts[i] for i, f in enumerate(FOLDS)}})
        t.round(4).to_csv(os.path.join(out, "listings_funnel.csv"), index=False)
        print(t.round(3).to_string(index=False))
        luck = float(p(nets, total))
        print("net profit on new half-years: real", round(total, 3), "scrambled median and 95th", np.quantile(nets, [.5, .95]).round(3).tolist(), "luck p", round(luck, 4))
        rows = []
        for f, c in enumerate(chosen):
            for was, i, z in c:
                s, k = CELLS[i]
                a, h, hedged, stop, d = SHAPES[s]
                rows.append({"scored_from": FOLDS[f].strftime("%Y-%m"), "cell": i, "side": "long" if d > 0 else "short", "hours_after_listing": AGES[a], "hold_days": HOLDS[h], "hedged": hedged, "stop": STOPS[stop], "when": WHEN[k], "size": z, "profit_when_chosen": was})
        rows = pd.DataFrame(rows, columns=["scored_from", "cell", "side", "hours_after_listing", "hold_days", "hedged", "stop", "when", "size", "profit_when_chosen"])
        rows.to_csv(os.path.join(out, "listings_picks.csv"), index=False)
        print(rows.round(3).to_string(index=False) if len(rows) else "nothing chosen")
        r, checks, table = report(chosen, e)
        checks["not luck"] = luck < PASS_LUCK
    name = "listings_closed" if side else "listings"
    r.round(4).to_csv(os.path.join(out, f"{name}_results.csv"), index=False)
    table.round(4).to_csv(os.path.join(out, f"{name}_trades.csv"), index=False)
    print(r.round(3).to_string(index=False))
    print("PASS" if all(checks.values()) else "FAIL", checks)


if __name__ == "__main__":
    main()
