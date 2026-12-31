import unittest
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk.v56 import Market, CAPITAL, SETTINGS
from desk.v59 import Trial
from desk.v62 import Diversified, BENCH, study
from desk.v62_study import read_results, SEAL, hashes, MANIFEST
import json


def sample(length=757,random=False):
    prices = np.full((length,12),100.)
    if random:
        prices *= np.exp(np.cumsum(np.random.default_rng(72).normal(.0003,.01,prices.shape),axis=0))
    dates = pd.bdate_range('2019-01-01',periods=length)
    frames = {str(i):pd.DataFrame(dict(Open=p,Close=p,Volume=1e7),index=dates)
              for i,p in enumerate(prices.T)}
    gold = frames.pop('11')
    return frames,gold


def trial(random=False):
    frames,gold = sample(random=random)
    return Diversified(Market(frames,'IN'),list(frames)[1:],{},gold)


class StudyTests(unittest.TestCase):
    def test_retention_applies_only_to_small_gap(self):
        t = trial()
        q = np.zeros(10,dtype=int)
        q[1] = 50
        initial = t.choose(505,30000,.01)
        self.assertGreater(initial[0],0)
        t.scores[505][:2] = [.59,.5]
        kept = t.retain(505,30000,.01,q)
        self.assertAlmostEqual(kept[1],initial[0])
        self.assertAlmostEqual(kept.sum(),initial.sum())
        t.scores[505][0] = .61
        np.testing.assert_array_equal(t.retain(505,30000,.01,q),initial)
        t.scores[505][0] = .59
        t.m.med[505,2] = 1000
        self.assertEqual(t.retain(505,30000,.01,q)[1],0)

    def test_no_future_price_leakage(self):
        frames,gold = sample(random=True)
        def run():
            t = Diversified(Market(frames,'IN'),list(frames)[1:],{},gold)
            return t.buffered(253,757,SETTINGS[0],30000).reviews[0],t.run(253,505,SETTINGS[0])[0]
        expected = run()
        for f in [*frames.values(),gold]:
            f.iloc[505:,:2] *= 2
        self.assertEqual(run(),expected)

    def test_all_costs_on_flat_prices_and_infeasible_exit(self):
        t = trial()
        for setting in SETTINGS:
            results,_ = t.run(253,757,setting)
            for r in results.values():
                self.assertTrue(r['feasible'])
                self.assertGreater(r['fees'],0)
                self.assertAlmostEqual(r['net']*CAPITAL,-r['fees'])
        t.gold.med = t.gold.med.copy()
        t.gold.med[-5:] = 20
        results,_ = t.run(253,757,SETTINGS[0])
        self.assertIsNone(results['V62']['net'])
        self.assertTrue(results['ETF']['feasible'])
        self.assertGreater(results['Matched']['residual'],0)

    def test_v59_and_passive_parity(self):
        t = trial(True)
        ref = Trial(t.m,t.symbols,{})
        for setting in SETTINGS:
            expected,_ = ref.run(253,757,setting)
            actual,_ = t.run(253,757,setting)
            for name in ['V59','ETF','Blend','Basket']:
                for k in ['fees','fills','net','dd']:
                    self.assertAlmostEqual(actual[name][k],expected[name][k])

    def test_resets_and_coverage(self):
        t = trial(True)
        result = study(t,SETTINGS[0])
        self.assertFalse(result['passed'])
        self.assertFalse(result['checks']['Financial coverage'])
        for length,window in result['windows'].items():
            self.assertEqual(len(window['rows']),504//int(length))
            for r in window['rows']:
                self.assertEqual(r['V62'],r['NoBuffer'])
            self.assertEqual(set(window['counts']),set(BENCH))

    def test_alignment(self):
        frames,gold = sample()
        with self.assertRaises(ValueError):
            Diversified(Market(frames,'IN'),list(frames)[1:],{},gold.iloc[:-1])

    def test_shifted_period_and_independent_controls(self):
        from desk.v62_starts import shifted,counts
        frames,gold = sample(random=True)
        market = Market(frames,'IN')
        t = shifted(market,gold,63,1,list(frames)[1:],{})
        self.assertEqual(t.audit[0]['signal'],market.dates[315])
        values,_ = t.run(253,505,SETTINGS[0])
        original = trial(True).run(316,568,SETTINGS[0])[0]
        for k in BENCH+('V62',):
            self.assertAlmostEqual(values[k]['net'],original[k]['net'])
        stats = counts([dict(values=values,covered=False,execution='Close')],'Close','ETF')
        self.assertEqual((stats['invalid'],stats['both']),(1,0))
        with self.assertRaises(ValueError):
            shifted(market,gold,253,1,list(frames)[1:],{})

    def test_study_receipt_and_dashboard(self):
        if not SEAL.exists():
            self.skipTest('Study not yet sealed')
        report = read_results()
        self.assertEqual(hashes(),json.loads(MANIFEST.read_text())['hashes'])
        self.assertEqual(len(report['panels']),4)
        src = 'from desk.v62_view import view\nview(lambda *a: None)'
        a = AppTest.from_string(src,default_timeout=30).run()
        self.assertFalse(a.exception,list(a.exception))
        self.assertEqual(len(a.dataframe[0].value),4)
        a.radio(key='v62_costs').set_value(3).run()
        self.assertFalse(a.exception,list(a.exception))
