"""Daily archives for the five days in 2022 that 11 coins' monthly archives lack.
usage: fill_gaps.py OUT_DIR   (point it at a copy, so the spec's own data stays as is)"""
import sys
from pathlib import Path

from fetch import ROOT, fetch

for coin in "XRP LTC XLM SUSHI YFI TRX MKR GRT SOL VET ZEC".split():
    for day in ("2022-02-26", "2022-02-27", "2022-02-28", "2022-04-01", "2022-04-02"):
        name = f"{coin}USDT-1h-{day}.zip"
        miss = fetch((f"{ROOT.replace('monthly', 'daily')}/klines/{coin}USDT/1h/{name}", Path(sys.argv[1]) / name))
        if miss:
            print("not published:", miss)
