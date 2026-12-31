from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import defense_view as view
from desk.defense_view import s,d,counts,CANDIDATE


class Research(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=view.read()

    def test_signals_are_causal(self):
        data,_=d.plan.history.archive.prepare(d.v80.ARCHIVE)
        close=data[d.v80.ARCHIVE]['Adj Close']
        self.assertEqual(d.signals(close,.12),d.v80.signals(close,True))
        for fn in (d.signals,s.q.signals):
            full=fn(close)
            for n in (200,230,420,810,1200,1700,len(close)-1):
                self.assertEqual(fn(close.iloc[:n]),full[:n])
            with self.assertRaises(ValueError):
                fn(close.iloc[::-1])

    def test_separate_shock_and_slow_decline(self):
        # Volatility is measured before the shock.
        base=[100.]*220
        shock=pd.Series(base+[86.,102.])
        self.assertEqual(s.q.signals(shock)[-2:],[True,False])
        self.assertFalse(d.signals(shock)[-2])
        slow=pd.Series(base+list(np.linspace(100,86,50)))
        self.assertFalse(s.q.signals(slow)[-1])
        self.assertTrue(d.signals(slow,.12)[-1])
        deep=pd.Series(base+list(np.linspace(100,79,50)))
        self.assertTrue(s.q.signals(deep)[-1])
        self.assertTrue(d.signals(deep)[-1])

    def test_attribution(self):
        df=view.attribution(self.doc['primary'])
        self.assertEqual(len(df),8)
        np.testing.assert_allclose(df['85/15 vs equity']+df['V8.1 vs 85/15'],df['Total vs equity'])
        losses=df[df['Total vs equity']<0]
        self.assertEqual(len(losses),5)
        self.assertEqual((losses['85/15 vs equity']>0).sum(),3)

    def test_comparison(self):
        d.baseline_check(self.doc['primary'])
        pairs=list(s.groups(self.doc))
        self.assertEqual([(counts(ps)['valid'],counts(ps)[CANDIDATE]['joint']) for _,ps in pairs],
                         [(8,6),(9,3),(18,10),(8,7),(80,23)])
        a=counts(self.doc['primary'])
        self.assertEqual(a[d.ORIGINAL]['joint'],3)
        self.assertEqual(a[d.CANDIDATE]['joint'],6)
        self.assertEqual(a[CANDIDATE]['passed'],0)
        self.assertEqual(a[CANDIDATE]['profit'],8)
        self.assertLess(max(a[CANDIDATE]['drawdowns']),max(a[d.ORIGINAL]['drawdowns']))
        self.assertEqual(counts(self.doc['supplement']['NIFTY1.NS']['periods'])['valid'],6)

    def test_strict_and_shared_denominator(self):
        ps=deepcopy(self.doc['primary'])
        for p in ps:
            books=p['cases']['Double costs']['252']
            books[CANDIDATE]['net']=books[d.EQUITY]['net']
        self.assertEqual(counts(ps)[CANDIDATE]['joint'],0)
        ps[0]['cases']['Double costs']['252'][CANDIDATE]['valid']=False
        self.assertEqual(counts(ps)['valid'],7)

    def test_evidence_integrity(self):
        with patch.object(view,'PIN','bad'):
            with self.assertRaises(ValueError):
                view.read()
        manifest=s.load(s.q.MANIFEST)
        original=s.load(s.p.MANIFEST)
        f=s.corrected('BSLNIFTY.NS',manifest,original)
        self.assertEqual(f.loc['2021-11-25','Close'],19.58)
        self.assertEqual(f.loc['2021-11-25','Volume'],114973)
        manifest['files']['2021-11-25']['sha']='bad'
        with self.assertRaises(RuntimeError):
            s.corrected('BSLNIFTY.NS',manifest,original)

    def test_locked_replay(self):
        with patch('requests.get',side_effect=AssertionError('network')):
            self.assertEqual(s.compute(),self.doc)
            self.assertEqual(d.compute(),s.load(d.RESULT))

    def test_ui(self):
        with patch('requests.get',side_effect=AssertionError('network')):
            page=AppTest.from_string('from desk.defense_view import panel\npanel()',default_timeout=20).run()
        self.assertFalse(page.exception,list(page.exception))
        self.assertEqual(len(page.dataframe),2)
        self.assertEqual(len(page.get('download_button')),1)
        self.assertEqual(len(page.dataframe[0].value),8)
        self.assertEqual(len(page.dataframe[1].value),5)
