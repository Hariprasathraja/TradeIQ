import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk.v55 import Panel,fill,bill,evaluate,CAPITAL,METHODS
from desk.v55_study import REPORT,PLAN,INPUTS,rules,ROOT


class RegimeTests(unittest.TestCase):
    def setUp(self):
        self.close=pd.DataFrame(100.,index=pd.bdate_range('2014-01-01',periods=840),columns=['a','b'])
        self.volume=self.close*10000

    def test_one_percent_and_expiry(self):
        p=Panel(self.close,self.close,self.volume*.001)
        r=p.run('Equity',270,501,detail=True)
        self.assertEqual(r['trades'],5)
        self.assertEqual(r['cancelled'],1)
        self.assertEqual(r['restricted'],5)
        self.assertEqual(r['peak_pct'],1.)
        self.assertEqual(sum(t['quantity'] for t in r['fills']),50)
        self.assertFalse(r['exit_ok'])
        self.assertAlmostEqual(r['net'],-100*r['fees']/CAPITAL)
        self.assertAlmostEqual(sum(t['fees'] for t in r['fills'])+r['exit_cost'],r['fees'])
        self.assertTrue(all(t['signal']<t['day'] for t in r['fills']))
        self.assertEqual(r['fills'][-1]['day'],p.dates[274])

    def test_stress_limit_and_never_uses_same_day_volume(self):
        self.volume.iloc[:270]=10000
        self.volume.iloc[270]=1
        p=Panel(self.close,self.close,self.volume)
        t=p.run('Equity',270,300,detail=True,limit=.0025)
        self.assertEqual(t['fills'][0]['quantity'],25)
        self.assertLessEqual(t['peak_pct'],.25)
        self.assertTrue(all(x['quantity']==25 for x in t['fills']))

    def test_affordability(self):
        q,fee,_=fill(1000,0,15,100.,100000,1,'IN',0)
        self.assertEqual(q,9)
        self.assertLessEqual(q*100+fee,1000)
        q,_,_=fill(500,2,-10,100.,100000,1,'IN',0)
        self.assertEqual(q,-2)
        self.assertEqual(bill(5,100.,5000,True,2,'US',1),2*bill(5,100.,5000,True,1,'US',1))
        self.assertGreater(bill(5,100.,5000,True,1,'IN',0),bill(5,100.,50000,True,1,'IN',0))

    def test_regime_recovery_and_prefix(self):
        self.close.iloc[295:356,0]=83
        self.close.iloc[356:,0]=116
        a=Panel(self.close,self.close,self.volume)
        altered=self.close.copy()
        altered.iloc[460:,0]=70
        b=Panel(altered,altered,self.volume)
        self.assertEqual(a.states[340],'Defensive')
        self.assertEqual(a.targets['Regime'][340,0],.5)
        self.assertAlmostEqual(a.targets['Regime'][410,0],.95)
        np.testing.assert_allclose(a.targets['Regime'][:460],b.targets['Regime'][:460],equal_nan=True)
        self.assertEqual(a.run('Regime',270,460,detail=True),b.run('Regime',270,460,detail=True))

    def test_no_free_costs_or_fake_liquidation(self):
        p=Panel(self.close,self.close,self.volume)
        for key in METHODS:
            x=p.run(key,270,550,detail=True)
            self.assertAlmostEqual(x['net'],-100*x['fees']/CAPITAL)
            self.assertGreater(x['exit_cost'],0)
            self.assertTrue(x['exit_ok'])
            self.assertLess(p.run(key,270,550,scale=2)['net'],x['net'])
            self.assertTrue(all(t['day']!=x['end'] for t in x['fills']))

    def test_bad_volume_and_coverage(self):
        thin=Panel(self.close,self.close,self.volume*.000001)
        result=evaluate(thin,2)
        self.assertFalse(result['passed'])
        self.assertFalse(result['checks']['Each portfolio received a fill'])
        self.volume.iloc[320,0]=0
        with self.assertRaises(ValueError):
            Panel(self.close,self.close,self.volume)

    @unittest.skipUnless(REPORT.exists(),'Archived ETF study missing')
    def test_locked_metrics(self):
        r=json.loads(REPORT.read_text())
        self.assertEqual(rules(),r['plan']['rules'])
        self.assertLess(r['plan']['created'],r['manifest']['created'])
        for g in r['groups'].values():
            self.assertEqual(len(g['runs']),5)
            for row in g['runs']:
                self.assertEqual(row['passed'],all(row['checks'].values()))
                self.assertEqual(row['both'],sum(b['Regime']['net']>b['Equity']['net'] and b['Regime']['dd']<b['Equity']['dd'] for b in row['blocks']))
                for t in row['full'].values():
                    self.assertLessEqual(t['peak_pct'],100*row['limit']+1e-9)

    def test_override_does_not_look_ahead(self):
        from desk.v55_challenge import override
        a=Panel(self.close,self.close,self.volume)
        new=self.close.copy()
        new.iloc[410:,0]=120.
        b=Panel(new,new,self.volume)
        np.testing.assert_allclose(override(a)[:410],override(b)[:410],equal_nan=True)
        self.assertEqual(override(b)[450,0],1.)

    @unittest.skipUnless((ROOT/'reports/v55-challenge.json').exists(),'Additional archive unavailable')
    def test_view_cannot_change_trial(self):
        from streamlit.testing.v1 import AppTest
        with patch('desk.v52_ui.worker') as worker,patch('desk.v52_ui.storage') as store:
            store.return_value.read.return_value=(None,None)
            a=AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            a.segmented_control(key='v52_view').set_value('Results').run()
            a.radio(key='desk_study').set_value('V5.5 market regimes').run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[0].value),10)
            self.assertEqual(len(a.get('plotly_chart')),1)
            a.selectbox(key='v55_pair').set_value('INFRABEES.NS').run()
            self.assertTrue(any('one-session exit' in x.value for x in a.warning))
            a.selectbox(key='v55_cost').set_value(4).run()
            self.assertFalse(a.exception,list(a.exception))
            worker.return_value.enable.assert_not_called()
            worker.return_value.disable.assert_not_called()
            store.return_value.save.assert_not_called()
