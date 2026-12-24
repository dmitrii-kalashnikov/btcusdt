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


if __name__ == "__main__":
    unittest.main()
