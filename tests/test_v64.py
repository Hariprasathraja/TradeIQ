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
from desk.v56 import SETTINGS,CAPITAL
from desk.v64 import Trial,core,ranking,choose,BENCH
from desk.v64_study import choose as form,ROOT
from desk.v64_audit import read_results,SEAL,identity
from desk.v64_stress import read as stress


def fake(frames=757,flat=False):
    dates = pd.bdate_range('2016-01-01',periods=frames)
    rng = np.random.default_rng(6421)
    d = {}
    for s in ['index','gold']+[str(i) for i in range(10)]:
        p = np.full(frames,100.) if flat else 100*np.exp(np.cumsum(rng.normal(.0003,.014,frames)))
        d[s] = pd.DataFrame(dict(Open=p,Close=p,Volume=1e7),index=dates)
    return d


def make(data):
    return Trial(data,'index','gold',list(data)[2:])


class FixedTargetTests(unittest.TestCase):
    def test_identifier_collision_and_alias(self):
        old = pd.DataFrame({'SYMBOL':['A','B'],'ISIN':['INE001A01011','INE002B01011']})
        now = pd.DataFrame({'SYMBOL':['C','D'],'ISIN NUMBER':['INE001A01011','INE002B01012']})
        changes = pd.DataFrame({'OLD SYMBOL':['A','B'],'NEW SYMBOL':['C','D']})
        members = [dict(symbol='A.NS',isin='INE001A01011'),dict(symbol='B.NS',isin='INE002B01011'),
                   dict(symbol='E.NS',isin='INE001B01011')]
        audit = identity(members,old,changes,now)
        self.assertEqual(audit['aliases'],{'A.NS':'C.NS'})
        self.assertIn('E.NS',audit['rejected'])

    def test_formation_uses_median_and_prior_presence(self):
        sample = pd.DataFrame([dict(SYMBOL=f'X{i}',ISIN=f'INE{i:03}X',TOTTRDVAL=100-i) for i in range(44)])
        odd = sample.copy()
        odd.loc[43,'TOTTRDVAL'] = 1e10
        members = form([sample,sample.iloc[1:],odd],sample.iloc[2:])
        self.assertEqual(len(members),40)
        self.assertEqual(members[0]['symbol'],'X2.NS')
        self.assertEqual(members[-1]['symbol'],'X41.NS')
        self.assertEqual([m['basket'] for m in members],list('ABCD')*10)

    def test_ranking_and_retention(self):
        p = np.full((253,10),100.)
        p[:,0] = np.linspace(100.,200.,253)
        self.assertEqual(np.argmax(ranking(p)),0)
        q = np.zeros(10)
        q[6:8] = 1
        args = (np.arange(10)[::-1],q,np.full(10,100.),np.full(10,1e7),30000,.01)
        held = choose(*args,True)
        new = choose(*args,False)
        self.assertGreater(held[6],0)
        self.assertEqual(held[7],0)
        self.assertEqual(new[6],0)
        self.assertAlmostEqual(held.sum(),1.)
        args[2][6] = 40000.
        self.assertEqual(choose(*args,True)[6],0)

    def test_no_future_prices(self):
        data = fake()
        before = make(data).run(253,505,SETTINGS[0])
        for f in data.values():
            f.iloc[505:,:2] *= 3
        self.assertEqual(before,make(data).run(253,505,SETTINGS[0]))

    def test_flat_prices_costs_and_funding(self):
        trial = make(fake(flat=True))
        for setting in SETTINGS:
            values,_,_ = trial.run(253,757,setting)
            for x in values.values():
                self.assertTrue(x['feasible'])
                self.assertAlmostEqual(x['net']*CAPITAL,-x['fees'])
            b = core(trial.pair,253,757,setting)
            self.assertEqual(len(b.reviews),1)
            self.assertEqual(b.q.sum(),0)
            self.assertTrue(all(abs(q)<=limit for day,j,q,held,limit in b.orders))
        trial.pair.med[253:258,2] = 1
        self.assertFalse(trial.run(253,757,SETTINGS[0])[0]['V64']['feasible'])

    def test_review_intervals_and_controls(self):
        d = fake(flat=True)
        d['gold'].iloc[254:,:2] *= 2
        trial = make(d)
        b = core(trial.pair,253,757,SETTINGS[0])
        self.assertEqual([r['day'] for r in b.reviews],[253,316])
        self.assertTrue(all(r['day']<752 for r in b.reviews))
        a = trial.evaluate(SETTINGS[0])
        for k,w in a['windows'].items():
            self.assertEqual(len(w['rows'])*int(k),504)
            self.assertEqual(set(w['counts']),set(BENCH))
            for r in w['rows']:
                self.assertEqual(r['V64'],r['NoBuffer'])

    @unittest.skipUnless(SEAL.exists(),'Study not sealed yet')
    def test_archive(self):
        data = read_results()
        extra = stress()
        self.assertFalse(extra['eligible'])
        self.assertEqual(len(extra['events']),9)
        self.assertEqual(len(extra['symbols']),10)
        self.assertFalse(data['panels'][extra['key']]['complete'])
        self.assertEqual(len(data['panels']),8)
        for p in data['panels'].values():
            self.assertEqual(set(p['symbols'])|set(p['missing']),{r['symbol'] for r in p['members']})
            if p['missing']:
                self.assertFalse(p['passed'])
                self.assertFalse(p['complete'])
            if p['runs']:
                self.assertEqual(len(p['runs']),5)
                self.assertEqual(len(p['dates']),1513)

    @unittest.skipUnless(SEAL.exists(),'Study not sealed yet')
    def test_view(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'view.db'
            w = ShadowMonitor(PortfolioStore(path))
            with (patch('dashboard.ui.Preferences',return_value=Preferences(path)),
                  patch('desk.v52_ui.worker',return_value=w),
                  patch('desk.v60_view.worker',return_value=w)):
                a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30)
                a.query_params['study']='v64'
                a.run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.dataframe[0].value),8)
                a.radio(key='v64_cost').set_value(4).run()
                for key in ('2016 A','2016 D · stress','2021 D'):
                    a.selectbox(key='v64_basket').set_value(key).run()
                    self.assertFalse(a.exception,list(a.exception))
                self.assertFalse(a.exception,list(a.exception))
                self.assertFalse(w.db.read('shadow-v60')[1])
