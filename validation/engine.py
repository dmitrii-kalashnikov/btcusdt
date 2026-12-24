"""Independent rebuild of strategy_lab/FINAL_SPEC.md. Imports nothing from strategy_lab.

Hour j is the bar that opens at t[j]. A decision made at the close of bar j is stamped
t[j] + 1h. Signals are produced by a loop that is handed one closed bar at a time, so a
bar can only use what came before it.
"""
import csv
import io
import re
import zipfile
from pathlib import Path

import numpy as np

HOUR = 3_600_000
START = 1_609_459_200_000            # 2021-01-01 00:00 UTC
FEE = 0.00055


def rows(path):
    with zipfile.ZipFile(path) as z:
        text = z.read(z.namelist()[0]).decode()
    for r in csv.reader(io.StringIO(text)):
        if r and r[0][:1].isdigit():  # some files have a header line
            yield r


def load(folder, coins, end_ms):
    """Hourly open/high/low/close/volume/funding arrays shaped (hours, coins)."""
    n = (end_ms - START) // HOUR
    o, h, l, c = (np.full((n, len(coins)), np.nan) for _ in range(4))
    v, f = np.zeros((n, len(coins))), np.zeros((n + 1, len(coins)))
    for k, coin in enumerate(coins):
        for p in sorted(Path(folder).glob(f"{coin}USDT-*.zip")):
            if not re.fullmatch(rf"{coin}USDT-(1h|fundingRate)-\d{{4}}-\d\d(-\d\d)?\.zip", p.name):
                continue
            for r in rows(p):
                j = (int(r[0]) - START) // HOUR
                if not 0 <= j <= n:
                    continue
                if "fundingRate" in p.name:
                    f[j, k] += float(r[2])
                elif j < n:
                    o[j, k], h[j, k], l[j, k], c[j, k], v[j, k] = map(float, r[1:6])
    real = ~np.isnan(c)
    for k in range(len(coins)):       # a missing hour carries the last close
        last = np.nan
        for j in range(n):
            if real[j, k]:
                last = c[j, k]
            else:
                o[j, k] = h[j, k] = l[j, k] = c[j, k] = last
    return dict(o=o, h=h, l=l, c=c, v=v, f=f, real=real)


class Swings:
    """Online 3-ATR swing detector. push() returns a swing only on the bar confirming it."""

    def __init__(self, size=3.0):
        self.size, self.bars, self.way = size, [], 0
        self.top = self.bottom = None   # (price, bar index)

    def push(self, h, l, c, atr):
        i = len(self.bars)
        self.bars.append((h, l))
        if i == 0:
            self.top, self.bottom = (h, 0), (l, 0)
            return None
        if h >= self.top[0]:
            self.top = (h, i)
        if l <= self.bottom[0]:
            self.bottom = (l, i)
        if self.way >= 0 and c < self.top[0] - self.size * atr:
            price, at = self.top
            self.bottom = min((self.bars[q][1], q) for q in range(at, i + 1))
            self.top, self.way = (self.bars[self.bottom[1]][0], self.bottom[1]), -1
            return price, 1
        if self.way <= 0 and c > self.bottom[0] + self.size * atr:
            price, at = self.bottom
            top = max((self.bars[q][0], -q) for q in range(at, i + 1))
            self.top = (top[0], -top[1])
            self.bottom, self.way = (self.bars[self.top[1]][1], self.top[1]), 1
            return price, -1
        return None


def four_hour(d, k):
    """Completed 4-hour bars: open index q covers hours 4q..4q+3."""
    m = len(d["c"]) // 4
    s = slice(0, 4 * m)
    return (d["h"][s, k].reshape(m, 4).max(1), d["l"][s, k].reshape(m, 4).min(1),
            d["c"][s, k].reshape(m, 4)[:, 3])


def bitcoin_trend(d, k):
    c = four_hour(d, k)[2]
    out = np.zeros(len(c), int)
    for q in range(299, len(c)):
        mean = c[q - 299:q + 1].mean()
        out[q] = 1 if c[q] > mean else -1 if c[q] < mean else 0
    return out


def signals(d, k, trend):
    """[(hour index of the decision bar, side, atr/close)] for one coin."""
    h, l, c = four_hour(d, k)
    out, atr = [], None
    book = {1: Swings(), -1: Swings()}
    waves, used = {1: [], -1: []}, {1: False, -1: False}
    for q in range(len(c)):
        if np.isnan(c[q]):
            continue
        tr = h[q] - l[q] if atr is None else max(h[q], c[q - 1]) - min(l[q], c[q - 1])
        atr = tr if atr is None else atr + (tr - atr) / 14
        for side in (1, -1):
            hh, ll, cc = (h[q], l[q], c[q]) if side == 1 else (-l[q], -h[q], -c[q])
            got = book[side].push(hh, ll, cc, atr)
            w = waves[side]
            if got:
                w.append(got)
                used[side] = False
            if q < 300 or used[side] or len(w) < 3 or w[-1][1] != -1:
                continue
            w0, w1, w2 = (x[0] for x in w[-3:])
            if not (w2 > w0 and 0.382 <= (w1 - w2) / (w1 - w0) <= 0.786 and cc > w1):
                continue
            used[side] = True
            if q >= 330 and w2 < cc < w2 + 1.618 * (w1 - w0) and trend[q] == side:
                out.append((4 * q + 3, side, atr / c[q]))
    return out


def trades(d, k, sig, reward=2.0, stop_atr=2.0, limit=720):
    """[(decision hour, exit hour, side, atr share, weight before cap)]."""
    c, real = d["c"][:, k], d["real"][:, k] & (d["v"][:, k] > 0)
    end = len(c) - 1
    last_real = int(np.flatnonzero(real)[-1])
    out, busy = [], -1
    for j, side, share in sig:
        if j <= busy or j > last_real:
            continue
        risk = stop_atr * share
        x = j
        while x < end:
            move = side * (c[x] / c[j] - 1)
            if move <= -risk or move >= reward * risk or x - j >= limit:
                break
            if x >= last_real:        # delisted: closes at its last price
                break
            x += 1
        out.append((j, x, side, share, side * min(0.01 / risk, 0.25)))
        busy = x
    return out


def book_weights(d, book, delay):
    """Weight held during each hour. delay 1 = next open, 2 = one hour later."""
    w = np.zeros(d["c"].shape)
    for k, ts in enumerate(book):
        for j, x, _, _, size in ts:
            w[j + delay:x + delay, k] += size
    gross = np.abs(w).sum(1, keepdims=True)
    return w / np.maximum(gross, 1.0)


def hourly(d, w, slip):
    """Net return of each hour, open to open, with funding settled at the hour's end."""
    nxt = np.vstack([d["o"][1:], d["c"][-1:]])
    move = np.nan_to_num(nxt / d["o"] - 1)
    turn = np.abs(np.diff(np.vstack([np.zeros((1, w.shape[1])), w]), axis=0)).sum(1)
    return (w * (move - d["f"][1:])).sum(1) - turn * (FEE + slip)


def total(r):
    return np.prod(1 + r) - 1


def drawdown(r):
    e = np.concatenate([[1.0], np.cumprod(1 + r)])
    return (e / np.maximum.accumulate(e) - 1).min()
