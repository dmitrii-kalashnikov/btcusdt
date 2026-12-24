"""Hourly index of small, established coins, used to tell a listing effect from a move of all small coins.

Usage: python strategy_lab/listings_basket.py OUT_DIR HOURLY_AND_FUNDING_DIR...
Equal parts of every coin ranked 31 to 100 by the month before and listed 180 days or more, set back to equal parts at each 00:00 UTC.
"""
import collections, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from listings import HOURS, START, bars, rates

HERE = os.path.dirname(os.path.abspath(__file__))
BIGGEST, OLD = 30, 180


def one(args):
    coin, files, member = args
    if not files["1h"]:
        return None
    d = bars(files["1h"])
    if not len(d):
        return None
    last = d.index[d.volume > 0][-1]
    close = d.close.reindex(range(HOURS + 1)).ffill()
    price = d.open.reindex(range(HOURS + 1)).fillna(close.shift()).to_numpy()
    paid = rates(files["fundingRate"]).reindex(range(HOURS + 1)).fillna(0).to_numpy()
    day = np.arange(HOURS) // 24
    start = price[day * 24]
    use = member[day] & np.isfinite(start) & (day * 24 <= last)
    end = price[1:]                                                          # value one hour later, so that a day's move ends at the next 00:00
    move = np.where(use, end / start - 1, 0.0)
    owed = np.where(use & (np.arange(HOURS) + 1 <= last), paid[1:], 0.0)
    return use, np.nan_to_num(move), owed


def main():
    out, folders = sys.argv[1], sys.argv[2:]
    u = pd.read_csv(os.path.join(HERE, "neutral_universe.csv"), keep_default_na=False)
    first = {}
    files = collections.defaultdict(lambda: collections.defaultdict(list))
    seen = set()
    for d in folders:
        for n in os.listdir(d):
            m = re.match(r"(.+)USDT-(1d|1h|fundingRate)-(\d{4}-\d\d)\.zip$", n)
            if not m or n in seen or m[3] >= "2026-12" or n.startswith(("spot-", "prem-")):
                continue
            seen.add(n)
            if m[2] == "1d":
                first[m[1]] = min(first.get(m[1], "9"), m[3])
            else:
                files[m[1]][m[2]].append(os.path.join(d, n))
    days = pd.date_range(START, periods=HOURS // 24, freq="D")
    months, jobs = days.strftime("%Y-%m"), []
    for c, g in u[(u["rank"] >= BIGGEST)].groupby("coin"):
        old = days >= pd.Timestamp(first[c] + "-01", tz="UTC") + pd.DateOffset(months=1) + pd.Timedelta(days=OLD)       # counted from the end of its first month
        jobs.append((c, {k: files[c][k] for k in ("1h", "fundingRate")}, months.isin(g.month) & old))
    n, move, owed = np.zeros(HOURS), np.zeros(HOURS), np.zeros(HOURS)
    with ProcessPoolExecutor(4) as ex:
        for x in ex.map(one, jobs, chunksize=8):
            if x:
                n += x[0]
                move += x[1]
                owed += x[2]
    level, hour = np.ones(HOURS + 1), np.arange(HOURS)
    inside = 1 + move / np.maximum(n, 1)
    base = np.concatenate([[1.0], np.cumprod(inside[23::24])])
    level[1:] = base[hour // 24] * inside
    np.savez(os.path.join(out, "basket.npz"), open=level, funding=np.concatenate([[0.0], owed / np.maximum(n, 1)]), coins=n)
    print("coins in the basket by year", {y: np.quantile(n[::24][days.year == y], [0, .5, 1]).tolist() for y in range(2021, 2027)})


if __name__ == "__main__":
    main()
