"""Download Binance USD-M monthly archives and check each against its .CHECKSUM.

usage: fetch.py FIRST_MONTH LAST_MONTH OUT_DIR     (months as YYYY-MM)
A month that Binance does not publish for a coin is recorded in missing.txt.
"""
import hashlib
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/futures/um/monthly"
COINS = ("BTC ETH XRP LINK LTC DOGE DOT BCH XLM ADA EOS UNI SUSHI YFI BNB TRX CRV MKR AAVE GRT "
         "SXP 1INCH ETC XTZ SOL VET IOST AVAX ZEC ATOM ALPHA XMR").split()


def get(url):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == 5:
                raise
        except OSError:
            if attempt == 5:
                raise
        time.sleep(2 ** attempt)


def fetch(job):
    url, path = job
    if path.exists():
        return None
    body = get(url)
    if body is None:
        return path.name
    want = get(url + ".CHECKSUM")
    if want is None or hashlib.sha256(body).hexdigest() != want.split()[0].decode():
        raise SystemExit(f"checksum failed: {path.name}")
    path.write_bytes(body)
    return None


def main():
    first, last, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    y0, m0 = map(int, first.split("-"))
    y1, m1 = map(int, last.split("-"))
    months = [f"{k // 12}-{k % 12 + 1:02d}" for k in range(y0 * 12 + m0 - 1, y1 * 12 + m1)]
    jobs = []
    for coin in COINS:
        s = coin + "USDT"
        for m in months:
            for kind, name in ((f"klines/{s}/1h", f"{s}-1h-{m}.zip"),
                               (f"fundingRate/{s}", f"{s}-fundingRate-{m}.zip")):
                jobs.append((f"{ROOT}/{kind}/{name}", out / name))
    with ThreadPoolExecutor(24) as pool:
        missing = sorted(filter(None, pool.map(fetch, jobs)))
    (out / f"missing_{first}_{last}.txt").write_text("\n".join(missing) + "\n")
    print(len(jobs), "files wanted,", len(missing), "not published")


if __name__ == "__main__":
    main()
