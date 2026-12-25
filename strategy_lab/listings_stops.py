"""Short new listings with a stop, a target and a limit on how many hourly candles to wait. Method in LISTINGS_STOPS_METHOD.md.

Usage: python strategy_lab/listings_stops.py HOURLY_DIR MINUTE_DIR PRICE_DIR BASKET_DIR OUT_DIR [closed]
MINUTE_DIR: one npz per coin with one-minute bars (t in minutes since 1970, o, h, l, c). The other folders are those of listings.py.
"closed" applies OUT_DIR/listings_stops_frozen.json once to the listings kept closed, and searches nothing.
"""
import json, multiprocessing, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import listings as li
from neutral import FOLDS, drop, grow, t_weekly

HERE, HOUR0 = os.path.dirname(os.path.abspath(__file__)), int(li.START.timestamp() // 60)
STOPS, REWARDS, LIMITS = (.10, .15, .25, .40), (1, 1.5, 2, 3, 5, 8), (24, 72, 168, 336, 720)          # adverse move; target as a multiple of the stop; candles of one hour
WHEN = ("always", "takers sell")                                          # the two conditions the earlier search picked most
LARGEST_TARGET = .80                                                     # a short cannot earn more than 100%
EXITS = [(s, r, n) for s in range(len(STOPS)) for r in range(len(REWARDS)) for n in range(len(LIMITS)) if STOPS[s] * REWARDS[r] <= LARGEST_TARGET + 1e-9]
VERSIONS = [(a, w, *x) for a in range(len(li.AGES)) for w in range(len(WHEN)) for x in EXITS]
WAIT = {"base": 5, "stress": 60}                                         # minutes from the signal to the fill
JUMP = {"base": .5, "stress": 1.0}                                       # a stop fills this far from its level to the worst price of that minute, then pays slippage; never better than the next minute's open
THROUGH = .0005                                                          # a target needs a trade this far beyond it
RISK, LARGEST, SPARE, BUFFER = .01, .05, 1.5, .01                         # equity lost at a stop; largest trade; room for crowding; costs added to the stop when sizing
MIN_TRADES, BEST = 40, 5
OPEN_T, FINAL_T = 2.0, li.FINAL_T
WORST_DROP, WORST_TRADE = -.35, -.05                                     # of equity
MIN_PICKS, MIN_FORWARD = 5, 60                                           # half-years with a choice and trades in them


def prices(folder, coin, first):
    """Open, high, low by minute from the first hourly bar on. Minutes without a trade keep the last close."""
    f = np.load(os.path.join(folder, f"{coin}.npz"))
    k = f["t"] - HOUR0 - first * 60
    use = (k >= 0) & (k < li.LIFE * 60)
    k, n = k[use], li.LIFE * 60
    last = np.full(n, -1)
    last[k] = np.arange(len(k))
    last = np.maximum.accumulate(last)
    close = f["c"][use]
    out = [np.where(last >= 0, close[np.maximum(last, 0)], np.nan) for _ in range(3)]
    for a, name in zip(out, "ohl"):
        a[k] = f[name][use]
    return out


def one(args):
    """Every exit rule for one listing at one age: result after costs, minute of exit, reason (0 stop, 1 target, 2 time), and the running result at every mark."""
    i, a, case, step, exits = args
    e, first = E, int(E["first"][i])
    o, h, l = MINUTES[i]
    m0 = li.AGES[a] * 60 + WAIT[case]
    marks_n = 720 // step + 2
    p0 = o[m0]
    if e["life"][i] * 60 <= m0 or not np.isfinite(p0):
        return None
    span = slice(m0, m0 + 720 * 60)
    high, low = np.maximum.accumulate(h[span] / p0), np.minimum.accumulate(l[span] / p0)
    s, r, n = (np.array([x[q] for x in exits]) for q in range(3))
    s, r, n = np.array(STOPS)[s], np.array(REWARDS)[r], np.array(LIMITS)[n] * 60
    stop, goal = np.searchsorted(high, 1 + s - 1e-12), np.searchsorted(-low, -(1 - s * r) * (1 - THROUGH))
    x = np.minimum(np.minimum(stop, goal), n)
    why = np.where(x == n, 2, np.where(stop <= goal, 0, 1))              # both in one minute: the stop counts
    at = np.minimum(m0 + x, len(o) - 1)
    level = np.maximum(1 + s, o[at] / p0)
    hurt = np.maximum(level + JUMP[case] * np.maximum(h[at] / p0 - level, 0), o[np.minimum(at + 1, len(o) - 1)] / p0)
    fill = np.select([why == 0, why == 1], [hurt, 1 - s * r], o[at] / p0)
    slip = li.SLIP[case]
    into = m0 / 60
    owed = np.cumsum(e["funding"][i] * e["open"][i]) / p0
    paid = lambda m: owed[np.minimum(m // 60, len(owed) - 1)] - owed[m0 // 60]
    cost_in = li.FEE + slip[0 if into <= 24 else 1 if into <= 48 else 2]
    cost_out = fill * (li.FEE + np.select([why == 0, why == 1], [slip[0], 0.0], slip[2]))
    total = 1 - fill + paid(at) - cost_in - cost_out
    B, F = e["hedge_open"][1], np.cumsum(e["hedge_funding"][1] * e["hedge_open"][1])
    hour = lambda m: np.minimum(first + m // 60, li.HOURS)
    b0 = B[hour(m0)]
    group = lambda m: (B[hour(m)] - b0 - F[hour(m)] + F[hour(m0)]) / b0                                      # what small coins as a group did over the same time
    zero = (first * 60 + m0) // (step * 60)
    edge = np.clip((zero + 1 + np.arange(marks_n - 1)) * step * 60 - first * 60, m0, len(o) - 1)              # the next marks, in minutes of this listing
    running = 1 - o[edge] / p0 + paid(edge) - cost_in
    closed = edge[None, :] >= at[:, None]
    path = np.hstack([np.where(closed, total[:, None], running[None, :]), total[:, None]])
    alone = path + np.hstack([np.where(closed, group(at)[:, None], group(edge)[None, :]), group(at)[:, None]])
    return total, x, why, np.diff(path, axis=1, prepend=0.0), np.diff(alone, axis=1, prepend=0.0), zero, first * 60 + m0, np.where(why == 0, fill - 1, 0) / s


def table(case, step=168, exits=None, only=None):
    """Arrays by age, exit rule and listing. Results by week (or by step hours) start at the week of the entry."""
    exits = EXITS if exits is None else exits
    jobs = [(i, a, case, step, exits) for a in (range(len(li.AGES)) if only is None else only) for i in range(len(E["coin"]))]
    with ProcessPoolExecutor(4, multiprocessing.get_context("fork")) as ex:
        got = list(ex.map(one, jobs, chunksize=20))
    empty = next(g for g in got if g is not None)
    n = len(E["coin"])
    pack = lambda q, fill: np.stack([np.full_like(np.asarray(empty[q]), fill) if g is None else np.asarray(g[q]) for g in got])
    keep = np.array([g is not None for g in got]).reshape(-1, n)
    shape = lambda x: x.reshape(-1, n, *x.shape[1:])
    return dict(ok=keep, **{k: shape(pack(q, 0)) for q, k in enumerate(("total", "x", "why", "path", "alone", "zero", "begin", "over"))})


def setup(minutes):
    global MINUTES, MET, T, WEEK, WEEKS
    MINUTES = [prices(minutes, c, f) for c, f in zip(E["coin"], E["first"])]
    keep = [li.WHEN.index(w) for w in WHEN]
    MET = np.stack([li.conditions(E, a)[keep] for a in range(len(li.AGES))])
    WEEKS = li.HOURS // 168


def size(stop, begin, end, before):
    """Share of equity in one trade: 1% of equity is lost at the stop, at most 5%, and less if 1.5 times the most trades open at once in the year before would pass 1x."""
    z = min(LARGEST, RISK / (stop + BUFFER))
    m = (begin >= before - 525600) & (begin < before)
    t = np.concatenate([np.column_stack([begin[m], np.ones(m.sum())]), np.column_stack([end[m], -np.ones(m.sum())])])
    most = np.cumsum(t[np.lexsort((t[:, 1], t[:, 0])), 1]).max() if len(t) else 0
    return min(z, 1 / max(SPARE * most, 1))


def by_week(path, zero):
    out = np.zeros(WEEKS + 8)
    np.add.at(out, zero[:, None] + np.arange(path.shape[1]), path)
    return out[:WEEKS]


def series():
    """Weekly result of every version at its size before crowding, without looking at dates of choice."""
    S = np.zeros((len(VERSIONS), WEEKS))
    where = {x: k for k, x in enumerate(EXITS)}
    for v, (a, w, *x) in enumerate(VERSIONS):
        m = MET[a][w] & T["base"]["ok"][a]
        S[v] = by_week(T["base"]["path"][a, m, where[tuple(x)]], T["base"]["zero"][a, m]) * min(LARGEST, RISK / (STOPS[x[0]] + BUFFER))
    return S, where


def near(v):
    a, w, s, r, n = VERSIONS[v]
    c = [(a + d, w, s, r, n) for d in (-1, 1)] + [(a, w, s + d, r, n) for d in (-1, 1)] + [(a, w, s, r + d, n) for d in (-1, 1)] + [(a, w, s, r, n + d) for d in (-1, 1)]
    return [INDEX[x] for x in c if x in INDEX]


INDEX = {v: k for k, v in enumerate(VERSIONS)}


def choose(S, where, w):
    """The version whose own and neighbours' average weekly t before week w is highest, among those that pass the simple checks."""
    t, best, b = t_weekly(S[:, :w]), None, T["base"]
    over = b["ok"][:, :, None] & (b["begin"][:, :, None] + b["x"] < w * 10080)
    worst = [min(np.where(over, b["total"], 0)[:, :, [k for k, x in enumerate(EXITS) if x[0] == s]].min(), 0) for s in range(len(STOPS))]      # in any listing, at any age
    for v, (a, c, *x) in enumerate(VERSIONS):
        net = S[v, :w]
        if net.sum() <= 0:
            continue
        m = MET[a][c] & T["base"]["ok"][a] & (T["base"]["begin"][a] < w * 10080)
        each = T["base"]["path"][a, m, where[tuple(x)]]
        done = T["base"]["zero"][a, m][:, None] + np.arange(each.shape[1]) < w                              # only what was known by then
        each = (each * done).sum(axis=1)
        if len(each) < MIN_TRADES or np.sort(each)[:-BEST].sum() <= 0 or each.sum() + BEST * min(each.min(), worst[x[0]]) <= 0:
            continue
        half = np.argsort(T["base"]["begin"][a, m], kind="stable")
        if each[half[:len(half) // 2]].sum() <= 0 or each[half[len(half) // 2:]].sum() <= 0:
            continue
        score = float(np.mean([t[v], *t[near(v)]]))
        if best is None or score > best[0]:
            best = (score, v)
    return best


def account(plan, case):
    """Daily result of versions traded in turn. plan: (first week, last week, version, size). Never more than 1x of equity at once."""
    rows = []
    for begin_w, end_w, v, z in plan:
        a, c, *x = VERSIONS[v]
        t = table(case, 24, [tuple(x)], [a])
        m = MET[a][c] & t["ok"][0] & (t["begin"][0] >= begin_w * 10080) & (t["begin"][0] < end_w * 10080)
        for i in np.flatnonzero(m):
            rows.append((t["begin"][0, i], t["begin"][0, i] + t["x"][0, i, 0], z, t["path"][0, i, 0], t["alone"][0, i, 0], t["zero"][0, i], E["coin"][i], t["total"][0, i, 0], t["why"][0, i, 0], t["over"][0, i, 0]))
    n = li.HOURS // 24
    day, alone, used, now, skipped, done = np.zeros(n + 40), np.zeros(n + 40), np.zeros(n + 40), [], 0, []
    for begin, end, z, path, own, zero, coin, total, why, over in sorted(rows, key=lambda r: (r[0], r[6])):
        now = [q for q in now if q[0] > begin]
        if sum(q[1] for q in now) + z > 1 + 1e-9:
            skipped += 1
            continue
        now.append((end, z))
        day[zero:zero + len(path)] += path * z
        alone[zero:zero + len(path)] += own * z
        used[begin // 1440:end // 1440 + 1] += z
        done.append((coin, str((li.START + pd.Timedelta(minutes=int(begin))).date()), ("stop", "target", "time")[why], round((end - begin) / 60, 1), total, z, total * z, over))
    return day[:n], alone[:n], used[:n], skipped, pd.DataFrame(done, columns=["coin", "day", "closed_by", "candles", "result", "size", "of_equity", "stop_loss_against_plan"])


def report(plan, start):
    rows, tables = [], {}
    year = (li.START + pd.to_timedelta(np.arange(li.HOURS // 24), unit="D")).year.to_numpy()
    for case in ("base", "stress"):
        day, alone, used, skipped, d = account(plan, case)
        on = start * 7
        week = lambda x: np.add.reduceat(x[on:], np.arange(0, len(x) - on, 7))
        win = lambda k: float((d.closed_by == k).mean()) if len(d) else 0.0
        rows.append({"case": case, "net": grow(day[on:]), "net_same_size": float(day[on:].sum()), "worst_drop": drop(day[on:]), **{str(y): grow(day[on:][year[on:] == y]) for y in range(2021, 2027) if y >= year[on]},
                     "weekly_t": float(t_weekly(week(day))), "over_small_coins": float(alone[on:].sum()), "over_t": float(t_weekly(week(alone))), "trades": len(d), "won": float((d.result > 0).mean()) if len(d) else 0.0,
                     "by_target": win("target"), "by_stop": win("stop"), "by_time": win("time"), "worst_trade_of_equity": float(d.of_equity.min()) if len(d) else 0.0, "skipped": skipped, "average_exposure": float(used[on:].mean())})
        tables[case] = d
    return pd.DataFrame(rows), tables["base"]


def safe(r):
    return {"worst drop": bool(r.worst_drop.iloc[0] >= WORST_DROP), "worst trade": bool(r.worst_trade_of_equity.iloc[0] >= WORST_TRADE)}


def preflight(listed):
    """Are all listings and prices there? Looks at no result."""
    n, bad = np.arange(li.LIFE) * 60, []
    for i, (o, _, _) in enumerate(MINUTES):
        live = np.arange(li.LIFE) <= E["life"][i]
        if any(E["life"][i] * 60 > m and not np.isfinite(o[m]) for a in li.AGES for m in (a * 60 + 5, a * 60 + 60)) or (np.abs(o[n] / E["open"][i] - 1) < .01)[live].mean() < .99:
            bad.append(str(E["coin"][i]))
    found = {"listings without prices": sorted(set(listed.coin) - set(E["coin"])), "minute and hourly prices differ or have holes": bad, "listings with a month without funding": int(E["no_funding"])}
    print("data check:", found, flush=True)
    return not any(found.values())


def grid(where):
    """One line for each version on all open listings, one after another at the size before crowding."""
    rows, b = [], T["base"]
    for a, w, *x in VERSIONS:
        k, m = where[tuple(x)], MET[a][w] & b["ok"][a]
        r, why, c = b["total"][a, m, k], b["why"][a, m, k], b["x"][a, m, k] / 60
        z = min(LARGEST, RISK / (STOPS[x[0]] + BUFFER))
        mid = lambda q: float(np.median(c[why == q])) if (why == q).any() else np.nan
        rows.append({"hours_after_listing": li.AGES[a], "when": WHEN[w], "stop": STOPS[x[0]], "reward_to_risk": REWARDS[x[1]], "candle_limit": LIMITS[x[2]], "trades": len(r), "by_target": (why == 1).mean(), "by_stop": (why == 0).mean(), "by_time": (why == 2).mean(),
                     "median_candles_to_target": mid(1), "median_candles_to_stop": mid(0), "average_result": r.mean(), "average_when_time_ran_out": r[why == 2].mean() if (why == 2).any() else np.nan, "net_of_equity": r.sum() * z,
                     "net_of_equity_stress": T["stress"]["total"][a, m, k].sum() * z, "weekly_t": float(t_weekly(by_week(b["path"][a, m, k], b["zero"][a, m]))), "worst_result": r.min()})
    return pd.DataFrame(rows)


def name(v):
    a, w, s, r, n = VERSIONS[v]
    return {"hours_after_listing": li.AGES[a], "when": WHEN[w], "stop": STOPS[s], "reward_to_risk": REWARDS[r], "candle_limit": LIMITS[n]}


def main():
    global E, T
    hourly, minutes, price, basket, out = sys.argv[1:6]
    side = int("closed" in sys.argv[6:])
    listed = pd.read_csv(os.path.join(HERE, "listings.csv"), keep_default_na=False)
    E = li.load(hourly, price, basket, listed[listed.closed == side])
    setup(minutes)
    frozen = os.path.join(out, "listings_stops_frozen.json")
    print("listings", len(E["coin"]), "| versions", len(VERSIONS), flush=True)
    complete = preflight(listed[listed.closed == side])
    if side:
        f = json.load(open(frozen))
        assert complete, "data is missing: nothing was scored"
        assert all(f[k] == x for k, x in name(f["version"]).items()) and 0 < f["size"] <= min(LARGEST, RISK / (f["stop"] + BUFFER)) + 1e-12, "not the frozen version"
        print("frozen at commit", f["commit"])
        r, d = report([(0, WEEKS, f["version"], f["size"])], 0)
        r.round(4).to_csv(os.path.join(out, "listings_stops_closed_results.csv"), index=False)
        d.round(4).to_csv(os.path.join(out, "listings_stops_closed_trades.csv"), index=False)
        print(name(f["version"]), "size", f["size"])
        print(r.round(3).to_string(index=False))
        checks = {"profit": bool((r.net > 0).all()), "steady": bool(r.weekly_t[0] >= FINAL_T), "more than small coins as a group": bool(r.over_t[0] >= FINAL_T), **safe(r)}
        print("PASS" if all(checks.values()) else "FAIL", checks)
        return
    if os.path.exists(frozen):
        os.remove(frozen)                                                # it exists only after this run says go
    T = {c: table(c) for c in ("base", "stress")}
    S, where = series()
    g = grid(where)
    g.round(4).to_csv(os.path.join(out, "listings_stops_grid.csv"), index=False)
    cuts, plan = [int((f - li.START) / pd.Timedelta("7D")) for f in FOLDS] + [WEEKS], []
    begin_end = lambda v: (T["base"]["begin"][VERSIONS[v][0]], T["base"]["x"][VERSIONS[v][0], :, where[VERSIONS[v][2:]]])
    def planned(v, w):
        m = MET[VERSIONS[v][0]][VERSIONS[v][1]] & T["base"]["ok"][VERSIONS[v][0]]
        b, x = begin_end(v)
        return size(STOPS[VERSIONS[v][2]], b[m], b[m] + x[m], w * 10080)
    for a, b in zip(cuts, cuts[1:]):
        got = choose(S, where, a)
        if got:
            plan.append((a, b, got[1], planned(got[1], a)))
    picks = pd.DataFrame([{"scored_from": str((li.START + pd.Timedelta(weeks=p[0])).date()), **name(p[2]), "size": p[3]} for p in plan])
    print("chosen at the start of each half-year\n" + (picks.round(3).to_string(index=False) if len(picks) else "nothing"))
    picks.round(4).to_csv(os.path.join(out, "listings_stops_picks.csv"), index=False)
    forward, d = report(plan, cuts[0])
    best = choose(S, where, WEEKS)
    print("share of versions with a net profit", round(float((g.net_of_equity > 0).mean()), 3), "| also under stress", round(float((g.net_of_equity_stress > 0).mean()), 3))
    rows, checks = [forward.assign(run="chosen each half-year, 2023 on")], {"half-year choices made money": bool((forward.net > 0).all()),
              "enough half-year choices and trades": len(plan) >= MIN_PICKS and bool(forward.trades[0] >= MIN_FORWARD), "half-year choices above small coins": bool((forward.over_small_coins > 0).all())}
    if best:
        v = best[1]
        z = planned(v, WEEKS)
        r, d = report([(0, WEEKS, v, z)], 0)
        rows.append(r.assign(run="last choice on all open listings"))
        years = r.loc[0, [str(y) for y in range(2021, 2027)]].astype(float)
        checks |= {"profit": bool((r.net > 0).all()), "steady": bool(r.weekly_t[0] >= OPEN_T), "at least 4 of 6 years": bool((years > 0).sum() >= 4), "above small coins": bool((r.over_small_coins > 0).all()), **safe(r)}
        print("version to freeze:", name(v), "size", round(z, 4))
        d.round(4).to_csv(os.path.join(out, "listings_stops_trades.csv"), index=False)
    r = pd.concat(rows)
    r.insert(0, "run", r.pop("run"))
    r.round(4).to_csv(os.path.join(out, "listings_stops_results.csv"), index=False)
    print(r.round(3).to_string(index=False))
    go = bool(best) and all(checks.values())
    print("GO TO THE CLOSED LISTINGS" if go else "STOP HERE", checks)
    if go:
        commit = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        json.dump({"version": v, "size": z, **name(v), "commit": commit}, open(frozen, "w"), indent=1)


if __name__ == "__main__":
    main()
