import tempfile, zipfile
import os, sys, unittest
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import pilot_scan as p
import signal_scan as ss
import flush_filters as ff
import carry_test as ct
import strong_weak as sw
import pilot_model as pm
import elliott as ew
import turtle_rules as tt
import grid as gr
import sessions as se
import rolling as ro
import matrix as mx
import neutral as nt
import combined as cb
import depth as de
import follow as fo
import listings as li
import listings_stops as ls
import neutral_data as nd
from coin_compare import timing_p


def frame(n=3000, seed=1):
    ix = pd.date_range("2020-01-01", periods=n, freq="h", tz="UTC")
    o = pd.Series(100 * np.exp(np.random.default_rng(seed).normal(0, .01, n).cumsum()), ix)
    c = o.shift(-1).fillna(o.iloc[-1])
    k = pd.DataFrame({"o": o, "h": np.maximum(o, c), "l": np.minimum(o, c), "c": c, "v": 1.0})
    return k, pd.Series(np.linspace(-1e-4, 1e-4, n)[::8], ix[::8])


class PilotScan(unittest.TestCase):
    def test_no_lookahead(self):
        k, f = frame()
        cut = 2000
        k2, f2 = k.copy(), f.copy()
        k2.iloc[cut:] *= 3
        f2[f2.index >= k.index[cut]] += .01
        a, b = p.signals(k, f), p.signals(k2, f2)
        for name in a:
            x = p.simulate(k, f, *a[name]).pos.iloc[:cut + 1]
            y = p.simulate(k2, f2, *b[name]).pos.iloc[:cut + 1]
            pd.testing.assert_series_equal(x, y, obj=name)

    def test_signal_scan_no_lookahead(self):
        k, _ = frame()
        lead, _ = frame(seed=2)
        rng = np.random.default_rng(5)
        k["tb"], lead["tb"] = rng.normal(size=(2, len(k))) ** 3
        x = pd.DataFrame(np.exp(rng.normal(0, .1, (len(k), 4))), k.index, ["oi", "crowd", "top", "prem"])
        cut = 2000
        k2, lead2, x2 = (d.copy() for d in (k, lead, x))
        for d in (k2, lead2, x2):
            d.iloc[cut:] *= rng.random((len(d) - cut, 1)) + 1
        a, b = ss.signals(k, lead, x), ss.signals(k2, lead2, x2)
        for name in a:
            pd.testing.assert_series_equal(a[name].iloc[:cut], b[name].iloc[:cut], obj=name)
            self.assertTrue(a[name].iloc[:cut].any(), name)

    def test_filters_no_lookahead(self):
        k, f = frame(9000)
        btc, _ = frame(9000, seed=2)
        rng = np.random.default_rng(6)
        k["v"] = np.exp(rng.normal(0, 1, len(k)))
        x = pd.DataFrame({"oi": np.exp(rng.normal(0, .1, len(k)))}, k.index)
        cut = 8000
        k2, btc2, x2, f2 = k.copy(), btc.copy(), x.copy(), f.copy()
        for d in (k2, btc2, x2):
            d.iloc[cut:] *= rng.random((len(d) - cut, 1)) + 1
        f2[f2.index >= k.index[cut]] += .01
        a, b = ff.targets(k, btc, f, x), ff.targets(k2, btc2, f2, x2)
        for name in a:
            pd.testing.assert_series_equal(a[name].iloc[:cut], b[name].iloc[:cut], obj=name)
            self.assertTrue(a[name].iloc[:cut].any(), name)

    def test_costs_and_funding(self):
        ix = pd.date_range("2020-01-01", periods=6, freq="h", tz="UTC")
        k = pd.DataFrame({c: 100.0 for c in "ohlcv"}, ix)
        f = pd.Series([.001], ix[[3]])
        r = p.simulate(k, f, "1h", pd.Series([0, 1, 1, 0, 0, 0.], ix))
        self.assertEqual(list(r.pos), [0, 0, 1, 1, 0, 0])
        self.assertAlmostEqual(r.net.sum(), -2 * (p.FEE + p.SLIP) - .001)

    def test_timing_p(self):
        ret = pd.Series(np.random.default_rng(3).normal(0, .01, 4000))
        self.assertLess(timing_p((ret > 0).astype(float), ret), .01)
        rng = np.random.default_rng(4)
        ps = [timing_p(pd.Series(rng.integers(0, 2, 4000) * 1.0), ret) for _ in range(200)]
        self.assertAlmostEqual(np.mean(ps), .5, delta=.1)

    def test_carry(self):
        n, flat = 10, np.full(10, 100.0)
        rate = np.zeros(n)
        rate[5] = .001
        kw = dict(share=.5, low=.5, high=2.0, slip=0.0, delay=0)
        eq, inf = ct.carry(flat, flat, flat, rate, np.ones(n, bool), **kw)
        cost = .5 * (ct.SPOT_FEE + ct.PERP_FEE)
        self.assertAlmostEqual(eq[4], 1 - cost)
        self.assertAlmostEqual(eq[-1], 1 - cost + .5 * .001)
        path = 100 * np.linspace(1, 1.2, n)             # same move on both legs cancels out
        eq, inf = ct.carry(path, path, path, np.zeros(n), np.ones(n, bool), **kw)
        self.assertAlmostEqual(eq[-1], 1 - cost)
        spike = flat.copy()
        spike[6] = 300
        eq, inf = ct.carry(flat, flat, spike, np.zeros(n), np.ones(n, bool), **kw)
        self.assertEqual(inf["liquidations"], 1)
        self.assertLess(eq[-1], .51)

    def test_strong_weak(self):
        n, m = 3000, 20
        ix = pd.date_range("2021-01-01", periods=n, freq="h", tz="UTC")
        cols = [f"c{i}" for i in range(m)]
        drift = np.linspace(-2e-4, 2e-4, m)             # persistent winners and losers
        o = pd.DataFrame(100 * np.exp(np.outer(np.arange(n), drift)), ix, cols)
        v, f = pd.DataFrame(1.0, ix, cols), pd.DataFrame(0.0, ix, cols)
        for name in sw.VARIANTS:
            sc = sw.scores(o, v, name)
            eq, weeks, cost, _ = sw.simulate(o, f, sc, slip=0.0005, delay=1)
            self.assertGreater(eq.iloc[-1], 1.05)
            self.assertLess(sw.random_p(sc, weeks, ix, ("2021", "2021"), 1, 200), .01)
            o2 = o.copy()
            o2.iloc[2001:] *= np.random.default_rng(1).random((n - 2001, m)) + 1
            pd.testing.assert_frame_equal(sc.iloc[:2001], sw.scores(o2, v, name).iloc[:2001])
        w = sw.weights(sc.iloc[2000].to_numpy())
        self.assertAlmostEqual(w.sum(), 0)
        self.assertAlmostEqual(np.abs(w).sum(), 1)
        flat = o * 0 + 100.0
        f.iloc[1500] = .001                             # long and short funding cancel at equal rates
        eq, _, cost, fund = sw.simulate(flat, f, sc, slip=0.0005, delay=0)
        self.assertAlmostEqual(fund, 0)
        self.assertAlmostEqual(eq.iloc[-1], 1 - (sw.FEE + .0005), places=5)

    def test_model(self):
        n, rng = 9000, np.random.default_rng(8)
        k, f = frame(n)
        btc, _ = frame(n, seed=2)
        k["v"], k["tb"] = 1.0 + rng.random(n), rng.random(n)
        x = pd.DataFrame(np.exp(rng.normal(0, .1, (n, 3))), k.index, ["oi", "crowd", "top"])
        cut = 8000
        k2, b2, x2, f2 = k.copy(), btc.copy(), x.copy(), f.copy()
        for d in (k2, b2, x2):
            d.iloc[cut:] *= rng.random((n - cut, 1)) + 1
        f2[f2.index >= k.index[cut]] += .01
        pd.testing.assert_frame_equal(pm.features(k, btc, f, x).iloc[:cut], pm.features(k2, b2, f2, x2).iloc[:cut])
        held = pm.held_return(k, f)
        self.assertAlmostEqual(pm.target(held).iloc[100], held.iloc[101:101 + pm.HOLD].sum())
        # predictions made before a date must not depend on outcomes known only later
        days = pd.date_range("2021-01-01 23:00", periods=600, freq="D", tz="UTC")
        ix = pd.MultiIndex.from_product([days, list("abcde")])
        X = pd.DataFrame(rng.normal(size=(len(ix), 3)), ix, list("xyz"))
        y = .02 * X.x + pd.Series(rng.normal(0, .02, len(ix)), ix)
        a = pm.predict(X, y)
        y2 = y.copy()
        late = ix.get_level_values(0) >= pd.Timestamp("2022-03-30", tz="UTC")
        y2[late] = 9.0                                  # outcomes end after the April refit
        b = pm.predict(X, y2)
        before_july = ix.get_level_values(0) < pd.Timestamp("2022-07-01", tz="UTC")
        pd.testing.assert_series_equal(a[before_july], b[before_july])
        self.assertGreater(a.corr(X.x), .8)

    def test_elliott(self):
        k, _ = frame(20000)
        k["v"] = np.exp(np.random.default_rng(9).normal(0, 1, len(k)))
        b, cut = p.bars(k, "4h"), 16000
        k2 = k.copy()
        k2.iloc[cut:] *= np.linspace(1, 3, len(k) - cut)[:, None]
        b2 = p.bars(k2, "4h")
        for wave in (3, 5):
            a, z = ew.setups(b, wave), ew.setups(b2, wave)
            self.assertGreater(len(a), 5)
            self.assertEqual({s[1] for s in a}, {1, -1})
            self.assertEqual([s for s in a if s[0] < cut // 4], [s for s in z if s[0] < cut // 4])
            pd.testing.assert_series_equal(ew.positions(k, b, a).iloc[:cut], ew.positions(k2, b2, z).iloc[:cut])
        # a drawn 0-1-2-3 shape: swings are found at the drawn points, in order
        path = np.concatenate([np.linspace(*s, 40, endpoint=False) for s in ((100, 120), (120, 110), (110, 150), (150, 140))])
        sw = ew.swings(path + .1, path - .1, path, np.full(len(path), 1.0))
        self.assertEqual([round(s[1]) for s in sw], [100, 120, 110, 150])
        self.assertTrue(all(sw[i][0] < sw[i + 1][0] for i in range(3)))
        # stop is respected at the next hourly close
        ix = pd.date_range("2021-01-01", periods=40, freq="h", tz="UTC")
        q = pd.DataFrame({x: 100.0 for x in "ohlcv"}, ix)
        q.iloc[20:, 3] = 90.0
        pos = ew.positions(q, p.bars(q, "4h"), [(1, 1, 95.0, 120.0, True)])
        self.assertEqual(list(pos[pos != 0].index.hour), list(range(7, 20)))

    def _turtle_panel(self, frames, funds):
        cols = [tt.coin_inputs(k) for k in frames]
        M = {n: np.column_stack([c[n].to_numpy() for c in cols]) for n in cols[0]}
        M["live"] = M["live"] > 0
        M["f"] = np.column_stack([f.reindex(frames[0].index).fillna(0.0).to_numpy() for f in funds])
        return M

    def test_turtle(self):
        frames, funds = zip(*(frame(6000, seed=s) for s in range(1, 9)))
        cut = 4000
        later = [k.copy() for k in frames]
        for j, k in enumerate(later):
            k.iloc[cut:] *= 1 + .1 * j
        A, B = self._turtle_panel(frames, funds), self._turtle_panel(later, funds)
        for name in tt.VARIANTS:
            for delay in (0, 1):
                args = (name.split(",")[0], "strong" in name, .0003, delay)
                eq, w, tr = tt.simulate(A, *args)
                eq2, w2, _ = tt.simulate(B, *args)
                np.testing.assert_allclose(w[:cut], w2[:cut], err_msg=name)
                np.testing.assert_allclose(eq[:cut], eq2[:cut])
                self.assertLess(np.abs(w).sum(axis=1).max(), 1.35)      # 1x when decided, then prices move
                if "strong" not in name:
                    self.assertGreater(len(tr), 5)

    def test_turtle_units_and_stop(self):
        ix = pd.date_range("2021-01-01", periods=120 * 24, freq="h", tz="UTC")
        path = np.full(len(ix), 100.0)
        path[::2] += .5                                 # small range so N exists
        path[100 * 24:] = np.minimum(100 + np.arange(20 * 24) * .1, 110)
        path[110 * 24:] = 80.0                          # crash through the stop
        o = pd.Series(path, ix)
        k = pd.DataFrame({"o": o, "h": o + .5, "l": o - .5, "c": o, "v": 1.0})
        M = self._turtle_panel([k], [pd.Series(0.0, ix[:1])])
        with_gross = tt.MAX_GROSS
        tt.MAX_GROSS = 10.0
        try:
            eq, w, tr = tt.simulate(M, "T2 55-day", False, 0.0, 0)
        finally:
            tt.MAX_GROSS = with_gross
        qty = w[:, 0] * eq / path
        steps = np.unique(np.round(qty[qty > 1e-9], 9))
        self.assertEqual(len(steps), tt.PER_COIN)
        n_at_entry = M["n"][np.flatnonzero(qty > 0)[0] - 1, 0]
        self.assertAlmostEqual(steps[0], tt.RISK / n_at_entry, places=6)
        self.assertAlmostEqual(steps[-1], 4 * steps[0], places=6)
        first_flat = np.flatnonzero((qty[1:] == 0) & (qty[:-1] > 0))[0] + 1
        self.assertEqual(first_flat, 110 * 24 + 1)       # seen on one close, sold at the next open

    def test_grid(self):
        n, cut = 12000, 9000
        k, _ = frame(n)
        k["v"] = np.exp(np.random.default_rng(9).normal(0, 1, n))
        k2 = k.copy()
        k2.iloc[cut:] *= np.linspace(1, 2, n - cut)[:, None]
        gap = lambda x: (lambda b: b.c - b.c.rolling(300).mean())(p.bars(x, "4h"))
        a, b = gr.coin_trades(k, gap(k)), gr.coin_trades(k2, gap(k2))
        coins, gr.COINS = gr.COINS, ["X"]
        try:
            held = (k.o.shift(-1) / k.o - 1).fillna(0.0).to_numpy()[:, None]
            for cfg in gr.GRID:
                wa, sa = gr.exposure({"X": a}, cfg, n)
                wb, _ = gr.exposure({"X": b}, cfg, n)
                np.testing.assert_array_equal(wa[:cut], wb[:cut], err_msg=str(cfg))
                self.assertLessEqual(np.abs(wa).max(), gr.MAX_TRADE + 1e-6)
                if cfg[1] != "both":
                    self.assertTrue((wa * gr.SIDES[cfg[1]][0] >= 0).all())
            self.assertTrue(all(a[e] for e in gr.ENTRIES))
            W = np.zeros((n, 1), np.float32)
            W[100:200] = .2
            net, H, _ = gr.net_returns(W, held, slip=.0003, delay=0)
            self.assertEqual((np.flatnonzero(H)[0], np.flatnonzero(H)[-1]), (101, 200))
            want = .2 * held[101:201].sum() - .4 * (gr.ss.FEE + .0003)
            self.assertAlmostEqual(net.sum(), want, places=6)
        finally:
            gr.COINS = coins

    def test_grid_picks_use_earlier_years_only(self):
        rng = np.random.default_rng(3)
        profit, trades = rng.normal(size=(50, 5)), np.full((50, 5), 200)
        later = profit.copy()
        later[:, 2:] = rng.normal(size=(50, 3))
        np.testing.assert_array_equal(gr.pick(profit, trades, [2021, 2022]), gr.pick(later, trades, [2021, 2022]))
        self.assertEqual(gr.pick(profit, trades, [2021, 2022])[0], profit[:, :2].sum(axis=1).argmax())
        trades[profit[:, :2].sum(axis=1).argmax()] = 10
        self.assertNotEqual(gr.pick(profit, trades, [2021, 2022])[0], profit[:, :2].sum(axis=1).argmax())

    def test_sessions(self):
        at = lambda t: {k for k, v in se.in_session(pd.DatetimeIndex([t], tz="UTC")).items() if v[0]} - {"any time"}
        self.assertEqual(at("2023-01-11 15:00"), {"weekdays", "London", "New York", "London and New York"})  # 10:00 in New York
        self.assertEqual(at("2023-07-12 14:00"), {"weekdays", "London", "New York", "London and New York"})  # summer time
        self.assertEqual(at("2023-01-11 14:00"), {"weekdays", "London"})             # New York not open yet
        self.assertEqual(at("2023-07-12 16:00"), {"weekdays", "New York"})           # London shut
        self.assertEqual(at("2023-03-15 16:00"), {"weekdays", "London", "New York", "London and New York"})  # clocks differ
        self.assertEqual(at("2023-07-04 17:00"), {"weekdays"})                       # holiday
        self.assertEqual(at("2023-11-24 18:00"), {"weekdays"})                       # early close, 13:00 in New York
        self.assertEqual(at("2023-01-11 02:00"), {"weekdays", "Asia"})
        self.assertEqual(at("2023-01-14 15:00"), {"weekend"})

    def test_session_trades_no_lookahead(self):
        n, cut = 9000, 7000
        k, _ = frame(n)
        k["v"] = np.exp(np.random.default_rng(9).normal(0, 1, n))
        k2 = k.copy()
        k2.iloc[cut:] *= np.linspace(1, 2, n - cut)[:, None]
        gap = lambda x: (lambda b: b.c - b.c.rolling(300).mean())(p.bars(x, "4h"))
        a, b = se.coin_trades(k, gap(k)), se.coin_trades(k2, gap(k2))
        for name in a:
            self.assertGreater(len(a[name]), 0, name)
            early = lambda rows: [r[:4] + ([min(e, cut - 1) for e in r[4]],) for r in rows if r[0] < cut]
            self.assertEqual(early(a[name]), early(b[name]), name)

    def test_rolling_signals_no_lookahead(self):
        n, cut = 9000, 7000
        k, fund = frame(n)
        k["v"] = np.exp(np.random.default_rng(9).normal(0, 1, n))
        k2 = k.copy()
        k2.iloc[cut:] *= np.linspace(1, 2, n - cut)[:, None]
        a, b = ro.coin_signals(k, fund, k), ro.coin_signals(k2, fund, k2)
        early = lambda rows: [(*r[:5], [min(e, cut - 1) for e in r[5]], r[6].round(9).tolist()) for r in rows if r[0] < cut]
        self.assertEqual(set(a), set(ro.PATTERNS))
        for name in a:
            self.assertGreater(len(early(a[name])), 0, name)
            self.assertEqual(early(a[name]), early(b[name]), name)

    def test_rolling_choice_uses_past_only(self):
        ro.IDX0 = pd.Timestamp("2021-01-01", tz="UTC")
        days = (ro.END - ro.IDX0).days
        rng = np.random.default_rng(3)
        D, N = rng.normal(0, .01, (len(ro.GRID), days)), np.ones((len(ro.GRID), days))
        D[40] += .004                                                    # a planted edge
        picks = ro.choose(D, N, 6, 1)
        self.assertGreater(sum(q == [40] for q in picks), len(picks) * .6)
        cut = (ro.months()[20] - ro.IDX0).days
        D2 = D.copy()
        D2[:, cut:] = rng.normal(0, .05, D2[:, cut:].shape)
        self.assertEqual(picks[:21], ro.choose(D2, N, 6, 1)[:21])
        self.assertEqual(ro.choose(D * 0, N, 6, 3), [[]] * len(picks))   # nothing works, so no trading

    def test_matrix_no_lookahead(self):
        n, cut = 9000, 7000
        k, _ = frame(n)
        k.index = pd.date_range(mx.START, periods=n, freq="h")
        k["v"] = np.exp(np.random.default_rng(9).normal(0, 1, n))
        fund = pd.Series(1e-4, k.index[::8])
        k2 = k.copy()
        k2.iloc[cut:] *= np.linspace(1, 2, n - cut)[:, None]
        slots, real, got = {m: 0 for m in k.index.strftime("%Y-%m")}, mx.load, []
        for x in (k, k2):
            mx.load = lambda d, c, x=x: (x, fund)
            got.append(mx.coin_part(("", "BTC", slots)))
        mx.load = real
        a, b = (g[5][g[5][:, 4] < cut] for g in got)
        self.assertGreater(len(a), 500)
        self.assertEqual(sorted(map(tuple, a)), sorted(map(tuple, b)))
        for f, size in mx.FRAMES.items():                                # results of trades that ended before the change
            (_, bar, _, x, atr, _), (_, _, _, y, atr2, _) = got[0][6][f], got[1][6][f]
            early = (bar + 1) * size + mx.HOLD[f] + 2 < cut
            self.assertTrue(np.array_equal(x[early], y[early]) and early.any(), f)
            self.assertTrue(np.array_equal(atr[(bar + 1) * size <= cut], atr2[(bar + 1) * size <= cut]), f)

    def test_matrix_trade_result(self):
        o = np.array([100., 100, 101, 103, 107, 110, 111, 111])
        c = np.array([100., 101, 103, 107, 110, 111, 111, 111])
        e = mx.trades(c, np.array([0]), np.array([.02]), "1h", [1])[0, :, 0]   # stop 3%, target 6%
        self.assertEqual(e.tolist(), [3, 2])                             # +7% at hour 3; the short is stopped at +3%
        self.assertAlmostEqual(mx.gain(o, np.zeros(8), np.array([0]), e[:1])[0], 107 / 100 - 1)

    def test_matrix_portfolio(self):
        """One trade by hand, then the coin cap and the total cap."""
        o = np.array([100., 100, 102, 110, 120, 120, 120])
        cum = np.array([0, 0, .001, .001, .001, .001, .001])
        old = getattr(mx, "PRICES", None), mx.HOURS
        mx.PRICES, mx.HOURS = {j: (0, o, o, cum) for j in range(6)}, 7
        cost = mx.FEE + mx.SLIP["base"]
        net, taken = mx.portfolio([(0, 3, 0, 0, 1, .2, 0)], "base")       # in at the open of hour 1, out at the open of hour 4
        gain = .2 * .2 - .2 * (102 / 100) * .001 - .2 * cost - .24 * cost
        self.assertAlmostEqual(mx.grow(net), gain, 10)
        self.assertEqual(taken.tolist(), [.2])
        _, taken = mx.portfolio([(0, 3, r, 0, 1, .18, r) for r in range(2)], "base")
        self.assertAlmostEqual(taken[1], .07, 3)                          # the coin may hold 25% in all
        _, taken = mx.portfolio([(0, 3, j, j, 1, .25, j) for j in range(6)], "base")
        self.assertAlmostEqual(taken.sum(), 1.0, 2)
        mx.PRICES, mx.HOURS = old

    def test_neutral_panel_and_weights(self):
        """Later prices and flows must not change earlier rows; a known day must land on the right row."""
        cut = 700
        def build(folder, bend):
            rng = np.random.default_rng(5)
            n = 1000 * 24
            t = pd.date_range(nd.START, periods=n, freq="h")
            rates = np.random.default_rng(6).normal(.0001, .0001, (n // 8, 25))
            rates[cut * 3 + 1:] *= 1 + bend
            for c in range(25):
                r = rng.normal(0, .01, n)
                r[cut * 24:] += bend * rng.normal(0, .01, n - cut * 24)
                close = 100 * np.exp(r.cumsum())
                o = np.r_[100, close[:-1]]
                v = np.exp(rng.normal(10, 1, n))
                v[cut * 24:] *= 1 + bend
                h = pd.DataFrame({"t": t.as_unit("ms").asi8, "o": o, "h": np.maximum(o, close) * 1.001, "l": np.minimum(o, close) * .999, "c": close, "v": v, "e": 0, "q": v, "n": 100.0, "b": v * rng.random(n), "bq": v * rng.random(n), "i": 0})
                d = h.groupby(np.arange(n) // 24).agg({"t": "first", "o": "first", "h": "max", "l": "min", "c": "last", "v": "sum", "e": "first", "q": "sum", "n": "sum", "b": "sum", "bq": "sum", "i": "first"})
                name = "BTC" if c == 0 else f"T{c}"
                for kind, x in (("1h", h), ("1d", d), ("fundingRate", pd.DataFrame({"t": h.t[::8], "i": 8, "r": rates[:, c]}))):
                    with zipfile.ZipFile(f"{folder}/{name}USDT-{kind}-2021-01.zip", "w") as z:
                        z.writestr("a.csv", x.to_csv(index=False))
            files = {c: {k: [f"{folder}/{c}USDT-{k}-2021-01.zip"] for k in ("1h", "1d", "fundingRate")} for c in ["BTC"] + [f"T{c}" for c in range(1, 25)]}
            got = [nd.coin_panel((c, f, "none"))[1] for c, f in files.items()]
            p = {k: np.stack([g[k] for g in got], axis=1)[:1000] for k in got[0]}
            close = pd.DataFrame(p["close"])
            p["day"] = (close / close.shift() - 1).to_numpy()
            p.update(beta=np.ones(close.shape), own=p["day"] - p["day"][:, [0]], trend=np.nan_to_num((close / close.rolling(50).mean() - 1).to_numpy()), listed=np.isfinite(p["close"]) & (np.arange(25) > 0), place=np.tile(np.arange(25) / 25, (1000, 1)) * .4)
            return p, d
        with tempfile.TemporaryDirectory() as x, tempfile.TemporaryDirectory() as y:
            (a, d), (b, _) = build(x, 0), build(y, 1)
        self.assertAlmostEqual(a["close"][10, 24], d.c.iloc[9])           # row 10 knows the close of day 9
        self.assertAlmostEqual(a["funding"][10, 3], np.random.default_rng(6).normal(.0001, .0001, (3000, 25))[28:31, 3].sum())
        for name in ("perp buying", "perp buying not in price", "trade size", "unusual volume", "funding", "funding change", "strength against bitcoin", "own volatility", "largest jump", "correlation with bitcoin", "correlation change", "beta change"):
            for way in range(3):
                u, v = (nt.weights((name, 7, 3, 0), way, 0, p) for p in (a, b))
                if way != 1:                                             # tenths of 24 coins are too few to trade
                    self.assertGreater(np.abs(u[:cut]).sum(), 0, name)
                self.assertTrue(np.allclose(u[:cut + 1], v[:cut + 1]), name)
        same = dict(a, funding=np.ones_like(a["funding"]))
        self.assertEqual(np.abs(nt.weights(("funding", 1, 1, 0), 0, 0, same)).sum(), 0)   # all equal, so no trade
        w = nt.weights(("own volatility", 7, 1, 0), 0, 0, a)
        self.assertLessEqual(np.abs(w).sum(axis=1).max(), 1 + 1e-9)
        self.assertLessEqual(np.abs(w[:, 1:]).max(), nt.MOST_IN_ONE + 1e-9)

    def test_listings_no_lookahead_and_accounting(self):
        n, age = 30, 72
        def make(bend):
            rng = np.random.default_rng(4)
            step = rng.normal(0, .01, (n, li.LIFE))
            step[:, age:] *= 1 + bend
            close = 100 * np.exp(step.cumsum(axis=1))
            volume = np.exp(rng.normal(0, 1, (n, li.LIFE)))
            volume[:, age:] *= 1 + bend
            btc = 100 * np.exp(np.random.default_rng(5).normal(0, .005, li.HOURS + 1).cumsum())
            return dict(open=np.hstack([np.full((n, 1), 100.0), close[:, :-1]]), close=close, funding=np.full((n, li.LIFE), .0001), volume=volume, buy=volume * rng.random((n, li.LIFE)),
                        first=np.arange(n) * 500 + 24, life=np.full(n, li.LIFE), hedge_open=np.stack([btc, btc]), btc_close=np.append(btc[1:], btc[-1]), hedge_funding=np.zeros((2, li.HOURS + 1)), on_spot=np.arange(n) % 2 == 0)
        a, b = make(0), make(3)
        self.assertTrue(np.array_equal(li.conditions(a, 2), li.conditions(b, 2)))                         # 72 hours old: later bars change nothing
        self.assertFalse(np.array_equal(li.conditions(a, 3), li.conditions(b, 3)))
        week = np.arange(0, li.HOURS + 1, 168)
        x, cost, begin, end, ok = li.trades((2, 1, 0, 0, -1), a, week)
        o = a["open"]
        held = o[:, 74:146]                                                                              # funding is due at every hour after the fill up to and with the exit
        self.assertTrue(np.allclose(x.sum(axis=1), -(o[:, 145] - o[:, 73] - .0001 * held.sum(axis=1)) / o[:, 73]))
        self.assertTrue(((end - begin) == 72).all() and ok.all())
        self.assertTrue(np.allclose(cost, (li.FEE + .002) * (1 + o[:, 145] / o[:, 73])))
        stopped, _, begin, end, _ = li.trades((2, 4, 0, 1, 1), b, week)
        self.assertTrue((end - begin < 720).any())
        self.assertLess(stopped.sum(axis=1).min(), -.25)                                                 # a stop fills after the close that hit it

    def test_stop_target_and_candle_limit(self):
        n = li.LIFE * 60
        def coin(moves):
            o = np.full(n, 100.0)
            for minute, price in moves:
                o[minute:] = price
            return [o, o.copy(), o.copy()]
        m0 = 72 * 60 + 5
        stopped, target, waits, both = coin([]), coin([(m0 + 60, 74.0)]), coin([(m0 + 5000, 95.0)]), coin([])
        stopped[1][m0 + 30] = 120.0                                      # one minute reaches 20% above the entry
        both[1][m0 + 10], both[2][m0 + 10] = 116.0, 70.0
        k = 4
        ls.MINUTES = [stopped, target, waits, both]
        ls.E = dict(first=np.arange(k) * 100, life=np.full(k, li.LIFE), open=np.full((k, li.LIFE), 100.0), funding=np.zeros((k, li.LIFE)), coin=np.arange(k), hedge_open=np.ones((2, li.HOURS + 1)), hedge_funding=np.zeros((2, li.HOURS + 1)))
        got = [ls.one((i, 2, "base", 24, [(1, 1, 2)])) for i in range(k)]                                 # stop 15%, target 22.5%, 168 candles
        self.assertEqual([int(g[2][0]) for g in got], [0, 1, 2, 0])
        self.assertEqual([int(g[1][0]) for g in got], [30, 60, 168 * 60, 10])
        cost = lambda fill, slip: li.FEE + .002 + fill * (li.FEE + slip)
        for g, fill, slip in zip(got, (1.175, .775, .95, 1.155), (.005, 0, .002, .005)):
            self.assertAlmostEqual(float(g[0][0]), 1 - fill - cost(fill, slip))
            self.assertAlmostEqual(float(g[3][0].sum()), float(g[0][0]))                                  # the daily parts add up to the trade
        gap, later, high = coin([(m0 + 30, 130.0)]), coin([(m0 + 31, 140.0)]), coin([(m0 + 30, 118.0)])
        later[1][m0 + 30] = 120.0
        high[1][m0 + 90] = 150.0
        ls.MINUTES = [gap, later, high, coin([])]
        rate = np.zeros((k, li.LIFE))
        rate[3, 72], rate[3, 73] = .5, .001                              # only a payment after the fill counts
        ls.E = dict(ls.E, funding=rate, hedge_open=np.stack([np.ones(li.HOURS + 1), np.where(np.arange(li.HOURS + 1) >= 300 + 100, .8, 1.0)]))
        got = [ls.one((i, 2, "base", 24, [(1, 1, 2)])) for i in range(k)]
        for g, fill in zip(got, (1.30, 1.40)):
            self.assertAlmostEqual(float(g[0][0]), 1 - fill - cost(fill, .005))
        self.assertAlmostEqual(float(got[3][0][0]), .001 - cost(1, .002))
        self.assertAlmostEqual(float(got[3][4][0].sum() - got[3][3][0].sum()), -.2)                       # small coins fell 20% meanwhile
        g = ls.one((2, 2, "stress", 24, [(1, 1, 2)]))                    # filled at 118 an hour later, 150 is the high of the stop minute
        self.assertAlmostEqual(float(g[0][0]), 1 - 150 / 118 - (li.FEE + .004 + 150 / 118 * (li.FEE + .01)))
        z = ls.size(.25, np.array([0]), np.array([10]), 100)
        self.assertAlmostEqual(z, .01 / .26)

    def test_follow_no_lookahead(self):
        old = fo.MINUTES, fo.COINS
        fo.MINUTES, fo.COINS, cut = 1440 * 60, ["ETH", "SOL"], 1440 * 40
        def make(bend):
            rng, out = np.random.default_rng(2), {}
            base = rng.normal(0, .001, fo.MINUTES)
            base[cut:] *= 1 + bend
            for c in ("BTC", "ETH", "SOL"):
                c_ = 100 * np.exp((base + rng.normal(0, .0007, fo.MINUTES)).cumsum())
                v = np.exp(rng.normal(0, 1, fo.MINUTES))
                v[cut:] *= 1 + bend
                out[c] = np.r_[100, c_[:-1]], c_, v, np.arange(fo.MINUTES // 60 + 1) * 1e-6
            return out
        found = set()
        for i, (k, v, f, h, trend, hedge) in enumerate(fo.CELLS):
            if v or f > 2 or h > 1 or trend != hedge:
                continue
            got = []
            for bend in (0, 2):
                fo.DATA = make(bend) if not i or bend not in globals().setdefault("_made", {}) else globals()["_made"][bend]
                globals().setdefault("_made", {})[bend] = fo.DATA
                fo.prepared.cache_clear()
                got.append(fo.cell_events(i, extra=True))
            longest = (fo.HOLDS[h] + 2) * fo.FRAMES[f] // 1440 + 1
            a, b = ([x[(g[0] < cut // 1440 - longest)] for x in g] for g in got)
            found.add((k, len(a[0]) > 0))
            for x, y in zip(a, b):
                self.assertTrue(np.allclose(x.astype(float), y.astype(float)), fo.CELLS[i])
        self.assertTrue({(k, True) for k in range(4)} <= found)
        globals().pop("_made")
        fo.MINUTES, fo.COINS = old

    def test_depth_exits(self):
        n = 90
        o = np.full(n, 100.0)
        h, l, c = o * 1.001, o * .999, o.copy()
        d = dict(o=o, h=h, l=l, c=c, owed=np.zeros(n))
        h[13], l[13] = 106, 94                                            # entry at 11, both levels in one candle: the stop counts
        g, out, hit = de.outcome(d, np.array([10]), 1, 12, np.array([.05]), 1)
        self.assertEqual((round(float(g[0]), 9), int(out[0]), bool(hit[0])), (-.05, 13, True))
        g, out, hit = de.outcome(d, np.array([10]), -1, 12, np.array([.05]), 2)
        self.assertEqual((round(float(g[0]), 9), bool(hit[0])), (-.05, True))
        o[13], l[13] = 90, 89                                             # opened below the stop: filled at the open
        self.assertAlmostEqual(float(de.outcome(d, np.array([10]), 1, 12, np.array([.05]), 1)[0][0]), -.10)
        o[13], h[13], l[13], o[23] = 100, 106, 99, 103
        g, out, hit = de.outcome(d, np.array([10]), 1, 12, np.array([.05]), 1)
        self.assertEqual((round(float(g[0]), 9), int(out[0]), bool(hit[0])), (.05, 13, False))
        d["owed"] = np.arange(n) * .01                                    # by time after 12 candles, with 12 hours of funding of 0.01%
        g, out, hit = de.outcome(d, np.array([10]), 1, 12, np.array([.10]), 1)
        self.assertEqual((round(float(g[0]), 9), int(out[0]), bool(hit[0])), (.0288, 23, False))

    def test_depth_no_lookahead(self):
        size, cut = de.HOURS + de.LEAD + 1, 9000
        def make(bend):
            rng = np.random.default_rng(4)
            x = rng.normal(0, .006, size)
            q = np.c_[np.exp(rng.normal(14, .4, (size, 6))), np.full(size, 110)]
            x[cut:] *= 1 + bend
            q[cut:, :3] *= 1 + bend
            c = 100 * np.exp(x.cumsum())
            o = np.r_[100, c[:-1]]
            return de.prepare(dict(o=o, h=np.maximum(o, c) * 1.002, l=np.minimum(o, c) * .998, c=c, paid=np.zeros(size), q=q, rank=np.full(size, 20)), c)
        a, b = make(0), make(2)
        self.assertTrue(np.allclose(a["score"][:, :cut], b["score"][:, :cut], equal_nan=True))
        self.assertFalse(np.allclose(a["score"][:, cut:], b["score"][:, cut:], equal_nan=True))
        q, k = a["q"], 24 * 63
        self.assertTrue(np.array_equal(de.moved(q, 9)[k:len(q) // 24 * 24], q[:len(q) // 24 * 24 - k]))
        for v in range(0, len(de.VERSIONS), 37):
            x, y = (de.trades(d, de.VERSIONS[v]) for d in (a, b))
            m, k = x[1] < cut - de.LEAD, y[1] < cut - de.LEAD
            self.assertTrue(all(np.allclose(p[m], q[k]) for p, q in zip(x, y)), de.VERSIONS[v])
            self.assertTrue((x[0][1:] > x[1][:-1]).all())

    def test_combined_no_lookahead(self):
        keep = {k: getattr(de, k) for k in (*cb.SETTINGS, "ENTRIES", "VERSIONS", "INDEX", "NEAR", "load", "prepare", "score", "DATA", "REAL")}
        cb.configure()
        size, cut = de.HOURS + de.LEAD + 1, 24 * 400
        def make(bend):
            out = []
            for j in range(12):
                rng = np.random.default_rng(j)
                x, v, buy, paid = rng.normal(0, .006, size), np.exp(rng.normal(0, .5, size)), rng.uniform(.3, .7, size), rng.normal(0, 1e-4, size)
                q = np.c_[np.exp(rng.normal(14, .4, (size, 6))), np.full(size, 110)]
                for y in (x, v, paid):
                    y[cut:] *= 1 + bend * rng.uniform(0, 1, size - cut)
                q[cut:, :3] *= 1 + bend * rng.uniform(0, 1, (size - cut, 3))
                buy[cut:] **= 1 + bend * (j % 2)
                c = 100 * np.exp(x.cumsum())
                o = np.r_[100, c[:-1]]
                out.append(de.prepare(dict(o=o, h=np.maximum(o, c) * 1.002, l=np.minimum(o, c) * .998, c=c, paid=paid, q=q, rank=np.full(size, 20), volume=v, buy=v * buy), c))
            cb.combine(out)
            return out
        try:
            a, b = make(0), make(2)
            s, t = (np.stack([d["score"][0] for d in x]) for x in (a, b))
            self.assertTrue(np.array_equal(s[:, :cut], t[:, :cut]))
            self.assertFalse(np.array_equal(s[:, cut:], t[:, cut:]))
            self.assertTrue((s[:, np.arange(size) % 24 != 23] == 0).all())
            days = s[:, 24 * 40 + 23:24 * 390:24]
            self.assertTrue(all(2.5 < (x.sum(axis=0)).mean() < 3.5 and x.sum(axis=0).max() <= 5 for x in (days > 0, days < 0)))      # equal totals enter together or not at all
            n = 0
            for v in range(0, len(de.VERSIONS), 7):
                for d, e in zip(a[:4], b[:4]):
                    x, y = de.trades(d, de.VERSIONS[v]), de.trades(e, de.VERSIONS[v])
                    m, k = x[1] < cut - de.LEAD, y[1] < cut - de.LEAD
                    n += m.sum()
                    self.assertTrue(all(np.allclose(p[m], q[k]) for p, q in zip(x, y)))
                    self.assertTrue((x[0] % 24 == 0).all())
            self.assertGreater(n, 100)
        finally:
            for k, x in keep.items():
                setattr(de, k, x)


if __name__ == "__main__":
    unittest.main()
