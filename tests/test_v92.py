import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import v92_forward as fw

s,e = fw.s,fw.e


class TestV92(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report,cls.axis = fw.load()

    def test_trend_and_timing(self):
        x = np.arange(1.,211.)
        m = SimpleNamespace(p=SimpleNamespace(dates=pd.date_range('2020-01-01',periods=len(x))),
                            close=x.copy(),gold=x.copy())
        first = e.target(m,199,[])
        self.assertEqual(first['equity'],.85)
        m.close[200:] = np.nan
        self.assertEqual(first,e.target(m,199,[]))
        m.close = x[::-1]
        self.assertEqual(e.target(m,199,[])['gold'],.25)
        m.gold = m.close
        self.assertEqual(e.target(m,199,[])['cash'],.40)
        m.close = np.r_[np.full(70,200.),np.full(129,10.),20.]
        self.assertEqual(e.target(m,199,[])['equity'],.70)
        with self.assertRaises(ValueError):
            e.trend(x,198)
        with self.assertRaises(ValueError):
            e.trend(np.full(200,np.nan),199)

    def test_stock_requirement(self):
        pairs = [dict(scale=k,opened=f'2025-0{i+1}-01',sold='2025-10-01',edge=10.,open_edge=12.)
                 for k in (1,2) for i in range(8)]
        def passed(day):
            return all(a['passed'] for a in e.advantage(pairs,day).values())
        self.assertTrue(passed('2025-10-02'))
        self.assertFalse(passed('2025-10-01'))
        self.assertFalse(passed('2026-10-02'))
        for row in pairs[-4:]:
            row['open_edge'] = -1.
        self.assertFalse(passed('2025-12-31'))
        for row in pairs:
            row.update(opened='2025-01-01',open_edge=12.)
        self.assertFalse(passed('2025-12-31'))

    def test_receipts_and_failed_screen(self):
        self.assertFalse(self.report['passed'] or self.report['stocks_passed'] or self.axis['passed'])
        self.assertIn('Discontinuous',self.report['unavailable'])
        self.assertNotIn(s.EXTERNAL,self.report['panels'])
        self.assertEqual(self.axis['original'],s.digest(s.RESULT))
        for k in s.FILES:
            self.assertEqual(self.report[k],s.digest(s.path(k)))
        for name in ('Standard','Exact only'):
            for w,win in self.report['panels'][s.MAIN][name]['windows'].items():
                for scale,info in win['costs'].items():
                    ref = json.loads(s.old.REPORT.read_bytes())['cases'][name]['windows']
                    prior = ref[w if w!='2026' else '2026 YTD']['costs'][scale]['books']
                    for n in (*e.CONTROLS,'V9.0','V9.1'):
                        self.assertEqual(info['books'][n],prior[n])

    def test_accounts(self):
        ledger = pd.read_csv(s.path('orders'))
        self.assertTrue((ledger.signal<ledger.day).all())
        for (panel,case,method,cost),items in ledger.groupby(['panel','case','method','scenario']):
            report = self.report['panels'][panel][case]['windows']['Full']['costs'][str(cost)]['books'][method]
            self.assertTrue((items.groupby('name').qty.sum()==0).all())
            self.assertAlmostEqual(items.cost.sum(),report['fees'])
            self.assertAlmostEqual(-sum(items.qty*items.price+items.cost)/100000,report['net'])
        days = pd.read_csv(s.path('daily'))
        self.assertGreaterEqual(days.cash.min(),-.0001)
        np.testing.assert_allclose(days.value,days.etf+days.gold+days.cash+days.stocks)
        targets = pd.read_csv(s.path('targets'))
        np.testing.assert_allclose(targets.equity+targets.gold+targets.cash,1.)
        buys = targets[targets.stock_limit>0]
        self.assertTrue((buys.passed1 & buys.passed2 & (buys.equity_checks==2)).all())
        self.assertEqual(pd.read_csv(s.path('rolling'))['first'].nunique(),23)

    def test_no_backfill(self):
        self.assertIn('Paused',fw.collect(lambda:False))
        with patch.object(s,'ist_now',return_value=pd.Timestamp('2026-12-31 16:59',tz='Asia/Kolkata')):
            self.assertIn('Waiting',fw.collect(lambda:True))
        self.assertEqual(fw.outcomes(None,fw.dates[2],[dict(day=fw.dates[0])],None,None,None),({},[]))
        with patch.object(fw,'rules',return_value={}):
            with self.assertRaises(ValueError):
                fw.locked()

    def test_monthly_replay(self):
        if not s.fw.f.prices.GOLD.is_file():
            self.skipTest('Requires original local price history')
        # Exercise the actual forward account comparison on a completed interval.
        m=s.old.s.f.market()
        dates=m.p.dates
        start=int(dates.get_loc('2026-11-30'))
        signal='2026-11-30'
        end='2026-12-30'
        controls={}
        for scale in (1,2):
            records={}
            for name in e.CONTROLS[:2]:
                stats,orders,_=s.old.book.simulate(m,{start:None},start+1,len(dates)-1,name,scale)
                records[name]=dict(stats,orders=orders)
            controls[str(scale)]=dict(records,Ensemble=dict(orders=[]))
        frame=pd.DataFrame([dict(day=signal,idx=start)])
        original={signal:dict(forecast=dict(screen=frame.to_dict('records'),pred={},meta={})),
                  end:dict(outcomes=controls)}
        paired=dict(outcomes={k:{e.HOLD:v[e.HOLD],e.MIX:v[e.MIX],'V9.0':v['Ensemble'],'V9.1':{}}
                              for k,v in controls.items()})
        rows=[dict(day=signal,policy=e.target(m,start,[]))]
        with patch.object(fw,'dates',[signal,end]),patch.object(fw.fw,'outcomes',return_value=controls):
            actual,samples=fw.outcomes(m,end,rows,[],original,paired)
            self.assertEqual(samples,[])
            self.assertEqual(actual['1'][e.MODEL],actual['1'][e.ADAPTIVE])
            self.assertEqual(actual['2'][e.MODEL]['orders'][-1]['why'],'Final sale')
            paired['outcomes']['1'][e.HOLD]={}
            with self.assertRaises(ValueError):
                fw.outcomes(m,end,rows,[],original,paired)

    def test_dashboard(self):
        a=AppTest.from_string('from desk.v92_view import show\nshow()',default_timeout=45).run()
        self.assertFalse(a.exception or a.warning)
        self.assertEqual(a.dataframe[0].value.iloc[0]['Portfolio'],e.MODEL)
        a.checkbox(key='v92_exact').check()
        a.checkbox(key='v92_cost').check().run()
        self.assertEqual(a.dataframe[0].value.iloc[0]['Stock buys'],2)
        a.selectbox(key='v92_panel').select('Axis funds · exploratory only').run()
        self.assertIn('exploratory',a.selectbox(key='v92_panel').value)
        self.assertIn('failed',a.warning[0].value)
        self.assertTrue(a.dataframe[0].value.Portfolio.str.contains('NIFTYAXIS').any())
        a.radio(key='v92_page').set_value('Rules').run()
        self.assertFalse(a.exception)
        if s.fw.f.prices.GOLD.is_file():
            a.radio(key='v92_page').set_value('Forward check').run()
            self.assertFalse(a.exception or a.warning)
