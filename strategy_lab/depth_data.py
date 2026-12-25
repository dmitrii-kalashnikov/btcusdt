"""Download the order books for depth.py from Binance's public archive and keep hourly averages.

Usage: python strategy_lab/depth_data.py OUT_DIR [closed]
Without "closed" only the coins of the search are downloaded. Days that fail stop the coin from being saved, so running it again fills the gap.
"""
import hashlib, io, json, os, re, sys, threading, time, zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import numpy as np
import pandas as pd
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import depth as de

HOST, LOCAL = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision", threading.local()


def get(url, **k):
    if not hasattr(LOCAL, "s"):
        LOCAL.s = requests.Session()
    for _ in range(5):
        try:
            r = LOCAL.s.get(url, timeout=30, **k)
            if r.status_code < 500:
                return r
        except requests.RequestException:
            pass
        time.sleep(1)
    raise RuntimeError(url)


def offered(coin):
    """Day, file and checksum of every daily book of one coin before December 2026."""
    out, mark = [], ""
    while True:
        t = get(HOST, params={"prefix": f"data/futures/um/daily/bookDepth/{coin}USDT/", "marker": mark}).text
        out += [(k[-14:-4], k, tag) for k, tag in re.findall(r'<Key>([^<]+)</Key>.*?<ETag>(?:&quot;|")([0-9a-f]+)', t) if k.endswith(".zip") and k[-14:-4] < "2026-12"]
        if "<IsTruncated>true" not in t:
            return out
        mark = re.findall(r"<Key>([^<]+)</Key>", t)[-1]


def day(x):
    """Mean money within 1, 2 and 5% on each side over minutes 0 to 54 of each hour, and the number of snapshots."""
    date, key, tag = x
    raw = next((r.content for r in (get(f"{HOST}/{key}") for _ in range(3)) if r.ok and hashlib.md5(r.content).hexdigest() == tag), None)
    if raw is None:
        return date, None
    z = zipfile.ZipFile(io.BytesIO(raw))
    d = pd.read_csv(z.open(z.namelist()[0]), usecols=["timestamp", "percentage", "notional"])
    assert (d.timestamp.str[:10] == date).all(), key
    hour, minute, q = d.timestamp.str[11:13].astype(int), d.timestamp.str[14:16].astype(int), np.full((24, 7), np.nan)
    for j, level in enumerate((-1, -2, -5, 1, 2, 5)):
        g = d.notional[(minute < 55) & (d.percentage == level)].astype(float).groupby(hour)
        q[:, j] = g.mean().reindex(range(24))
        if not j:
            q[:, 6] = g.size().reindex(range(24), fill_value=0)
    return date, q


def coin(args):
    c, files, out = args
    path = os.path.join(out, f"{c}.npz")
    if os.path.exists(path) or not files:
        return c, []
    with ThreadPoolExecutor(12) as ex:
        got = list(ex.map(day, files))
    bad = [d for d, q in got if q is None]
    if not bad:
        np.savez(path, days=np.array([d for d, _ in got]), q=np.stack([q for _, q in got]))
    return c, bad


def main():
    out, sides = sys.argv[1], (True, False) if "closed" in sys.argv else (False,)
    os.makedirs(out, exist_ok=True)
    u = pd.read_csv(os.path.join(de.HERE, "neutral_universe.csv"), keep_default_na=False)
    u = u[(u.month >= "2023-01") & (u["rank"] < de.TOP)]
    months = u.groupby("coin").month.agg(set).to_dict()
    with ThreadPoolExecutor(24) as ex:                                    # names only, for the check that nothing is missing
        files = dict(zip(months, ex.map(offered, months)))
    json.dump({c: [x[0] for x in f] for c, f in files.items()}, open(os.path.join(out, "expected.json"), "w"))
    jobs = [(c, [x for x in files[c] if x[0][:7] in months[c]], out) for c in sorted(months) if de.closed(c) in sides]
    with ProcessPoolExecutor(6) as ex:
        lost = [(c, bad) for c, bad in ex.map(coin, jobs) if bad]
    print("coins", len(jobs), "| run again for", lost)


if __name__ == "__main__":
    main()
