"""Every new USDT perpetual, split into listings to search on and listings kept closed for a final test.

Usage: python strategy_lab/listings_universe.py DAILY_DIR SPOT_FIRST_JSON OUT_DIR
SPOT_FIRST_JSON: first day of every Binance spot pair. The split depends only on the coin's name.
"""
import collections, hashlib, json, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coin_compare import COINS
from neutral_universe import QUIET_WEEKEND, SHARES_FROM
from universe import NOT_COINS, volume

MORE_SHARES = set("IWM EWZ XLE ZM BITO USDBRL OURA OPENAI ANTHROPIC O".split())                      # funds, shares and a currency that the weekend rule missed
RENAMED = set("RENDER POL S A G SKY KAIA D".split())                          # an older coin under a new name is not a listing
FIRST, LAST, CLOSED_SHARE = pd.Timestamp("2021-01-01", tz="UTC"), pd.Timestamp("2026-09-30", tz="UTC"), 40


def closed(coin):
    return coin not in COINS and int(hashlib.md5(("listing " + coin).encode()).hexdigest(), 16) % 100 < CLOSED_SHARE


def main():
    files = collections.defaultdict(list)
    for f in os.listdir(sys.argv[1]):
        m = re.match(r"(.+)USDT-1d-\d{4}-\d\d\.zip$", f)
        if m and m[1] not in NOT_COINS | MORE_SHARES | RENAMED:
            files[m[1]].append(os.path.join(sys.argv[1], f))
    with ProcessPoolExecutor(4) as ex:
        q = pd.DataFrame(dict(ex.map(volume, sorted(files.items()), chunksize=20)))
    q, spot, rows = q.where(q > 0), json.load(open(sys.argv[2])), []
    off = q.index.dayofweek >= 5
    for c in q:
        first, last = q[c].first_valid_index(), q[c].last_valid_index()
        shares = first >= SHARES_FROM and q[c][off].median() < QUIET_WEEKEND * q[c][~off].median()
        if first < FIRST or first > LAST or shares:
            continue
        name = re.sub(r"^(1000000|1000|1M)(?=[A-Z])", "", c)
        days = [pd.Timestamp(spot[x + "USDT"], tz="UTC") for x in {c, name} if spot.get(x + "USDT")]
        rows.append((c, first.date(), last.date(), min(days).date() if days else "", int(closed(c))))
    u = pd.DataFrame(rows, columns=["coin", "listed", "last_day", "spot_since", "closed"]).sort_values(["listed", "coin"])
    u.to_csv(os.path.join(sys.argv[3], "listings.csv"), index=False)
    u["year"] = pd.to_datetime(u.listed).dt.year
    life = (pd.to_datetime(u.last_day) - pd.to_datetime(u.listed)).dt.days
    print(u.groupby(["year", "closed"]).size().unstack(), "\ndelisted within 60 days:", int((life < 60).sum()), "| on spot 7 days before:", int((pd.to_datetime(u.spot_since) <= pd.to_datetime(u.listed) - pd.Timedelta("7D")).sum()))


if __name__ == "__main__":
    main()
