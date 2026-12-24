"""The 100 most liquid coins of each month, split into coins to search on and coins kept closed for a final test.

Usage: python strategy_lab/neutral_universe.py DAILY_DIR OUT_DIR
The split depends only on the coin's name. Coins used in the earlier 32-coin tests can only be searched on.
"""
import collections, hashlib, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coin_compare import COINS
from universe import MIN_AGE, NOT_COINS, volume

TOP, CLOSED_SHARE = 100, 45
SHARES_FROM, QUIET_WEEKEND = pd.Timestamp("2025-05-01", tz="UTC"), .45        # contracts on shares and metals hardly trade at weekends


def closed(coin):
    return coin not in COINS and int(hashlib.md5(coin.encode()).hexdigest(), 16) % 100 < CLOSED_SHARE


def main():
    files = collections.defaultdict(list)
    for f in os.listdir(sys.argv[1]):
        m = re.match(r"(.+)USDT-1d-\d{4}-\d\d\.zip$", f)
        if m and m[1] not in NOT_COINS:
            files[m[1]].append(os.path.join(sys.argv[1], f))
    with ProcessPoolExecutor(4) as ex:
        q = pd.DataFrame(dict(ex.map(volume, sorted(files.items()), chunksize=20)))
    first, off = q.apply(lambda c: c.first_valid_index()), q.index.dayofweek >= 5
    quiet = [c for c in q if first[c] >= SHARES_FROM and q[c][off].median() < QUIET_WEEKEND * q[c][~off].median()]
    q, rows = q.drop(columns=quiet), []
    for m in pd.date_range("2021-03-01", "2026-11-01", freq="MS", tz="UTC"):
        v = q[(q.index < m) & (q.index >= m - pd.DateOffset(months=1))].fillna(0).median()
        v = v[(first[v.index] <= m - pd.Timedelta(MIN_AGE)) & (v > 0)].sort_values(ascending=False)[:TOP]
        rows += [(m.strftime("%Y-%m"), i, c, round(x / 1e6, 1), int(closed(c))) for i, (c, x) in enumerate(v.items())]
    u = pd.DataFrame(rows, columns=["month", "rank", "coin", "median_daily_volume_musd", "closed"])
    u.to_csv(os.path.join(sys.argv[2], "neutral_universe.csv"), index=False)
    print("left out as shares or metals:", quiet)
    print(u.coin.nunique(), "coins,", u[u.closed == 1].coin.nunique(), "closed; coins a month", u.groupby(["month", "closed"]).size().unstack().describe().loc[["min", "50%", "max"]].to_string())


if __name__ == "__main__":
    main()
