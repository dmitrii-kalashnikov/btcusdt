"""Most liquid coins of each month, using only the month before. Delisted contracts are included.

Usage: python strategy_lab/universe.py DAILY_DIR OUT_DIR
DAILY_DIR holds the monthly 1d kline files of every USDT perpetual in Binance's archive.
"""
import collections, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pilot_scan import _read

TOP, MIN_AGE = 40, "60D"
# contracts on shares, metals, oil and indices, which are not coins
NOT_COINS = set("""SOXL SOXS SNDK XAU XAG PAXG XAUT BZ CL CRCL DRAM EWY INTC KORU MRVL MSTR MU NBIS NVDA QQQ SAMSUNG SKHYNIX SKHY SNXX SPCX TSLA
BTCDOM DEFI FOOTBALL USDC""".split())


def volume(args):
    symbol, files = args
    d = pd.concat([_read(f).iloc[:, [0, 7]].set_axis(["t", "q"], axis=1) for f in sorted(files)])
    q = pd.Series(d.q.to_numpy(float), pd.to_datetime(d.t.to_numpy(), unit="ms", utc=True))
    return symbol, q[~q.index.duplicated()]


def main():
    files = collections.defaultdict(list)
    for f in os.listdir(sys.argv[1]):
        m = re.match(r"(.+)USDT-1d-\d{4}-\d\d\.zip$", f)
        if m and m[1] not in NOT_COINS:
            files[m[1]].append(os.path.join(sys.argv[1], f))
    with ProcessPoolExecutor(4) as ex:
        q = pd.DataFrame(dict(ex.map(volume, sorted(files.items()), chunksize=20)))
    first, rows = q.apply(lambda c: c.first_valid_index()), []
    for m in pd.date_range("2021-03-01", "2026-11-01", freq="MS", tz="UTC"):
        v = q[(q.index < m) & (q.index >= m - pd.DateOffset(months=1))].fillna(0).median()
        v = v[(first <= m - pd.Timedelta(MIN_AGE)) & (v > 0)].sort_values(ascending=False)[:TOP]
        rows += [(m.strftime("%Y-%m"), i, c, round(x / 1e6, 1)) for i, (c, x) in enumerate(v.items())]
    u = pd.DataFrame(rows, columns=["month", "rank", "coin", "median_daily_volume_musd"])
    u.to_csv(os.path.join(sys.argv[2], "universe.csv"), index=False)
    print(u.groupby("month").size().describe(), u.coin.nunique(), "coins")


if __name__ == "__main__":
    main()
