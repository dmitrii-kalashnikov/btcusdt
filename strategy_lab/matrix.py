"""Matrix search with early rejection. The method and every threshold are in MATRIX_METHOD.md.

Usage: python strategy_lab/matrix.py DATA_DIR OUT_DIR
"""
import itertools, multiprocessing, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
from elliott import indicators, setups
from rolling import adx
from sessions import in_session

START, END = pd.Timestamp("2020-12-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC")
HOURS = int((END - START) / pd.Timedelta("1h"))
DAYS, SLOTS = HOURS // 24, 40
FRAMES = {"1h": 1, "4h": 4, "1D": 24}
PATTERNS = ["wave 3", "20-bar breakout", "55-bar breakout", "squeeze breakout", "RSI pullback", "average bounce", "engulfing bar", "pin bar",
            "inside-bar break", "big bar", "20/50 cross", "failed breakout", "three-bar pullback", "volume climax"]
SIDES = (1, -1)
REGIMES = ["bitcoin trend", "coin trend", "both trends"]
SESSIONS = ["any time", "Asia", "London", "New York", "weekend"]
FILTERS = ["volume surge", "strong close", "ADX over 25", "high volatility", "funding not crowded", "stronger than bitcoin", "not stretched", "30-day momentum"]
SETS = [()] + [(i,) for i in range(8)] + list(itertools.combinations(range(8), 2))       # 37 filter sets
EXITS = list(itertools.product((1.5, 3.0), (1.0, 2.0, 3.0, 5.0)))                         # stop in ATR, target in stops
HOLD = {"1h": 48, "4h": 240, "1D": 720}                                                  # longest trade, hours
AHEAD = {"1h": (12, 24, 48), "4h": (24, 48, 96), "1D": (72, 120, 240)}                   # stage 1 horizons, middle one decides
GROUPS = list(itertools.product(range(3), range(len(PATTERNS)), range(2)))               # frame, pattern, side
CELLS = [(*g, r, s) for g in GROUPS for r in range(3) for s in range(5) if g[0] < 2 or s == 0]

FEE, SLIP = .00055, {"base": .0005, "stress": .0010}
ROUND = 2 * (FEE + SLIP["base"])
RISK, MAX_TRADE = .01, .25
LEARN = 24                                                                               # months
FOLDS = [pd.Timestamp(f"{y}-{m:02d}-01", tz="UTC") for y in range(2023, 2027) for m in (1, 7)]
EDGE, MIN_T = 2 * ROUND, 2.0                                                             # stage 1
MIN_N, MIN_COINS, COIN_SHARE, BEST_DAYS = (100, 100, 50), 15, .55, 5                     # stage 2
NEIGHBOURS = 2 / 3                                                                       # stage 3
MIN_KEPT, GAIN, PLATEAU = (50, 50, 25), .05, 6                                           # stage 4
MOST = 10                                                                                # stage 5
RUNS = 200


def find(b):
    """{pattern: [(bar, side)]}, decided at that bar's close."""
    o, h, l, c, v = b.o, b.h, b.l, b.c, b.v
    o1, h1, l1, c1 = (x.shift() for x in (o, h, l, c))
    over = lambda x: (c > x) & (c1 <= x)
    under = lambda x: (c < x) & (c1 >= x)
    atr = pd.Series(indicators(b)[0], b.index).shift()
    rng = (h - l).where(h > l)
    up, dn = {}, {}
    for n in (20, 55):
        up[f"{n}-bar breakout"], dn[f"{n}-bar breakout"] = over(h.rolling(n).max().shift()), under(l.rolling(n).min().shift())
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    w = (sd / mid).shift()
    tight = w < w.rolling(120).quantile(.25)
    up["squeeze breakout"], dn["squeeze breakout"] = tight & over(mid + 2 * sd), tight & under(mid - 2 * sd)
    r = p.rsi(c, 14)
    up["RSI pullback"], dn["RSI pullback"] = (r > 40) & (r.shift() <= 40), (r < 60) & (r.shift() >= 60)
    a, q = c.ewm(span=50, adjust=False).mean(), c.ewm(span=20, adjust=False).mean()
    up["average bounce"], dn["average bounce"] = (c1 > a.shift()) & (l < a) & (c > a) & (c > o), (c1 < a.shift()) & (h > a) & (c < a) & (c < o)
    up["engulfing bar"], dn["engulfing bar"] = (c1 < o1) & (o <= c1) & (c > o1) & (c > h1), (c1 > o1) & (o >= c1) & (c < o1) & (c < l1)
    up["pin bar"] = (np.minimum(o, c) - l > 2 * (c - o).abs()) & ((c - l) / rng > .67) & (rng > atr) & (l < l1)
    dn["pin bar"] = (h - np.maximum(o, c) > 2 * (c - o).abs()) & ((h - c) / rng > .67) & (rng > atr) & (h > h1)
    inside = (h1 < h.shift(2)) & (l1 > l.shift(2))
    up["inside-bar break"], dn["inside-bar break"] = inside & (c > h.shift(2)), inside & (c < l.shift(2))
    up["big bar"], dn["big bar"] = c - o > 2 * atr, o - c > 2 * atr
    up["20/50 cross"], dn["20/50 cross"] = (q > a) & (q.shift() <= a.shift()), (q < a) & (q.shift() >= a.shift())
    lo, hi = l.rolling(20).min().shift(), h.rolling(20).max().shift()
    up["failed breakout"], dn["failed breakout"] = (l < lo) & (c > lo) & (c > o), (h > hi) & (c < hi) & (c < o)
    fell, rose = (c1 < c.shift(2)) & (c.shift(2) < c.shift(3)) & (c.shift(3) < c.shift(4)), (c1 > c.shift(2)) & (c.shift(2) > c.shift(3)) & (c.shift(3) > c.shift(4))
    up["three-bar pullback"], dn["three-bar pullback"] = fell & (c > h1), rose & (c < l1)
    loud = v > 3 * v.rolling(20).mean().shift()
    up["volume climax"], dn["volume climax"] = loud & ((c - l) / rng > .75) & (c > o), loud & ((h - c) / rng > .75) & (c < o)
    out = {n: [(i, 0) for i in np.flatnonzero(up[n])] + [(i, 1) for i in np.flatnonzero(dn[n])] for n in up}
    out["wave 3"] = [(s[0], 0 if s[1] > 0 else 1) for s in setups(b, 3, with_trend=False)]
    return out


def load(data_dir, coin):
    """Hourly bars and funding. Archives go on with flat prices after a delisting, so those bars are cut."""
    names = {k: sorted(os.path.join(data_dir, f) for f in os.listdir(data_dir) if f.startswith(f"{coin}USDT-{k}-") and f.endswith(".zip")) for k in ("1h", "fundingRate")}
    k = pd.concat([p._read(f).iloc[:, :6].set_axis([*"tohlcv"], axis=1) for f in names["1h"]])
    k.index = pd.to_datetime(k.pop("t"), unit="ms", utc=True)
    k = k.astype(float).sort_index()
    k = k[~k.index.duplicated()]
    k = k.loc[:k.index[k.v > 0][-1]]
    if k.index[-1] >= END:
        raise ValueError("December 2026 must stay closed")
    k = k.reindex(pd.date_range(k.index[0], k.index[-1], freq="h"))
    k["c"] = k.c.ffill()
    k = k.fillna({"o": k.c, "h": k.c, "l": k.c, "v": 0.0})
    f = pd.concat([p._read(x).iloc[:, [0, 2]].set_axis(["t", "r"], axis=1) for x in names["fundingRate"]])
    f = pd.Series(f.r.to_numpy(float), pd.to_datetime(f.t.to_numpy(), unit="ms", utc=True).floor("h")).groupby(level=0).sum()
    return k, f


def known(s, hours, index):
    """Value of the last bar that has closed by the end of each hour."""
    return s.set_axis(s.index + pd.Timedelta(hours=hours - 1)).reindex(index, method="ffill")


def weight(atr, exits=range(len(EXITS))):
    """Share of equity for each stop, so that a stop costs 1% of equity, at most 25%."""
    return np.minimum(RISK / (np.asarray(atr, float)[:, None] * np.array([EXITS[e][0] for e in exits])), MAX_TRADE)


def trades(c, at, atr, frame, exits=range(len(EXITS))):
    """Exit hour of a long and a short decided at each hour in at, for every stop and target. Read on hourly closes."""
    n, hold = len(c), HOLD[frame]
    out = np.empty((len(at), 2, len(exits)), np.int32)
    out[:] = np.minimum(at + hold, n - 1)[:, None, None]
    live = np.ones(out.shape, bool)
    cut = np.array([EXITS[e][0] for e in exits]) * atr[:, None]
    goal = cut * np.array([EXITS[e][1] for e in exits])
    for step in range(1, hold):
        t = at + step
        ok = t < n
        move = np.where(ok, c[np.minimum(t, n - 1)] / c[at] - 1, 0.0)
        for s, side in enumerate(SIDES):
            hit = live[:, s] & (((side * move)[:, None] <= -cut) | ((side * move)[:, None] >= goal))
            out[:, s][hit] = np.broadcast_to(np.minimum(t, n - 1)[:, None], hit.shape)[hit]
            live[:, s] &= ~hit
    return out


def gain(o, cum, t, e):
    """Return of a long decided at the close of hour t and closed on the decision of hour e: next opens, funding included."""
    n = len(o) - 1
    a, b = np.minimum(t + 1, n), np.minimum(e + 1, n)
    return o[b] / o[a] - 1 - (cum[b] - cum[a])


def coin_part(args):
    data_dir, coin, slot_of_month = args
    k, f = load(data_dir, coin)
    kb, _ = load(data_dir, "BTC")
    o, c = k.o.to_numpy(), k.c.to_numpy()
    paid = f.reindex(k.index).fillna(0.0).to_numpy()
    cum = np.cumsum(paid)                                                  # funding settled at the open of each hour
    base = int((k.index[0] - START) / pd.Timedelta("1h"))
    month = (k.index + pd.Timedelta("1h")).strftime("%Y-%m")               # the month in which a decision is filled
    slot = pd.Series(month, k.index).map(slot_of_month).fillna(-1).astype(int).to_numpy()
    four, fb = p.bars(k, "4h"), p.bars(kb, "4h")
    slope = lambda b: b.c / b.c.rolling(300).mean() - 1
    coin_gap, btc_gap = known(slope(four), 4, k.index).to_numpy(), known(slope(fb), 4, k.index).to_numpy()
    week, month30 = k.c.pct_change(168).to_numpy(), k.c.pct_change(720).to_numpy()
    lead = week - kb.c.pct_change(168).reindex(k.index).to_numpy()
    crowd = (f.rolling("3D").sum() / 9).reindex(k.index, method="ffill").to_numpy()        # average per 8 hours over three days
    sess = in_session(k.index + pd.Timedelta("1h"))
    sess = np.stack([sess[s] for s in SESSIONS], axis=1)
    events, tables = [], {}
    for fi, (frame, size) in enumerate(FRAMES.items()):
        b = k if size == 1 else p.bars(k, {4: "4h", 24: "1D"}[size])
        at = np.arange(len(k)) if size == 1 else k.index.get_indexer(b.index + pd.Timedelta(hours=size - 1))
        atr = indicators(b)[0] / b.c.to_numpy()
        usable = (at >= 0) & (np.arange(len(b)) >= 56) & (atr > 0) & np.isfinite(coin_gap[at]) & np.isfinite(btc_gap[at]) & (slot[at] >= 0)
        w = np.flatnonzero(usable)
        t = at[w]
        if not len(t):
            continue
        ex = trades(c, t, atr[w], frame)
        net = np.stack([side * gain(o, cum, t[:, None], ex[:, s]) for s, side in enumerate(SIDES)], axis=1)
        ahead = np.stack([gain(o, cum, t, np.minimum(t + h, len(c) - 1)) for h in AHEAD[frame]], axis=1)
        tables[frame] = (slot[t].astype(np.int16), (t + base) // size, ahead.astype(np.float32), (net - ROUND).astype(np.float32), atr[w].astype(np.float32))
        surge = (b.v / b.v.rolling(20).mean().shift()).to_numpy()
        place = ((b.c - b.l) / (b.h - b.l)).fillna(.5).to_numpy()
        wild = (pd.Series(atr) / pd.Series(atr).rolling(2160 // size, min_periods=720 // size).median()).to_numpy()
        power, far = adx(b).to_numpy(), ((b.c / b.c.rolling(20).mean() - 1) / atr).to_numpy()
        for name, found in find(b).items():
            for i, s in found:
                if not usable[i]:
                    continue
                h, side = at[i], SIDES[s]
                g = (side * btc_gap[h] > 0, side * coin_gap[h] > 0)
                if not any(g):
                    continue
                flags = (surge[i] > 1.5, (place[i] if side > 0 else 1 - place[i]) >= .75, power[i] > 25, wild[i] > 1,
                         side * crowd[h] <= .0001 + 1e-9, side * lead[h] > 0, side * far[i] < 2, side * month30[h] > 0)
                events.append((fi, PATTERNS.index(name), s, slot[h], h + base, *g, all(g), *sess[h], *flags))
    return coin, base, o, c, cum, np.array(events, np.int32).reshape(-1, 5 + 3 + 5 + 8), tables


def prepare(data_dir, universe):
    """Events by group, and outcome tables by frame, slot and bar, so that a slid event can look its result up."""
    global EV, AHEAD_T, NET_T, ATR_T, OWNER, PRICES
    u = pd.read_csv(universe, keep_default_na=False)
    coins = sorted(u.coin.unique())
    jobs = [(data_dir, c, dict(zip(u.month[u.coin == c], u["rank"][u.coin == c]))) for c in coins]
    n = {f: HOURS // s for f, s in FRAMES.items()}
    AHEAD_T = {f: np.full((SLOTS, n[f], 3), np.nan, np.float32) for f in FRAMES}
    NET_T = {f: np.full((SLOTS, n[f], 2, len(EXITS)), np.nan, np.float32) for f in FRAMES}
    ATR_T = {f: np.full((SLOTS, n[f]), np.nan, np.float32) for f in FRAMES}
    OWNER, PRICES, parts = {f: np.full((SLOTS, n[f]), -1, np.int16) for f in FRAMES}, {}, []
    with ProcessPoolExecutor(4) as ex:
        for j, (coin, base, o, c, cum, ev, tab) in enumerate(ex.map(coin_part, jobs, chunksize=2)):
            PRICES[j] = (base, o, c, cum)
            for f, (s, b, ahead, net, atr) in tab.items():
                AHEAD_T[f][s, b], NET_T[f][s, b], ATR_T[f][s, b], OWNER[f][s, b] = ahead, net, atr, j
            parts.append(ev)
    ev = np.concatenate(parts)
    ev = ev[np.lexsort((ev[:, 3], ev[:, 4]))]
    EV = [ev[(ev[:, 0] == f) & (ev[:, 1] == a) & (ev[:, 2] == s)] for f, a, s in GROUPS]


def day(x):
    return int((x - START).days)


def windows():
    out = []
    for i, a in enumerate(FOLDS):
        z = FOLDS[i + 1] if i + 1 < len(FOLDS) else END
        out.append((day(max(a - pd.DateOffset(months=LEARN), pd.Timestamp("2021-03-01", tz="UTC"))), day(a), day(z)))
    return out


def neighbours():
    """Cells one step away in timeframe, trend rule or session."""
    where, out = {c: i for i, c in enumerate(CELLS)}, []
    for f, a, s, r, z in CELLS:
        near = [(g, a, s, r, z) for g in (f - 1, f + 1)] + [(f, a, s, q, z) for q in range(3) if q != r]
        near += [(f, a, s, r, y) for y in range(5) if y != z and 0 in (y, z)]
        out.append([where[n] for n in near if n in where])
    return out


NEAR = neighbours()


def funnel(shift):
    """The whole search on events slid by a number of days. shift 0 is the real one. Returns counts, picks and the result on new half-years."""
    val = np.zeros((len(CELLS), 3, DAYS + 1))
    sq, num = np.zeros((len(CELLS), DAYS + 1)), np.zeros((len(CELLS), DAYS + 1))
    first, span = day(pd.Timestamp("2021-03-01", tz="UTC")), DAYS - day(pd.Timestamp("2021-03-01", tz="UTC"))
    slid, ci = [], 0
    for (f, a, s), ev in zip(GROUPS, EV):
        frame, size = list(FRAMES)[f], list(FRAMES.values())[f]
        d = first + (ev[:, 4] // 24 - first + shift) % span
        bar = (d * 24 + ev[:, 4] % 24) // size
        x = SIDES[s] * AHEAD_T[frame][ev[:, 3], bar].astype(float)
        ok = np.isfinite(x[:, 0]) & (ev[:, 4] // 24 >= first)
        slid.append((d, bar, ok))
        for r in range(3):
            for z in range(5 if f < 2 else 1):
                m = ok & (ev[:, 5 + r] > 0) & (ev[:, 8 + z] > 0)
                for h in range(3):
                    one = np.bincount(d[m], x[m, h], DAYS)
                    val[ci, h, 1:] = np.cumsum(one)
                    if h == 1:
                        sq[ci, 1:] = np.cumsum(one ** 2)
                num[ci, 1:] = np.cumsum(np.bincount(d[m], minlength=DAYS))
                ci += 1
    counts, picks, results = [], [], []
    for fold, (a, b, z) in enumerate(windows()):
        stop = np.array([b - HOLD[list(FRAMES)[c[0]]] // 24 for c in CELLS])            # trades must be over before the choice
        i = np.arange(len(CELLS))
        n = num[i, stop] - num[i, a]
        total = val[i, :, stop] - val[i, :, a]
        mean = total / np.maximum(n, 1)[:, None]
        t = total[:, 1] / np.sqrt(np.maximum(sq[i, stop] - sq[i, a], 1e-12))
        one = (n >= 20) & (mean[:, 1] >= EDGE) & (t >= MIN_T)
        two, three, four = [], [], []
        for c in np.flatnonzero(one):
            f, pat, s, r, y = CELLS[c]
            ev, (d, bar, ok) = EV[GROUPS.index((f, pat, s))], slid[GROUPS.index((f, pat, s))]
            frame = list(FRAMES)[f]
            m = ok & (ev[:, 5 + r] > 0) & (ev[:, 8 + y] > 0) & (d >= a) & (d < stop[c])
            ret = SIDES[s] * AHEAD_T[frame][ev[m, 3], bar[m], 1].astype(float) - ROUND
            who, days, half = OWNER[frame][ev[m, 3], bar[m]], d[m], (a + stop[c]) // 2
            per, cnt = np.bincount(who, ret), np.bincount(who)
            daily = np.sort(np.bincount(days - a, ret))
            if (len(ret) < MIN_N[f] or (cnt > 0).sum() < MIN_COINS or (per[cnt >= 3] > 0).mean() < COIN_SHARE
                    or ret[days < half].sum() <= 0 or ret[days >= half].sum() <= 0 or daily[:-BEST_DAYS].sum() <= 0):
                continue
            two.append(c)
            near = [mean[q, 1] > ROUND for q in NEAR[c] if n[q] >= 20] + [mean[c, h] > ROUND for h in (0, 2)]
            if np.mean(near) < NEIGHBOURS:
                continue
            three.append(c)
            net, size = NET_T[frame][ev[m, 3], bar[m], s].astype(float), weight(ATR_T[frame][ev[m, 3], bar[m]])
            money, early = net * size, days < half
            flag = np.stack([np.all(ev[m][:, [13 + q for q in fs]] > 0, axis=1) if fs else np.ones(m.sum(), bool) for fs in SETS]).astype(float)
            kept = flag.sum(axis=1)
            sums, h1 = flag @ money, (flag * early) @ money
            win = net > 0
            lost = 1 - flag @ win / np.maximum(win.sum(axis=0), 1)
            gone = 1 - flag @ ~win / np.maximum((~win).sum(axis=0), 1)
            good = (kept >= MIN_KEPT[f])[:, None] & (h1 > 0) & (sums - h1 > 0) & ((sums > 0).sum(axis=1) >= PLATEAU)[:, None]
            good[1:] &= (gone - lost)[1:] >= GAIN
            if not good.any():
                continue
            fs, e = np.unravel_index(np.argmax(np.where(good, sums, -np.inf)), sums.shape)
            four.append((sums[fs, e], c, int(fs), int(e), float(gone[fs, e]), float(lost[fs, e])))
        chosen, seen = [], set()
        for v in sorted(four, reverse=True):
            if CELLS[v[1]][:3] not in seen and len(chosen) < MOST:
                seen.add(CELLS[v[1]][:3])
                chosen.append(v)
        out = 0.0
        for v in chosen:
            f, pat, s, r, y = CELLS[v[1]]
            ev, (d, bar, ok) = EV[GROUPS.index((f, pat, s))], slid[GROUPS.index((f, pat, s))]
            m = ok & (ev[:, 5 + r] > 0) & (ev[:, 8 + y] > 0) & (d >= b) & (d < z) & np.all(ev[:, [13 + q for q in SETS[v[2]]]] > 0, axis=1)
            frame = list(FRAMES)[f]
            money = NET_T[frame][ev[m, 3], bar[m], s, v[3]].astype(float) * weight(ATR_T[frame][ev[m, 3], bar[m]], [v[3]])[:, 0]
            out += np.nansum(money)
            picks.append((fold, *v, int(m.sum()), float(np.nansum(money))))
        counts.append((int((n >= 20).sum()), int(one.sum()), len(two), len(three), len(four), len(chosen)))
        results.append(out)
    return np.array(counts), picks, results


def portfolio(picks, case):
    """Full simulation of the chosen versions on their own half-years: one trade per coin and version, total exposure up to 1x."""
    slip, delay = SLIP[case], case == "stress"
    W, cuts, taken = np.zeros((HOURS, len(PRICES)), np.float32), windows(), []
    for fold, _, c, fs, e, *_ in picks:
        f, pat, s, r, y = CELLS[c]
        frame, size = list(FRAMES)[f], list(FRAMES.values())[f]
        ev = EV[GROUPS.index((f, pat, s))]
        _, b, z = cuts[fold]
        m = (ev[:, 5 + r] > 0) & (ev[:, 8 + y] > 0) & (ev[:, 4] >= b * 24) & (ev[:, 4] < z * 24) & np.all(ev[:, [13 + q for q in SETS[fs]]] > 0, axis=1)
        t, slot = ev[m, 4], ev[m, 3]
        who, atr = OWNER[frame][slot, t // size], ATR_T[frame][slot, t // size]
        for j in np.unique(who[who >= 0]):
            base, _, close, _ = PRICES[j]
            at, a = t[who == j] - base, atr[who == j]
            ends, w, free = trades(close, at, a, frame, [e])[:, s, 0], weight(a, [e])[:, 0], 0
            for q, x, size_w in zip(at, ends, w):
                if q >= free:
                    W[q + base:x + base, j] += SIDES[s] * size_w
                    free = x + 1
                    taken.append((fold, c, j, q + base, x + base, SIDES[s] * size_w))
    W /= np.maximum(np.abs(W).sum(axis=1, keepdims=True), 1.0)
    held = np.zeros_like(W)
    held[1 + delay:] = W[:-1 - delay]
    net = -np.abs(np.diff(held, axis=0, prepend=np.zeros((1, W.shape[1]), W.dtype))).sum(axis=1).astype(float) * (FEE + slip)
    for j, (base, o, cl, cum) in PRICES.items():
        h = held[base:base + len(o), j]
        price = np.append(o[1:] / o[:-1] - 1, cl[-1] / o[-1] - 1)
        fund = np.append(np.diff(cum), 0.0)
        net[base:base + len(o)] += h * (price - fund) - np.abs(h * price) * (FEE + slip)       # the last part keeps weights constant
    return net, taken


def drop(x):
    e = np.concatenate([[1.0], np.cumprod(1 + x)])
    return float((e / np.maximum.accumulate(e) - 1).min())


def main():
    data_dir, out = sys.argv[1:3]
    prepare(data_dir, os.path.join(out, "universe.csv"))
    print("events", sum(map(len, EV)), "| cells", len(CELLS), "| full versions", len(CELLS) * len(SETS) * len(EXITS), flush=True)
    counts, picks, results = funnel(0)
    span = DAYS - day(pd.Timestamp("2021-03-01", tz="UTC"))
    shifts = 7 * np.random.default_rng(7).choice(np.arange(5, span // 7 - 5), RUNS, replace=False)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        fake = list(ex.map(funnel, shifts.tolist(), chunksize=5))
    stages = ["enough data", "1 edge", "2 breadth", "3 neighbours", "4 filters", "5 traded"]
    null = np.array([f[0].sum(axis=0) for f in fake])
    real = counts.sum(axis=0)
    t = pd.DataFrame({"stage": stages, "real": real, "scrambled_median": np.median(null, axis=0), "scrambled_95th": np.quantile(null, .95, axis=0), "luck_p": (null >= real).mean(axis=0),
                      **{f.strftime("%Y-%m"): counts[i] for i, f in enumerate(FOLDS)}})
    t.to_csv(os.path.join(out, "matrix_funnel.csv"), index=False)
    print(t.to_string(index=False))
    total, slid = sum(results), np.array([sum(f[2]) for f in fake])
    luck = (slid >= total).mean()
    print("simple profit on new half-years, share of equity: real", round(total, 3), "scrambled median and 95th", np.quantile(slid, [.5, .95]).round(3).tolist(), "luck p", luck)

    rows = [{"scored_from": FOLDS[f].strftime("%Y-%m"), "frame": list(FRAMES)[CELLS[c][0]], "pattern": PATTERNS[CELLS[c][1]], "side": "long" if CELLS[c][2] == 0 else "short",
             "trend": REGIMES[CELLS[c][3]], "session": SESSIONS[CELLS[c][4]], "filters": " + ".join(FILTERS[q] for q in SETS[fs]) or "none", "stop_atr": EXITS[e][0], "reward": EXITS[e][1],
             "profit_when_chosen": was, "false_removed": gone, "winners_lost": lost, "signals_after": n, "profit_after": got} for f, was, c, fs, e, gone, lost, n, got in picks]
    pd.DataFrame(rows).round(4).to_csv(os.path.join(out, "matrix_picks.csv"), index=False)
    if rows:
        print(pd.DataFrame(rows).round(3).to_string(index=False))
    hours = pd.date_range(START, END, freq="h", inclusive="left")
    on, year = np.asarray(hours >= FOLDS[0]), hours.year.to_numpy()
    grow = lambda x: float(np.prod(1 + x) - 1)
    res = []
    for case in SLIP:
        net, taken = portfolio(picks, case)
        res.append({"case": case, "net": grow(net[on]), "worst_drop": drop(net[on]), "trades": len(taken), **{str(y): grow(net[on & (year == y)]) for y in range(2023, 2027)}})
    j = sorted(pd.read_csv(os.path.join(out, "universe.csv"), keep_default_na=False).coin.unique()).index("BTC")
    base, o, c, cum = PRICES[j]
    btc = np.zeros(HOURS)
    btc[base:base + len(o)] = np.append(o[1:] / o[:-1] - 1 - np.diff(cum), c[-1] / o[-1] - 1)
    res.append({"case": "hold bitcoin", "net": grow(btc[on]), "worst_drop": drop(btc[on]), **{str(y): grow(btc[on & (year == y)]) for y in range(2023, 2027)}})
    bills = {"2023": .0528, "2024": .0518, "2025": .0421, "2026": .0348}
    res.append({"case": "Treasury bills", "net": float(np.prod([1 + v for v in bills.values()]) - 1), **bills})
    r = pd.DataFrame(res)
    r.round(4).to_csv(os.path.join(out, "matrix_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    checks = {"profit": bool((r.net[:2] > 0).all()), "beats bills": bool((r.net[:2] > r.net.iloc[-1]).all()), "not luck": bool(luck < .05)}
    print("PASS" if all(checks.values()) else "FAIL", checks)


if __name__ == "__main__":
    main()
