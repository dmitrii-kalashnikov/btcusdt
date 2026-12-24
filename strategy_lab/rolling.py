"""Find a trend pattern and a false-signal filter on recent months, trade the next month, move on, repeat.

Usage: python strategy_lab/rolling.py KLINE_DIR OUT_DIR
Registered in EXPERIMENT_LEDGER.md (strategy-lab-rolling-v1) before scoring.
Trades March 2022 to November 2026. December 2026 must not be in KLINE_DIR.
"""
import itertools, multiprocessing, os, sys, warnings
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_scan as p
import signal_scan as ss
from coin_compare import COINS
from elliott import indicators, setups
from sessions import in_session

SLOW = ["wave 3", "20-day breakout", "squeeze breakout", "RSI pullback", "average bounce", "engulfing bar"]   # 4-hour bars
FAST = ["1h day breakout", "1h wave 3"]
PATTERNS = SLOW + FAST
TRENDS = ["bitcoin trend", "coin trend"]
FILTERS = ["none", "volume surge", "strong close", "ADX over 25", "both trends agree", "high volatility", "funding not crowded", "New York hours"]
REWARDS = (2.0, 4.0)
STOP = {**dict.fromkeys(SLOW, 2.0), **dict.fromkeys(FAST, 4.0)}          # in ATRs of the pattern's own bars
HOURS = {**dict.fromkeys(SLOW, 240), **dict.fromkeys(FAST, 48)}
GRID = list(itertools.product(PATTERNS, TRENDS, FILTERS, REWARDS))
RISK, MAX_TRADE = 0.01, 0.25
FIRST, END = pd.Timestamp("2022-03-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC")
PRIMARY = (6, 3)                                                         # months learned from, patterns traded
PROCEDURES = [(w, k) for w in (3, 6, 12) for k in (1, 3)]
MIN_TRADES, MIN_T = 20, 2.0
SHIFTS, STEP = 1000, 4
CASH = {2022: 2.09, 2023: 5.28, 2024: 5.18, 2025: 4.21, 2026: 3.8}       # Treasury bills, % a year; 2026 approximate
MODEL_MONTHS, MODEL_EDGE = 12, 0.1

warnings.filterwarnings("ignore", message="Unknown solver options")            # newer scipy with the pinned scikit-learn


def adx(b, n=14):
    up, dn, pc = b.h.diff(), -b.l.diff(), b.c.shift()
    tr = pd.concat([b.h - b.l, (b.h - pc).abs(), (b.l - pc).abs()], axis=1).max(axis=1)
    e = lambda x: x.ewm(alpha=1 / n, adjust=False).mean()
    pdi, mdi = e(up.where((up > dn) & (up > 0), 0.0)) / e(tr), e(dn.where((dn > up) & (dn > 0), 0.0)) / e(tr)
    return e(((pdi - mdi).abs() / (pdi + mdi)).fillna(0.0)) * 100


def find(b, fast):
    """{pattern: [(bar, side)]}, decided at that bar's close."""
    c, up, dn = b.c, {}, {}
    over = lambda level: (c > level) & (c.shift() <= level)
    under = lambda level: (c < level) & (c.shift() >= level)
    if fast:
        up[FAST[0]], dn[FAST[0]] = over(b.h.rolling(24).max().shift()), under(b.l.rolling(24).min().shift())
    else:
        up[SLOW[1]], dn[SLOW[1]] = over(b.h.rolling(120).max().shift()), under(b.l.rolling(120).min().shift())
        mid, sd = c.rolling(20).mean(), c.rolling(20).std()
        w = (sd / mid).shift()
        tight = w < w.rolling(120).quantile(.25)
        up[SLOW[2]], dn[SLOW[2]] = tight & over(mid + 2 * sd), tight & under(mid - 2 * sd)
        r = p.rsi(c, 14)
        up[SLOW[3]], dn[SLOW[3]] = (r > 40) & (r.shift() <= 40), (r < 60) & (r.shift() >= 60)
        a = c.ewm(span=50, adjust=False).mean()                           # touches the average and closes back on its side
        up[SLOW[4]] = (c.shift() > a.shift()) & (b.l < a) & (c > a) & (c > b.o)
        dn[SLOW[4]] = (c.shift() < a.shift()) & (b.h > a) & (c < a) & (c < b.o)
        o1, c1 = b.o.shift(), c.shift()
        up[SLOW[5]] = (c1 < o1) & (c > b.o) & (c > o1) & (b.o <= c1) & (c > b.h.shift())
        dn[SLOW[5]] = (c1 > o1) & (c < b.o) & (c < o1) & (b.o >= c1) & (c < b.l.shift())
    out = {n: [(i, 1) for i in np.flatnonzero(up[n])] + [(i, -1) for i in np.flatnonzero(dn[n])] for n in up}
    out[FAST[1] if fast else SLOW[0]] = [(s[0], s[1]) for s in setups(b, 3, with_trend=False)]
    return {n: sorted(v) for n, v in out.items()}


def coin_signals(k, fund, btc):
    """{pattern: rows of (hour decided, side, stop share, trend flags, filter flags, exit hours, features)}."""
    c1, out = k.c.to_numpy(), {}
    four, kb = p.bars(k, "4h"), p.bars(btc, "4h")
    known = lambda s: s.set_axis(s.index + pd.Timedelta("3h")).reindex(k.index, method="ffill").to_numpy()
    gap = lambda b: b.c / b.c.rolling(300).mean() - 1
    trend = [known(gap(kb)), known(gap(four))]
    btc_vol = known(kb.c.pct_change().rolling(42).std())
    crowd = fund.groupby(level=0).sum().rolling(9).mean().reindex(k.index, method="ffill").to_numpy()
    ny = in_session(k.index + pd.Timedelta("1h"))["New York"]
    for b, fast in ((four, False), (k, True)):
        atr = indicators(b)[0]
        rel = pd.Series(atr / b.c.to_numpy(), b.index)
        surge = (b.v / b.v.rolling(20).mean().shift()).to_numpy()
        place = ((b.c - b.l) / (b.h - b.l)).fillna(.5).to_numpy()
        calm = (rel / rel.rolling(2160 if fast else 540).median()).to_numpy()
        power, r = adx(b).to_numpy(), p.rsi(b.c, 14).to_numpy()
        at = np.arange(len(k)) if fast else k.index.get_indexer(b.index + pd.Timedelta("3h"))
        for name, found in find(b, fast).items():
            rows = []
            for i, side in found:
                t = at[i]
                if t < 330 * 4 or not atr[i] > 0:
                    continue
                stop, end = STOP[name] * rel.iloc[i], min(t + HOURS[name], len(c1))
                move = side * (c1[t:end] / c1[t] - 1)
                exits = []
                for m in REWARDS:
                    hit = np.flatnonzero((move <= -stop) | (move >= m * stop))
                    exits.append(t + hit[0] if len(hit) else end)
                g = [side * x[t] for x in trend]
                close = place[i] if side > 0 else 1 - place[i]
                flags = [True, surge[i] > 1.5, close >= .75, power[i] > 25, g[0] > 0 and g[1] > 0, calm[i] > 1,
                         side * crowd[t] <= .0001 + 1e-9, bool(ny[t])]
                feats = [stop, np.log(max(surge[i], .05)), close, power[i], g[0], g[1], np.log(calm[i]), side * crowd[t] * 1e4,
                         side * (r[i] - 50), btc_vol[t], float(ny[t]), side]
                rows.append((int(t), side, stop, [x > 0 for x in g], [bool(f) for f in flags], exits, np.nan_to_num(feats, posinf=0, neginf=0)))
            out[name] = rows
    return out


def load_coin(args):
    data_dir, c = args
    p.LOCKED = "none"                                                     # 2026 is opened here on purpose, up to November
    (k, fund), btc = p.load(data_dir, c + "USDT", fill_gaps=True), p.load(data_dir, "BTCUSDT", fill_gaps=True)[0]
    if btc.index[-1] >= END:
        raise ValueError("December 2026 must stay closed")
    k = k.loc[:k.index[k.v > 0][-1]]                                      # archives go on with flat prices after a delisting
    price = k.o.shift(-1) / k.o - 1
    held = price - fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    return c, price, held, coin_signals(k, fund, btc)


def prepare(data_dir):
    global IDX, P, R, SIG
    with ProcessPoolExecutor(4) as ex:
        got = list(ex.map(load_coin, [(data_dir, c) for c in COINS]))
    IDX = got[COINS.index("BTC")][1].index
    assert all(g[1].index[0] == IDX[0] for g in got)
    P, R = (pd.DataFrame({g[0]: g[i] for g in got}).reindex(IDX).fillna(0.0).to_numpy(np.float32) for i in (1, 2))
    SIG = {g[0]: g[3] for g in got}


def version_trades(v):
    """[(hour, coin, weight, exit hour)] for one version, one trade at a time per coin."""
    name, trend, filt, reward = GRID[v]
    a, f, x, out = TRENDS.index(trend), FILTERS.index(filt), REWARDS.index(reward), []
    for j, c in enumerate(COINS):
        free = 0
        for t, side, stop, tr, fl, exits, _ in SIG[c][name]:
            if tr[a] and fl[f] and t >= free:
                out.append((t, j, side * min(RISK / stop, MAX_TRADE), exits[x]))
                free = exits[x] + 1
    return out


def weights(trades):
    W = np.zeros((len(IDX), len(COINS)), np.float32)
    for t, j, w, e in trades:
        W[t:e, j] += w
    return W / np.maximum(np.abs(W).sum(axis=1, keepdims=True), 1.0)


def returns(W, slip, delay):
    """Hourly net return, position held and cost. Costs include keeping the weights constant as prices move."""
    H = np.zeros_like(W)
    H[1 + delay:] = W[:-1 - delay]
    turn = np.abs(np.diff(H, axis=0, prepend=np.zeros((1, H.shape[1]), H.dtype))).sum(axis=1) + np.abs(H * P).sum(axis=1)
    cost = turn * (ss.FEE + slip)
    return (H * R).sum(axis=1, dtype=float) - cost, H, cost


def daily(v):
    tr = version_trades(v)
    net, H, cost = returns(weights(tr), **ss.CASES["base"])
    n = len(IDX) // STEP
    np.frombuffer(HELD, np.float32).reshape(len(GRID), n, len(COINS))[v] = H[::STEP]
    np.frombuffer(COST, np.float32).reshape(len(GRID), n)[v] = cost.reshape(-1, STEP).sum(axis=1)
    return net.reshape(-1, 24).sum(axis=1), np.bincount(np.array([t[0] // 24 for t in tr], int), minlength=len(IDX) // 24), tr


def months():
    return pd.date_range(FIRST, END, freq="MS")


def choose(D, N, window, k):
    """Versions traded in each month, using only days before that month. An empty list means no trading."""
    day = lambda x: int((x - IDX0).days)
    z = lambda x: np.concatenate([np.zeros((len(x), 1)), np.cumsum(x, axis=1)], axis=1)
    S, Q, C, out = z(D), z(D ** 2), z(N), []
    for m in months()[:-1]:
        a, b = day(m - pd.DateOffset(months=window)), day(m)
        h, n = (a + b) // 2, b - a
        total = S[:, b] - S[:, a]
        sd = np.sqrt(np.maximum((Q[:, b] - Q[:, a]) / n - (total / n) ** 2, 1e-18))
        ok = (C[:, b] - C[:, a] >= MIN_TRADES) & (S[:, h] > S[:, a]) & (S[:, b] > S[:, h]) & (total / sd / np.sqrt(n) >= MIN_T)
        picks, seen = [], set()
        for v in np.argsort(-np.where(ok, total, -np.inf), kind="stable"):
            if not ok[v] or len(picks) == k:
                break
            if GRID[v][0] not in seen:
                picks.append(int(v))
                seen.add(GRID[v][0])
        out.append(picks)
    return out


def quick(D, picks):
    """Sum of the picks' daily returns in their own months. Used for the real and the slid runs alike."""
    edge = [int((m - IDX0).days) for m in months()]
    return sum(D[q, a:b].sum(axis=1).mean() for q, a, b in zip(picks, edge, edge[1:]) if q)


def slide(s):
    n = len(IDX) // STEP
    H = np.frombuffer(HELD, np.float32).reshape(len(GRID), n, len(COINS))
    C = np.frombuffer(COST, np.float32).reshape(len(GRID), n)
    x = np.empty((len(GRID), n), np.float32)
    x[:, s:] = np.einsum("vtc,tc->vt", H[:, :n - s], R4[s:])
    x[:, :s] = np.einsum("vtc,tc->vt", H[:, n - s:], R4[:s])
    d = (x - np.roll(C, s, axis=1)).reshape(len(GRID), -1, 24 // STEP).sum(axis=2, dtype=float)
    nd = np.roll(NTR, s * STEP // 24, axis=1)
    return [quick(d, choose(d, nd, *q)) for q in PROCEDURES]


def traded(picks, versions):
    """Trades decided inside each month by that month's picks, each held to its own exit."""
    edge, out = IDX.searchsorted(months()), []
    for q, a, b in zip(picks, edge, edge[1:]):
        for v in q:
            out += [(t, j, w / len(q), e, v) for t, j, w, e in versions[v] if a <= t < b]
    return out


def net_of(j, t, side, e):
    e = min(e, len(IDX) - 1)
    return side * (CUM[e + 1, j] - CUM[t + 1, j]) - 2 * (ss.FEE + .0003)


def model_trades():
    """One pilot model on all patterns: a fresh logistic regression each month decides which signals are false."""
    rows = []
    for j, c in enumerate(COINS):
        for n, name in enumerate(PATTERNS):
            for t, side, stop, tr, _, exits, f in SIG[c][name]:
                if tr[0]:
                    rows.append((t, j, side, stop, exits[0], net_of(j, t, side, exits[0]) / stop, *f, *np.eye(len(PATTERNS))[n]))
    x = np.array(sorted(rows, key=lambda r: r[:2]))
    t, e, y, X = x[:, 0], x[:, 4], x[:, 5], x[:, 6:]
    take = np.zeros(len(x), bool)
    ms = months()
    for m, nxt in zip(ms, ms[1:]):
        a, b, z = IDX.searchsorted(m - pd.DateOffset(months=MODEL_MONTHS)), IDX.searchsorted(m), IDX.searchsorted(nxt)
        train, new = (t >= a) & (e + 1 < b), np.flatnonzero((t >= b) & (t < z))
        win = y[train] > 0
        if len(new) and 50 < win.sum() < len(win) - 50:
            fit = make_pipeline(StandardScaler(), LogisticRegression(C=.1, max_iter=500)).fit(X[train], win)
            q = fit.predict_proba(X[new])[:, 1]
            take[new] = q * y[train][win].mean() + (1 - q) * y[train][~win].mean() > MODEL_EDGE
    free, out, used = {}, [], []
    for i in np.flatnonzero(take):
        if t[i] >= free.get(x[i, 1], 0):
            free[x[i, 1]] = e[i] + 1
            out.append((int(t[i]), int(x[i, 1]), x[i, 2] * min(RISK / x[i, 3], MAX_TRADE), int(e[i])))
            used.append(i)
    # luck: the same number of signals drawn at random from the same months
    size, pool = np.minimum(RISK / x[:, 3], MAX_TRADE) * x[:, 3] * y, (t >= IDX.searchsorted(FIRST))
    month = IDX[t.astype(int)].year.to_numpy() * 12 + IDX[t.astype(int)].month.to_numpy()
    rng, fake = np.random.default_rng(7), np.zeros(SHIFTS)
    for m in np.unique(month[used]):
        at, n = np.flatnonzero(pool & (month == m)), int((month[used] == m).sum())
        fake += np.array([size[rng.choice(at, n, replace=False)].sum() for _ in range(SHIFTS)])
    kept = pool & take
    print(f"model: signals {pool.sum()}, kept {kept.sum()}, winners before {(y[pool] > 0).mean():.3f}, after {(y[kept] > 0).mean() if kept.any() else 0:.3f}, "
          f"average result in stops before {y[pool].mean():.4f}, after {y[kept].mean() if kept.any() else 0:.4f}")
    return out, float((fake >= size[used].sum()).mean())


def filter_table():
    """What each filter removes, on every trend signal since March 2022, each taken on its own with a 1:2 target."""
    rows, a = [], IDX.searchsorted(FIRST)
    for j, c in enumerate(COINS):
        for name in PATTERNS:
            for t, side, stop, tr, fl, exits, _ in SIG[c][name]:
                if t >= a and tr[0]:
                    rows.append((name in FAST, IDX[t].year, net_of(j, t, side, exits[0]) / stop, *fl))
    d = pd.DataFrame(rows, columns=["fast", "year", "r", *FILTERS])
    out = []
    for fast, g in d.groupby("fast"):
        win = g.r > 0
        for f in FILTERS:
            k = g[f]
            out.append({"bars": "1h" if fast else "4h", "filter": f, "signals": int(k.sum()), "false_removed": (~k & ~win).sum() / (~win).sum(),
                        "winners_lost": (~k & win).sum() / win.sum(), "win_rate": win[k].mean(), "avg_result_in_stops": g.r[k].mean(),
                        **{f"avg_{y}": g.r[k & (g.year == y)].mean() for y in sorted(d.year.unique())}})
    return pd.DataFrame(out)


def chosen_filters(picks, versions):
    """The same count for the filters actually chosen, on the months after the choice."""
    edge, res = IDX.searchsorted(months()), []
    for q, a, b in zip(picks, edge, edge[1:]):
        for v in q:
            name, trend, filt, reward = GRID[v]
            for j, c in enumerate(COINS):
                for t, side, stop, tr, fl, exits, _ in SIG[c][name]:
                    if filt != "none" and a <= t < b and tr[TRENDS.index(trend)]:
                        res.append((fl[FILTERS.index(filt)], net_of(j, t, side, exits[REWARDS.index(reward)]) / stop))
    if not res:
        return "no filter was chosen"
    k, r = (np.array(z) for z in zip(*res))
    k, w = k.astype(bool), r > 0
    return (f"chosen filters on new months: {len(r)} signals, {k.sum()} kept, false removed {(~k & ~w).sum() / (~w).sum():.3f}, winners lost {(~k & w).sum() / w.sum():.3f}, "
            f"average in stops {r.mean():.4f} before, {r[k].mean():.4f} after")


def main():
    global HELD, COST, R4, NTR, IDX0, CUM
    data_dir, out = sys.argv[1:3]
    prepare(data_dir)
    IDX0, n = IDX[0], len(IDX) // STEP
    R4 = R.reshape(n, STEP, -1).sum(axis=1)
    CUM = np.vstack([np.zeros(len(COINS)), np.cumsum(R.astype(float), axis=0)])
    HELD, COST = (multiprocessing.RawArray("f", len(GRID) * n * m) for m in (len(COINS), 1))
    ctx = multiprocessing.get_context("fork")
    with ProcessPoolExecutor(4, ctx) as ex:
        res = list(ex.map(daily, range(len(GRID)), chunksize=8))
    D, NTR, versions = np.stack([r[0] for r in res]), np.stack([r[1] for r in res]).astype(float), [r[2] for r in res]
    rng = np.random.default_rng(7)
    shifts = rng.choice(np.arange(30, len(IDX) // 24 - 30), SHIFTS, replace=False) * (24 // STEP)
    with ProcessPoolExecutor(4, ctx) as ex:
        fake = np.array(list(ex.map(slide, shifts, chunksize=25)))
    real = [choose(D, NTR, *q) for q in PROCEDURES]
    score = np.array([quick(D, q) for q in real])

    a, year = IDX.searchsorted(FIRST), IDX.year.to_numpy()
    grow = lambda x: float(np.prod(1 + x) - 1)

    def drop(x):
        e = np.concatenate([[1.0], np.cumprod(1 + x)])
        return float((e / np.maximum.accumulate(e) - 1).min())

    def row(label, trades, luck, idle):
        r = {"procedure": label}
        for case in ("base", "stress"):
            x = returns(weights([t[:4] for t in trades]), **ss.CASES[case])[0]
            r[case] = grow(x[a:])
            if case == "base":
                r["worst_drop"] = drop(x[a:])
                r.update({str(y): grow(x[a:][year[a:] == y]) for y in range(2022, 2027)})
        return {**r, "trades": len(trades), "idle_months": idle, "luck_p": luck}

    rows = [row(f"learn {w} months, trade {k}", traded(q, versions), (fake[:, i] >= score[i]).mean(), sum(not z for z in q))
            for i, ((w, k), q) in enumerate(zip(PROCEDURES, real))]
    mt, mp = model_trades()
    used = {(IDX[t[0]].year, IDX[t[0]].month) for t in mt}
    rows.append(row("pilot model", mt, mp, len(real[0]) - len(used)))
    btc = np.where(np.arange(len(IDX)) >= a, R[:, COINS.index("BTC")], 0).astype(float)[a:]
    rows.append({"procedure": "hold bitcoin", "base": grow(btc), "worst_drop": drop(btc), **{str(y): grow(btc[year[a:] == y]) for y in range(2022, 2027)}})
    share = {2022: 10 / 12, 2026: 11 / 12}
    bills = {str(y): r / 100 * share.get(y, 1) for y, r in CASH.items()}
    rows.append({"procedure": "Treasury bills", "base": np.prod([1 + v for v in bills.values()]) - 1, **bills})
    s = pd.DataFrame(rows)
    s.round(4).to_csv(os.path.join(out, "rolling_results.csv"), index=False)
    print(s.round(3).to_string(index=False))
    both = (fake.max(axis=1) >= score.max()).mean()
    print("best of the six procedures, luck p", both, "| slid runs, median and 95th percentile", np.quantile(fake, [.5, .95], axis=0).round(3).tolist(), "real", score.round(3).tolist())

    mi, picks = PROCEDURES.index(PRIMARY), []
    for (w, k), q in zip(PROCEDURES, real):
        for m, z in zip(months(), q):
            d0 = (m - IDX0).days
            for v in z or [None]:
                picks.append({"learn_months": w, "trade": k, "month": m.strftime("%Y-%m"), "version": "no trading" if v is None else " / ".join(map(str, GRID[v])),
                              "net_when_chosen": None if v is None else D[v, (m - pd.DateOffset(months=w) - IDX0).days:d0].sum(),
                              "net_next_month": None if v is None else D[v, d0:d0 + m.days_in_month].sum()})
    pk = pd.DataFrame(picks)
    pk.round(4).to_csv(os.path.join(out, "rolling_picks.csv"), index=False)
    print(pk[pk.version != "no trading"].groupby(["learn_months", "trade"]).agg(picks=("version", "size"), then=("net_when_chosen", "mean"), next=("net_next_month", "mean"), good=("net_next_month", lambda v: (v > 0).mean())).round(4).to_string())
    f = filter_table()
    f.round(4).to_csv(os.path.join(out, "rolling_filters.csv"), index=False)
    print(f.round(3).to_string(index=False))
    print(chosen_filters(real[mi], versions))
    tot = np.array([grow(d[(FIRST - IDX0).days:]) for d in D])
    print("single versions with a profit over the whole period:", int((tot > 0).sum()), "of", len(GRID), "best", tot.max().round(3), GRID[int(tot.argmax())])
    r = s.iloc[mi]
    checks = {"profit": r.base > 0 and r.stress > 0, "beats bills": min(r.base, r.stress) > s.base.iloc[-1], "not luck": r.luck_p < .05}
    print("PRIMARY", PRIMARY, "PASS" if all(checks.values()) else "FAIL", {x: bool(v) for x, v in checks.items()})


if __name__ == "__main__":
    main()
