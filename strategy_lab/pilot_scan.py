"""Phase 1 pilot: score simple published patterns on BTCUSDT perpetual, net of costs.

Usage: python strategy_lab/pilot_scan.py DATA_DIR [--out results.csv]
DATA_DIR holds the Binance monthly BTCUSDT-1h-*.zip and BTCUSDT-fundingRate-*.zip files.

Rules fixed before looking at results:
  - select on 2020-2023, check on 2024-2025. 2026 is never scored here (LOCKED).
  - a signal uses only closed bars and is filled at the open of the next hour.
  - each side pays taker fee + slippage; funding is charged on every settlement held.
  - 1x notional, no leverage, parameters are textbook defaults and are not tuned.
"""
import argparse, glob, io, os, zipfile
import numpy as np
import pandas as pd

FEE, SLIP = 0.0005, 0.0002          # per side
DEV, CHECK, LOCKED = ("2020", "2023"), ("2024", "2025"), "2026"
H_YEAR = 24 * 365


def _read(path):
    with zipfile.ZipFile(path) as z:
        raw = z.read(z.namelist()[0])
    header = 0 if raw[:1].isalpha() else None
    return pd.read_csv(io.BytesIO(raw), header=header)


def load(data_dir, symbol="BTCUSDT", fill_gaps=False):
    def files(kind):
        found = sorted(glob.glob(os.path.join(data_dir, f"{symbol}-{kind}-*.zip")))
        return [f for f in found if f"-{LOCKED}-" not in os.path.basename(f)]
    k = pd.concat([_read(f).iloc[:, [0, 1, 2, 3, 4, 5, 9]].set_axis([*"tohlcv", "tb"], axis=1) for f in files("1h")])
    k.index = pd.to_datetime(k.pop("t"), unit="ms", utc=True)
    k = k.astype(float).sort_index()
    if fill_gaps:                                       # trading halts: hold the last price
        k = k[~k.index.duplicated()].reindex(pd.date_range(k.index[0], k.index[-1], freq="h"))
        k["c"] = k.c.ffill()
        k = k.fillna({"o": k.c, "h": k.c, "l": k.c, "v": 0.0, "tb": 0.0})
    if k.index.has_duplicates or len(pd.date_range(k.index[0], k.index[-1], freq="h")) != len(k):
        raise ValueError("price history has gaps or duplicates")
    f = pd.concat([_read(p).iloc[:, [0, 2]].set_axis(["t", "r"], axis=1) for p in files("fundingRate")])
    f.index = pd.to_datetime(f.pop("t"), unit="ms", utc=True).dt.floor("h")
    return k, f["r"].astype(float)


def bars(k, rule):
    return k.resample(rule, label="left", closed="left").agg(
        {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"})


def hold(enter, leave, index):
    """1 from an entry signal until an exit signal."""
    s = pd.Series(np.nan, index)
    s[leave] = 0.0
    s[enter] = 1.0
    return s.ffill().fillna(0.0)


def rsi(c, n):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def signals(k, fund):
    """name -> (bar size, target position decided at each bar's close)."""
    out = {}
    for rule in ("4h", "1D"):
        b = bars(k, rule)
        c = b.c
        up = hold(c > b.h.rolling(20).max().shift(), c < b.l.rolling(10).min().shift(), b.index)
        dn = hold(c < b.l.rolling(20).min().shift(), c > b.h.rolling(10).max().shift(), b.index)
        out[f"breakout 20/10 {rule} long"] = rule, up
        out[f"breakout 20/10 {rule} long+short"] = rule, up - dn
        ma = np.sign(c - c.rolling(50).mean()).fillna(0)
        out[f"above 50-bar average {rule} long"] = rule, ma.clip(lower=0)
        out[f"above 50-bar average {rule} long+short"] = rule, ma
        out[f"RSI14 dip buy (<30, exit >50) {rule}"] = rule, hold(rsi(c, 14) < 30, rsi(c, 14) > 50, b.index)
        mid, sd = c.rolling(20).mean(), c.rolling(20).std()
        out[f"Bollinger dip buy {rule}"] = rule, hold(c < mid - 2 * sd, c > mid, b.index)
        width = sd / mid
        squeeze = (width.shift() < width.shift().rolling(120).quantile(.25)) & (c > mid + 2 * sd)
        out[f"squeeze breakout {rule}"] = rule, hold(squeeze, c < mid, b.index)
    d = bars(k, "1D")
    mom = np.sign(d.c.pct_change(28)).fillna(0)
    out["28-day momentum long"] = "1D", mom.clip(lower=0)
    out["28-day momentum long+short"] = "1D", mom
    hour = pd.Series(k.index.hour, k.index)
    out["evening hours 21-23 UTC long"] = "1h", hour.isin([20, 21]).astype(float)
    f3 = fund.rolling(9).mean().reindex(k.index).ffill()
    lo, hi = (f3.shift().rolling(90 * 24).quantile(q) for q in (.05, .95))
    out["fade extreme funding"] = "1h", (f3 < lo).astype(float) - (f3 > hi).astype(float)
    out["buy and hold"] = "1h", pd.Series(1.0, k.index)
    return out


def simulate(k, fund, rule, target, fee=FEE, slip=SLIP, delay=0):
    """Hourly net returns. pos[t] is what is held from open[t] to open[t+1]."""
    known = target.copy()
    known.index = known.index + pd.Timedelta(rule)      # usable once the bar has closed
    pos = known.reindex(k.index, method="ffill").fillna(0.0).shift(delay, fill_value=0.0)
    gross = pos * (k.o.shift(-1) / k.o - 1).fillna(0.0)
    cost = pos.diff().abs().fillna(pos.abs()) * (fee + slip)
    # funding at hour T is paid by whoever held during the hour ending at T
    paid = pos * fund.groupby(level=0).sum().reindex(k.index).shift(-1).fillna(0.0)
    return pd.DataFrame({"net": gross - cost - paid, "gross": gross, "pos": pos})


def score(r, span):
    r = r.loc[span[0]:span[1]]
    eq = (1 + r.net).cumprod()
    years = len(r) / H_YEAR
    daily = (1 + r.net).resample("1D").prod() - 1
    rng = np.random.default_rng(7)                      # 20-day block bootstrap of the daily mean
    x, n, L = daily.to_numpy(), len(daily), 20
    starts = rng.integers(0, n, (1000, n // L + 1))
    boot = x[(starts[..., None] + np.arange(L)) % n].reshape(1000, -1)[:, :n].mean(1)
    side = np.sign(r.pos)
    return {
        "trades": int(((side != side.shift(fill_value=0)) & (side != 0)).sum()),
        "in_market": (side != 0).mean(),
        "gross_total": (1 + r.gross).prod() - 1,
        "net_total": eq.iloc[-1] - 1,
        "net_per_year": eq.iloc[-1] ** (1 / years) - 1,
        "max_drawdown": (eq / eq.cummax().clip(lower=1) - 1).min(),
        "sharpe": daily.mean() / daily.std() * 365 ** .5 if daily.std() else 0.0,
        "p_mean_le_0": (boot <= 0).mean(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--out")
    a = ap.parse_args()
    k, fund = load(a.data_dir)
    rows = []
    for name, (rule, tgt) in signals(k, fund).items():
        for case, kw in {"base": {}, "stress": {"slip": 0.0005, "delay": 1}}.items():
            r = simulate(k, fund, rule, tgt, **kw)
            for label, span in {"dev": DEV, "check": CHECK}.items():
                rows.append({"pattern": name, "case": case, "period": label, **score(r, span)})
    df = pd.DataFrame(rows)
    if a.out:
        df.round(4).to_csv(a.out, index=False)
    pd.set_option("display.width", 220, "display.max_rows", 200)
    for case in ("base", "stress"):
        print("\n", case)
        print(df[df.case == case].drop(columns="case").pivot(index="pattern", columns="period",
              values=["trades", "gross_total", "net_per_year", "max_drawdown", "sharpe", "p_mean_le_0"])
              .sort_values(("sharpe", "dev"), ascending=False).round(2).to_string())


if __name__ == "__main__":
    main()
