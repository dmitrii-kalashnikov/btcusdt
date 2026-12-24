"""Build the daily panel for neutral.py: one row per 00:00 UTC, one column per coin that may be searched on.

Usage: python strategy_lab/neutral_data.py PRICE_DIR EXTRA_DIR FLOW_DIR OUT_DIR [closed]
PRICE_DIR: 1d, 1h and funding zips. EXTRA_DIR: spot-*, prem-* and more 1h zips. FLOW_DIR: one csv per coin with daily open interest and account ratios.
Row t holds only what was known at 00:00 of day t, except ret, late, alive and the maker costs, which are what happened next.
"""
import collections, os, re, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pilot_scan import _read

START, END = pd.Timestamp("2021-01-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC")
DAYS = pd.date_range(START, END, freq="D", inclusive="left")
HOURS = pd.date_range(START, END, freq="h", inclusive="left")
FEE, MAKER, THROUGH, MISSED = .00055, .0002, .0005, .0005         # MISSED: slippage when the limit order did not fill


def stack(files, cols, names):
    d = pd.concat([_read(f).iloc[:, cols].set_axis(names, axis=1) for f in sorted(files)])
    t = d.pop("t").to_numpy("int64")
    d.index = pd.to_datetime(np.where(t > 10 ** 14, t // 1000, t), unit="ms", utc=True)      # spot files count in microseconds since 2025
    d = d.astype(float)
    return d[~d.index.duplicated()].sort_index()


def known(s):
    """Move a daily value to the 00:00 that ends its day."""
    return s.set_axis(s.index + pd.Timedelta("1D")).reindex(DAYS).to_numpy()


def coin_panel(args):
    coin, files, flow = args
    d = stack(files["1d"], [0, 4, 7, 8, 10], ["t", "close", "volume", "trades", "buy"])
    d = d[(d.volume > 0) & (d.index < END)]
    out = {k: known(d[k]) for k in ("close", "volume", "trades", "buy")}
    age = (DAYS - d.index[0]).days.to_numpy().astype(float)
    out["age"] = np.where(age >= 1, age, np.nan)
    f = stack(files["fundingRate"], [0, 2], ["t", "r"]).r
    f.index = f.index.floor("h")
    f = f.groupby(level=0).sum().reindex(HOURS).fillna(0.0)
    out["funding"] = np.where(np.isfinite(out["close"]), known(f.shift(-1).resample("D").sum()), np.nan)        # settled after 00:00 up to and with the next 00:00
    for key, col, names in (("spot", [0, 7, 10], ["t", "spot_volume", "spot_buy"]), ("prem", [0, 1, 2, 3, 4], ["t", *"ohlc"])):
        got = stack(files[key], col, names) if files.get(key) else None
        if key == "spot":
            for n in names[1:]:
                out[n] = known(got[n]) if got is not None else np.full(len(DAYS), np.nan)
        else:
            out["premium"] = known(got.mean(axis=1)) if got is not None else np.full(len(DAYS), np.nan)
    keep = {"oi": "end_sum_open_interest", "oi_value": "end_sum_open_interest_value", "top": "avg_sum_toptrader_long_short_ratio", "crowd": "avg_count_long_short_ratio"}
    m = pd.read_csv(flow) if os.path.exists(flow) else pd.DataFrame(columns=["last", "rows", *keep.values()])
    m = m[m["rows"] >= 200]
    m.index = pd.to_datetime(m["last"], utc=True).dt.floor("D")
    m = m[~m.index.duplicated()]
    for k, c in keep.items():
        out[k] = known(m[c].astype(float))

    h = stack(files["1h"], [0, 1, 2, 3, 4, 5], ["t", *"ohlcv"])
    h = h[h.index < END]
    h = h.loc[:h.index[h.v > 0][-1]]
    first, last = h.index[0], h.index[-1]
    h = h.reindex(HOURS)
    c = h.c.ffill()
    o = h.o.fillna(c)                                                      # after the last bar the final price stays
    paid = f.where(HOURS <= last, 0.0).cumsum().to_numpy()
    o = np.append(o.to_numpy(), c.iloc[-1])
    paid = np.append(paid, paid[-1])
    for name, hour in (("ret", 1), ("late", 2)):
        a, b = np.arange(len(DAYS)) * 24 + hour, np.minimum(np.arange(1, len(DAYS) + 1) * 24 + hour, len(HOURS))
        out[name] = o[b] / o[a] - 1 - (paid[b] - paid[a])
    a = np.arange(len(DAYS)) * 24 + 1
    out["alive"] = (HOURS[a] >= first) & (HOURS[a] <= last)
    low, high = h.l.to_numpy()[a], h.h.to_numpy()[a]
    # a limit order at the 01:00 price fills if the hour trades 0.05% through it, otherwise the order crosses the spread at 02:00
    out["maker_buy"] = np.where(low < o[a] * (1 - THROUGH), MAKER, o[a + 1] / o[a] - 1 + FEE + MISSED)
    out["maker_sell"] = np.where(high > o[a] * (1 + THROUGH), MAKER, 1 - o[a + 1] / o[a] + FEE + MISSED)
    return coin, out


def build(coins, folders, flow, ranks, out):
    """ranks: table of month, coin and rank of the coins that may be traded. Writes panel.npz."""
    files = {c: collections.defaultdict(list) for c in coins}
    for d in folders:
        for n in os.listdir(d):
            m = re.match(r"(spot-|prem-|)(.+)USDT-(1d|1h|fundingRate)-(\d{4}-\d\d)\.zip$", n)
            if not m or m[4] >= "2026-12":
                continue
            if m[1] == "spot-" and m[2] not in files:
                hit = [c for c in (f"1000{m[2]}", f"1M{m[2]}") if c in files]                # contracts on 1,000 coins
                key, name = "spot", hit[0] if hit else None
            else:
                key, name = m[1][:-1] or m[3], m[2]
            if name in files:
                files[name][key].append(os.path.join(d, n))
    with ProcessPoolExecutor(4) as ex:
        got = dict(ex.map(coin_panel, [(c, dict(files[c]), os.path.join(flow, f"{c}.csv")) for c in coins], chunksize=4))
    p = {k: np.stack([got[c][k] for c in coins], axis=1) for k in got["BTC"]}
    p["maker_buy"], p["maker_sell"] = (np.where(np.isfinite(p[k]), p[k], FEE + MISSED) for k in ("maker_buy", "maker_sell"))
    p["ret"], p["late"] = (np.nan_to_num(np.where(p["alive"], p[k], 0.0)) for k in ("ret", "late"))
    close = pd.DataFrame(p["close"])
    day = close / close.shift() - 1
    var = day[0].rolling(60, min_periods=40).var()
    beta = day.apply(lambda s: s.rolling(60, min_periods=40).cov(day[0]) / var)
    p["day"], p["beta"] = day.to_numpy(), (.5 + .5 * beta).clip(.3, 2.0).fillna(1.0).to_numpy()
    p["beta"][:, 0] = 1.0
    p["own"] = (day - pd.DataFrame(p["beta"]).shift().mul(day[0], axis=0)).to_numpy()
    p["own"][:, 0] = np.nan                                                # bitcoin is the hedge and is never picked
    p["trend"] = np.nan_to_num((close / close.rolling(50, min_periods=40).mean() - 1).to_numpy())
    month, order = DAYS.strftime("%Y-%m"), np.full(p["close"].shape, 999)
    look = ranks.set_index(["month", "coin"])["rank"]
    for j, c in enumerate(coins):
        if c in look.index.get_level_values(1):
            order[:, j] = pd.Series(month).map(look.xs(c, level=1)).fillna(999)
    listed = (order < 999) & p["alive"] & np.isfinite(p["close"])
    listed[:, 0] = False
    place = pd.DataFrame(np.where(listed, order, np.nan)).rank(axis=1, pct=True).to_numpy()
    np.savez(os.path.join(out, "panel.npz"), days=DAYS.tz_localize(None).to_numpy(), coins=np.array(coins), order=order, listed=listed, place=np.nan_to_num(place, nan=9.0), **p)
    print(p["close"].shape, "listed a day", np.quantile(listed[60:].sum(axis=1), [0, .5, 1]).tolist())
    for k in ("oi", "top", "crowd", "funding", "premium", "spot_volume"):
        print(k, "known for", np.round([np.isfinite(p[k][DAYS.year == y][listed[DAYS.year == y]]).mean() for y in np.unique(DAYS.year)], 2).tolist())


def main():
    price, extra, flow, out = sys.argv[1:5]
    u = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "neutral_universe.csv"), keep_default_na=False)
    side = int("closed" in sys.argv[5:])
    build(["BTC"] + sorted(set(u.coin[u.closed == side]) - {"BTC"}), (price, extra), flow, u, out)


if __name__ == "__main__":
    main()
