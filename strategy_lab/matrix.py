"""Matrix search with early rejection. The method and every threshold are in MATRIX_METHOD.md.

Usage: python strategy_lab/matrix.py DATA_DIR OUT_DIR
"""
import heapq, itertools, multiprocessing, os, sys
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
THIN = {"1h": 24, "4h": 12, "1D": 5}                                                     # bars before the same signal on the same coin counts again
FAMILY = [0, 1, 1, 1, 2, 2, 3, 3, 1, 1, 0, 3, 2, 1]                                      # waves and crosses, breakouts, pullbacks, reversal bars
GROUPS = list(itertools.product(range(3), range(len(PATTERNS)), range(2)))               # frame, pattern, side
CELLS = [(*g, r, s) for g in GROUPS for r in range(3) for s in range(5) if g[0] < 2 or s == 0]

FEE, SLIP = .00055, {"base": .0005, "stress": .0010}
ROUND = 2 * (FEE + SLIP["base"])
RISK, MAX_TRADE = .01, .25                                                               # the cap also holds for all trades in one coin
LEARN = 24                                                                               # months
FOLDS = [pd.Timestamp(f"{y}-{m:02d}-01", tz="UTC") for y in range(2023, 2027) for m in (1, 7)]
EDGE, MIN_T = 2 * ROUND, 3.0                                                             # stage 1
MIN_N, MIN_COINS, COIN_SHARE, BEST_DAYS = (100, 100, 50), 15, .55, 5                     # stage 2
NEIGHBOURS = 2 / 3                                                                       # stage 3
MIN_KEPT, GAIN, PLATEAU = (50, 50, 25), .05, 6                                           # stage 4
MOST = 10                                                                                # stage 5
RUNS = 200
FIRST = int((pd.Timestamp("2021-03-01", tz="UTC") - START).days)
SPAN = (DAYS - FIRST) // 7 * 7                                                           # whole weeks, so that slid signals keep their weekday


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
        trend = np.stack([np.sign(btc_gap[t]), np.sign(coin_gap[t])], axis=1).astype(np.int8)
        tables[frame] = (slot[t].astype(np.int16), (t + base) // size, ahead.astype(np.float32), (net - ROUND).astype(np.float32), atr[w].astype(np.float32), trend)
        surge = (b.v / b.v.rolling(20).mean().shift()).to_numpy()
        place = ((b.c - b.l) / (b.h - b.l)).fillna(.5).to_numpy()
        wild = (pd.Series(atr) / pd.Series(atr).rolling(2160 // size, min_periods=720 // size).median()).to_numpy()
        power, far = adx(b).to_numpy(), ((b.c / b.c.rolling(20).mean() - 1) / atr).to_numpy()
        for name, found in find(b).items():
            seen = [-10 ** 9, -10 ** 9]
            for i, s in sorted(found):
                if not usable[i] or i - seen[s] < THIN[frame]:
                    continue
                seen[s], h, side = i, at[i], SIDES[s]
                flags = (surge[i] > 1.5, (place[i] if side > 0 else 1 - place[i]) >= .75, power[i] > 25, wild[i] > 1,
                         side * crowd[h] <= .0001 + 1e-9, side * lead[h] > 0, side * far[i] < 2, side * month30[h] > 0)
                events.append((fi, PATTERNS.index(name), s, slot[h], h + base, *sess[h], *flags))
    return coin, base, o, c, cum, np.array(events, np.int32).reshape(-1, 5 + 5 + 8), tables


def prepare(data_dir, universe):
    """Events by group, and outcome tables by frame, slot and bar, so that a slid event can look its result up."""
    global EV, AHEAD_T, NET_T, ATR_T, TREND_T, OWNER, PRICES, PLAIN
    u = pd.read_csv(universe, keep_default_na=False)
    coins = sorted(u.coin.unique())
    jobs = [(data_dir, c, dict(zip(u.month[u.coin == c], u["rank"][u.coin == c]))) for c in coins]
    n = {f: HOURS // s for f, s in FRAMES.items()}
    AHEAD_T = {f: np.full((SLOTS, n[f], 3), np.nan, np.float32) for f in FRAMES}
    NET_T = {f: np.full((SLOTS, n[f], 2, len(EXITS)), np.nan, np.float32) for f in FRAMES}
    ATR_T = {f: np.full((SLOTS, n[f]), np.nan, np.float32) for f in FRAMES}
    TREND_T = {f: np.zeros((SLOTS, n[f], 2), np.int8) for f in FRAMES}
    OWNER, PRICES, parts = {f: np.full((SLOTS, n[f]), -1, np.int16) for f in FRAMES}, {}, []
    with ProcessPoolExecutor(4) as ex:
        for j, (coin, base, o, c, cum, ev, tab) in enumerate(ex.map(coin_part, jobs, chunksize=2)):
            PRICES[j] = (base, o, c, cum)
            for f, (s, b, ahead, net, atr, trend) in tab.items():
                AHEAD_T[f][s, b], NET_T[f][s, b], ATR_T[f][s, b], TREND_T[f][s, b], OWNER[f][s, b] = ahead, net, atr, trend, j
            parts.append(ev)
    ev = np.concatenate(parts)
    ev = ev[np.lexsort((ev[:, 3], ev[:, 4]))]
    EV = [ev[(ev[:, 0] == f) & (ev[:, 1] == a) & (ev[:, 2] == s)] for f, a, s in GROUPS]
    # what simply being with the trend earned, with no pattern: running sums by day for every frame, side, trend rule and session
    fill = in_session(pd.date_range(START, END, freq="h", inclusive="left") + pd.Timedelta("1h"))
    PLAIN = np.zeros((3, 2, 3, 5, 2, DAYS + 1))
    for f, (frame, size) in enumerate(FRAMES.items()):
        x = AHEAD_T[frame][:, :, 1]
        d = np.broadcast_to(np.arange(n[frame]) * size // 24, x.shape)
        for s, side in enumerate(SIDES):
            rules = with_trend(TREND_T[frame], side)
            for r in range(3):
                for z in range(5 if f < 2 else 1):
                    m = np.isfinite(x) & rules[r] & fill[SESSIONS[z]][size - 1::size]
                    PLAIN[f, s, r, z, 0, 1:] = np.cumsum(np.bincount(d[m], side * x[m].astype(float), DAYS))
                    PLAIN[f, s, r, z, 1, 1:] = np.cumsum(np.bincount(d[m], minlength=DAYS))


def with_trend(sign, side):
    """The three trend rules: bitcoin's trend, the coin's own, both."""
    b, c = sign[..., 0] == side, sign[..., 1] == side
    return b, c, b & c


def day(x):
    return int((x - START).days)


def windows():
    out = []
    for i, a in enumerate(FOLDS):
        z = FOLDS[i + 1] if i + 1 < len(FOLDS) else END
        out.append((max(day(a - pd.DateOffset(months=LEARN)), FIRST), day(a), day(z)))
    return out


def place(shift):
    """Every group of events moved by a number of days: day, bar, coin slot data and the trend found at the new time."""
    out = []
    for (f, a, s), ev in zip(GROUPS, EV):
        frame, size = list(FRAMES)[f], list(FRAMES.values())[f]
        ev = ev[(ev[:, 4] // 24 >= FIRST) & (ev[:, 4] // 24 < FIRST + SPAN)] if shift else ev[ev[:, 4] // 24 >= FIRST]
        d = FIRST + (ev[:, 4] // 24 - FIRST + shift) % SPAN if shift else ev[:, 4] // 24
        hour = d * 24 + ev[:, 4] % 24
        bar = hour // size
        x = SIDES[s] * AHEAD_T[frame][ev[:, 3], bar].astype(float)
        ok = np.isfinite(x[:, 0])
        ev, d, hour, bar, x = (v[ok] for v in (ev, d, hour, bar, x))
        order = np.argsort(hour, kind="stable")
        ev, d, hour, bar, x = (v[order] for v in (ev, d, hour, bar, x))
        out.append(dict(slot=ev[:, 3], day=d, hour=hour, bar=bar, x=x, sess=ev[:, 5:10] > 0, flag=ev[:, 10:18] > 0,
                        rule=with_trend(TREND_T[frame][ev[:, 3], bar], SIDES[s]), coin=OWNER[frame][ev[:, 3], bar], atr=ATR_T[frame][ev[:, 3], bar]))
    return out


def near(G, c, a, stop):
    """Average return in the four neighbours that share no signals with the cell. None when there are too few signals."""
    f, pat, s, r, y = CELLS[c]
    def mean(g, m):
        m = m & (g["day"] >= a) & (g["day"] < stop)
        return g["x"][m, 1].mean() if m.sum() >= 20 else None
    g = G[GROUPS.index((f, pat, s))]
    out = [mean(g, (g["rule"][0] | g["rule"][1]) & ~g["rule"][r] & g["sess"][:, y])]                   # only the other trend agrees
    if f < 2:
        if y:
            out.append(mean(g, g["rule"][r] & ~g["sess"][:, y]))                                       # the rest of the week
        else:
            half = [mean(g, g["rule"][r] & (g["hour"] % 24 // 12 == h)) for h in (0, 1)]               # both halves of the day
            out.append(None if None in half else min(half))
    for q in (f - 1, f + 1):
        if 0 <= q < 3:
            h = G[GROUPS.index((q, pat, s))]
            out.append(mean(h, h["rule"][r] & (h["sess"][:, y] if q < 2 else True)))
    return [v for v in out if v is not None]


def funnel(shift):
    """The whole search on events slid by a number of days. shift 0 is the real one. Returns counts and the chosen trades."""
    G, weeks = place(shift), DAYS // 7 + 1
    val, num = np.zeros((len(CELLS), DAYS + 1)), np.zeros((len(CELLS), DAYS + 1))
    wk, ci = np.zeros((len(CELLS), 3, weeks + 1)), 0                       # by week: return squared, return x signals, signals squared
    for (f, _, _), g in zip(GROUPS, G):
        for r in range(3):
            for z in range(5 if f < 2 else 1):
                m = g["rule"][r] & g["sess"][:, z]
                v, n = np.bincount(g["day"][m], g["x"][m, 1], DAYS), np.bincount(g["day"][m], minlength=DAYS)
                val[ci, 1:], num[ci, 1:] = np.cumsum(v), np.cumsum(n)
                v, n = (np.bincount(np.arange(DAYS) // 7, q, weeks) for q in (v, n))
                wk[ci, :, 1:] = np.cumsum([v * v, v * n, n * n], axis=1)
                ci += 1
    frame_of = np.array([c[0] for c in CELLS])
    plain = np.stack([PLAIN[f, s, r, z] for f, _, s, r, z in CELLS])
    i, counts, picks = np.arange(len(CELLS)), [], []
    for fold, (a, b, z) in enumerate(windows()):
        stop = b - np.array([HOLD[f] // 24 for f in FRAMES])[frame_of]                    # trades must be over before the choice
        n, total = num[i, stop] - num[i, a], val[i, stop] - val[i, a]
        base = (plain[i, 0, stop] - plain[i, 0, a]) / np.maximum(plain[i, 1, stop] - plain[i, 1, a], 1)
        ss, sn, nn = (wk[i, k, stop // 7] - wk[i, k, a // 7] for k in range(3))
        mean = total / np.maximum(n, 1)
        t = (total - n * base) / np.sqrt(np.maximum(ss - 2 * base * sn + base ** 2 * nn, 1e-12))
        enough = n >= np.array(MIN_N)[frame_of]
        one = enough & (mean >= EDGE) & (mean - base >= EDGE) & (t >= MIN_T)
        two, three, four = [], [], []
        for c in np.flatnonzero(one):
            f, pat, s, r, y = CELLS[c]
            g, frame = G[GROUPS.index((f, pat, s))], list(FRAMES)[f]
            m = g["rule"][r] & g["sess"][:, y] & (g["day"] >= a) & (g["day"] < stop[c])
            ret, days, half = g["x"][m, 1] - ROUND, g["day"][m], (a + stop[c]) // 2
            per, cnt = np.bincount(g["coin"][m], ret), np.bincount(g["coin"][m])
            daily = np.sort(np.bincount(days - a, ret))
            if ((cnt > 0).sum() < MIN_COINS or not (cnt >= 3).any() or (per[cnt >= 3] > 0).mean() < COIN_SHARE
                    or ret[days < half].sum() <= 0 or ret[days >= half].sum() <= 0 or daily[:-BEST_DAYS].sum() <= 0):
                continue
            two.append(c)
            votes = near(G, c, a, stop[c])
            if len(votes) < 2 or np.mean(np.array(votes) > ROUND) < NEIGHBOURS - 1e-9:
                continue
            three.append(c)
            net = NET_T[frame][g["slot"][m], g["bar"][m], s].astype(float)
            money, early = net * weight(g["atr"][m]), days < half
            flag = np.stack([g["flag"][m][:, fs].all(axis=1) for fs in map(list, SETS)]).astype(float)
            kept, win = flag.sum(axis=1), net > 0
            sums, h1 = flag @ money, (flag * early) @ money
            gap = lambda w, l: flag @ w / np.maximum(w.sum(axis=0), 1) - flag @ l / np.maximum(l.sum(axis=0), 1)    # false removed less winners lost
            whole = gap(win, ~win)
            needed = np.maximum(GAIN, 2 * np.sqrt(.25 / np.maximum(win.sum(axis=0), 1) + .25 / np.maximum((~win).sum(axis=0), 1)))
            good = (kept >= MIN_KEPT[f])[:, None] & (h1 > 0) & (sums - h1 > 0) & ((sums > 0).sum(axis=1) >= PLATEAU)[:, None]
            both = (gap(win & early[:, None], ~win & early[:, None]) > 0) & (gap(win & ~early[:, None], ~win & ~early[:, None]) > 0)
            good[1:] &= ((whole >= needed) & both)[1:]
            if not good.any():
                continue
            fs, e = np.unravel_index(np.argmax(np.where(good, sums, -np.inf)), sums.shape)
            lost = 1 - flag[fs] @ win[:, e] / max(win[:, e].sum(), 1)
            four.append((sums[fs, e], c, int(fs), int(e), float(lost + whole[fs, e]), float(lost)))
        chosen, seen = [], set()
        for v in sorted(four, reverse=True):
            f, pat, s, _, _ = CELLS[v[1]]
            if (f, FAMILY[pat], s) not in seen and len(chosen) < MOST:
                seen.add((f, FAMILY[pat], s))
                chosen.append(v)
        for rank, v in enumerate(chosen):
            f, pat, s, r, y = CELLS[v[1]]
            g, frame = G[GROUPS.index((f, pat, s))], list(FRAMES)[f]
            m = g["rule"][r] & g["sess"][:, y] & (g["day"] >= b) & (g["day"] < z) & g["flag"][:, list(SETS[v[2]])].all(axis=1)
            picks.append(dict(fold=fold, rank=rank, cell=v[1], filters=v[2], exit=v[3], before=v[0], false_removed=v[4], winners_lost=v[5],
                              hour=g["hour"][m], coin=g["coin"][m], atr=g["atr"][m].astype(float)))
        counts.append((int(enough.sum()), int(one.sum()), len(two), len(three), len(four), len(chosen)))
    return np.array(counts), picks


def orders(picks):
    """(hour decided, exit hour, priority, coin, side, wanted weight, pick), one open trade per coin and version."""
    out = []
    for i, p_ in enumerate(picks):
        f, _, s, _, _ = CELLS[p_["cell"]]
        for j in np.unique(p_["coin"]):
            m, (base, _, close, _) = p_["coin"] == j, PRICES[j]
            at = p_["hour"][m] - base
            ends, w, free = trades(close, at, p_["atr"][m], list(FRAMES)[f], [p_["exit"]])[:, s, 0], weight(p_["atr"][m], [p_["exit"]])[:, 0], 0
            for q, x, size in zip(at, ends, w):
                if q >= free:
                    out.append((q + base, x + base, p_["rank"], j, SIDES[s], size, i))
                    free = x + 1
    return sorted(out)


def portfolio(todo, case):
    """Hourly equity. Each trade buys a fixed quantity. It is cut to what the 25% coin cap and the 1x total cap leave, or skipped below a quarter of its size."""
    delay, cost = int(case == "stress"), FEE + SLIP[case]
    E, held, open_, taken = np.ones(HOURS + 1), {}, {}, np.zeros(len(todo))
    enter, exits, now, equity = {}, {}, 0, 1.0
    for k, o in enumerate(todo):
        enter.setdefault(o[0] + 1 + delay, []).append(k)
    heap = sorted(enter)

    def price(j, h):
        base, o, c, _ = PRICES[j]
        return o[h - base] if h - base < len(o) else c[-1]

    def path(j, a, b):
        """Price at the open of hours a..b, and funding paid per coin held at each of hours a+1..b."""
        base, o, c, cum = PRICES[j]
        ix = np.arange(a, b + 1) - base
        last = len(o) - 1
        px = np.where(ix <= last, o[np.minimum(ix, last)], c[-1])
        rate = np.diff(cum[np.minimum(ix, last)])
        return px, px[1:] * rate
    while heap:
        h = heapq.heappop(heap)
        while heap and heap[0] == h:
            heapq.heappop(heap)
        h = min(h, HOURS)
        if h > now:
            move = np.zeros(h - now)
            for j, q in held.items():
                if q:
                    px, fund = path(j, now, h)
                    move += q * (px[1:] - px[0]) - q * np.cumsum(fund)
            E[now + 1:h + 1] = equity + move
            equity, now = E[h], h
        for k in exits.pop(h, []):
            j, q = open_[k]
            equity -= abs(q) * price(j, h) * cost
            held[j] -= q
            if abs(held[j]) * price(j, h) < 1e-9:
                held[j] = 0.0
        if h < HOURS:
            for k in sorted(enter.pop(h, []), key=lambda k: todo[k][2]):
                _, x, _, j, side, w, _ = todo[k]
                val = {i: q * price(i, h) / equity for i, q in held.items() if q}
                mine, others = val.get(j, 0.0), sum(abs(v) for i, v in val.items() if i != j)
                size = min(w, max(0.0, min(MAX_TRADE, 1.0 - others) - side * mine))
                if size < w / 4 or equity <= 0:
                    continue
                q = side * size * equity / price(j, h)
                equity -= size * equity * cost
                held[j] = held.get(j, 0.0) + q
                open_[k], taken[k] = (j, q), size
                out = min(max(x + 1 + delay, h + 1), HOURS)
                exits.setdefault(out, []).append(k)
                heapq.heappush(heap, out)
        E[h] = equity
    E[now:] = equity
    return E[1:] / E[:-1] - 1, taken


def grow(x):
    return float(np.prod(1 + x) - 1)


def run(shift):
    """Counts by stage and the net portfolio profit on new half-years."""
    counts, picks = funnel(shift)
    return counts, grow(portfolio(orders(picks), "base")[0])


def drop(x):
    e = np.concatenate([[1.0], np.cumprod(1 + x)])
    return float((e / np.maximum.accumulate(e) - 1).min())


def main():
    data_dir, out = sys.argv[1:3]
    prepare(data_dir, os.path.join(out, "universe.csv"))
    print("events", sum(map(len, EV)), "| cells", len(CELLS), "| full versions", len(CELLS) * len(SETS) * len(EXITS), flush=True)
    counts, picks = funnel(0)
    todo = orders(picks)
    base_net, taken = portfolio(todo, "base")
    total = grow(base_net)
    shifts = 7 * np.random.default_rng(7).choice(np.arange(5, SPAN // 7 - 5), RUNS, replace=False)
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        fake = list(ex.map(run, shifts.tolist(), chunksize=5))
    stages = ["enough data", "1 edge", "2 breadth", "3 neighbours", "4 filters", "5 traded"]
    null, real = np.array([f[0].sum(axis=0) for f in fake]), counts.sum(axis=0)
    at_least = lambda x, y: (1 + (x >= y).sum(axis=0)) / (1 + RUNS)
    t = pd.DataFrame({"stage": stages, "real": real, "scrambled_median": np.median(null, axis=0), "scrambled_95th": np.quantile(null, .95, axis=0), "luck_p": at_least(null, real),
                      **{f.strftime("%Y-%m"): counts[i] for i, f in enumerate(FOLDS)}})
    t.round(4).to_csv(os.path.join(out, "matrix_funnel.csv"), index=False)
    print(t.round(3).to_string(index=False))
    slid = np.array([f[1] for f in fake])
    luck = float(at_least(slid, total))
    print("net profit on new half-years: real", round(total, 3), "scrambled median and 95th", np.quantile(slid, [.5, .95]).round(3).tolist(), "luck p", round(luck, 4))

    rows = []
    for i, v in enumerate(picks):
        f, pat, s, r, z = CELLS[v["cell"]]
        w = windows()[v["fold"]]
        plain = PLAIN[f, s, r, z][:, w[2]] - PLAIN[f, s, r, z][:, w[1]]
        mine = [k for k, o in enumerate(todo) if o[-1] == i]
        gains = [taken[k] * (SIDES[s] * gain(PRICES[todo[k][3]][1], PRICES[todo[k][3]][3], todo[k][0] - PRICES[todo[k][3]][0], todo[k][1] - PRICES[todo[k][3]][0]) - ROUND) for k in mine if taken[k] > 0]
        rows.append({"scored_from": FOLDS[v["fold"]].strftime("%Y-%m"), "frame": list(FRAMES)[f], "pattern": PATTERNS[pat], "side": "long" if s == 0 else "short", "trend": REGIMES[r],
                     "session": SESSIONS[z], "filters": " + ".join(FILTERS[q] for q in SETS[v["filters"]]) or "none", "stop_atr": EXITS[v["exit"]][0], "reward": EXITS[v["exit"]][1],
                     "profit_when_chosen": v["before"], "false_removed": v["false_removed"], "winners_lost": v["winners_lost"], "signals_after": len(v["hour"]), "trades_after": len(gains),
                     "profit_after": sum(gains), "win_rate_after": float(np.mean(np.array(gains) > 0)) if gains else 0.0, "trend_alone_per_signal": plain[0] / max(plain[1], 1)})
    pd.DataFrame(rows).round(4).to_csv(os.path.join(out, "matrix_picks.csv"), index=False)
    if rows:
        print(pd.DataFrame(rows).round(3).to_string(index=False))
    hours = pd.date_range(START, END, freq="h", inclusive="left")
    on, year = np.asarray(hours >= FOLDS[0]), hours.year.to_numpy()
    res = []
    for case in SLIP:
        net, taken = portfolio(todo, case)
        res.append({"case": case, "net": grow(net[on]), "worst_drop": drop(net[on]), "trades": int((taken > 0).sum()), **{str(y): grow(net[on & (year == y)]) for y in range(2023, 2027)}})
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
