import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from database.store import Preferences
from autonomous.store import PortfolioStore
from desk.v60_feed import ShadowMonitor
from desk.v56 import Market,SETTINGS,CAPITAL
from desk.v62 import Diversified
from desk.v63 import Adaptive,mixed,gold_target,score,REQUIRED
from desk.v63_study import ROOT,INDEX,GOLD
from desk.v63_replay import corrected,read_results,SEAL,FIX

if __package__:
    from .test_v62 import sample
else:
    from test_v62 import sample


class GoldTests(unittest.TestCase):
    def test_target_requires_confirmation(self):
        c = np.full((253,2),100.)
        self.assertAlmostEqual(gold_target(c),.2)
        c[-1,0] = 110
        self.assertAlmostEqual(gold_target(c),.1)
        c[-1,:] = 90,100
        self.assertAlmostEqual(gold_target(c),.35)
        c[-1,:] = 90,85
        self.assertAlmostEqual(gold_target(c),.20)
        with self.assertRaises(ValueError):
            gold_target(c[:-1])

    def test_decision_precedes_fill_and_respects_drift(self):
        frames,gold = sample()
        def run():
            t = Adaptive(Market(frames,'IN'),list(frames)[1:],{},gold)
            return mixed(t.market,253,505,SETTINGS[0],.70)
        base = run()
        self.assertEqual(sum(d['submit'] for d in base.decisions),1)
        self.assertTrue(all(d['signal']<d['execution'] for d in base.decisions))
        gold.iloc[253:,1] *= 2
        changed = run()
        self.assertEqual(base.decisions[0],changed.decisions[0])
        self.assertEqual(base.reviews[0],changed.reviews[0])
        self.assertTrue(changed.decisions[1]['submit'])
        self.assertTrue(all(abs(q)<=limit for day,j,q,held,limit in changed.orders))
        self.assertEqual(changed.q.sum(),0)
        self.assertGreaterEqual(changed.cash,0)

    def test_no_leakage_before_cutoff(self):
        frames,gold = sample(random=True)
        def run():
            t = Adaptive(Market(frames,'IN'),list(frames)[1:],{},gold)
            return t.run(253,505,SETTINGS[0])
        before = run()
        for f in [*frames.values(),gold]:
            f.iloc[505:,:2] *= 3
        self.assertEqual(before,run())

    def test_v62_parity(self):
        frames,gold = sample(random=True)
        m = Market(frames,'IN')
        symbols = list(frames)[1:]
        old = Diversified(m,symbols,{},gold)
        new = Adaptive(m,symbols,{},gold)
        for setting in SETTINGS:
            expected,_ = old.run(253,757,setting)
            actual,_,_ = new.run(253,757,setting)
            for k in ('ETF','V62','Basket','Matched','GoldMix','Blend'):
                for field in ('fees','net','dd','fills'):
                    self.assertAlmostEqual(expected[k][field],actual[k][field])

    def test_liquidity_and_losses_on_flat_series(self):
        frames,gold = sample()
        t = Adaptive(Market(frames,'IN'),list(frames)[1:],{},gold)
        full,_,_ = t.run(253,757,SETTINGS[0])
        for x in full.values():
            self.assertAlmostEqual(x['net']*CAPITAL,-x['fees'])
        t.market.med[253:258,2] = 100.
        bad = mixed(t.market,253,757,SETTINGS[0],.70)
        x,_ = score([bad])
        self.assertFalse(x['funded'])
        self.assertIsNone(x['net'])

    def test_reject_unverified_adjustments(self):
        dates = pd.to_datetime(list(FIX))
        data = {}
        records = []
        for s,n in [(INDEX,10),(GOLD,100)]:
            data[s] = pd.DataFrame(dict(Open=1.,High=1.,Low=1.,Close=1.,Volume=1000.),index=dates)
            for day in dates:
                records.append(dict(Symbol=s[:-3],Date=day,Open=n,High=n,Low=n,Close=n,Volume=1000/n,url='fixture'))
        archive = pd.DataFrame(records).set_index(['Symbol','Date'])
        clean,changes = corrected(data,archive)
        self.assertEqual(len(changes),4)
        self.assertEqual(clean[INDEX].Close.iloc[0],10)
        self.assertEqual(data[INDEX].Close.iloc[0],1.)
        archive.iloc[0,0] *= 2
        with self.assertRaises(ValueError):
            corrected(data,archive)

    @unittest.skipUnless(SEAL.exists(),'Earlier replay unavailable')
    def test_receipt_and_windows(self):
        data = read_results()
        self.assertEqual(len(data['panels']),4)
        for p in data['panels'].values():
            self.assertEqual(len(p['runs']),5)
            for r in p['runs']:
                for n,w in r['windows'].items():
                    self.assertEqual(len(w['rows'])*int(n),len(p['dates']))
                    self.assertEqual(set(w['counts']),set(REQUIRED))
                self.assertEqual(all(r['checks'].values()),r['passed'])

    @unittest.skipUnless(SEAL.exists(),'Earlier replay unavailable')
    def test_results_route(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp)/'ui.db'
            db = PortfolioStore(file)
            w = ShadowMonitor(db)
            with (patch('dashboard.ui.Preferences',return_value=Preferences(file)),
                  patch('desk.v52_ui.worker',return_value=w),
                  patch('desk.v60_view.worker',return_value=w)):
                a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30)
                a.query_params['study'] = 'v63'
                a.run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.dataframe[0].value),4)
                a.radio(key='v63_costs').set_value(4).run()
                a.radio(key='v63_panel').set_value('India J recent').run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.dataframe[2].value),3)
                self.assertFalse(db.read('shadow-v60')[1])
