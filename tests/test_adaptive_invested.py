from unittest import TestCase
import json
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import adaptive_invested as ai,adaptive_study as study,adaptive_view as view,adaptive_inputs as src


def fixtures():
    f=np.full((520,1),100.)
    p=SimpleNamespace(names=['A'],dates=pd.bdate_range('2020-01-01',periods=520),
        c=f.copy(),o=f.copy(),atr=f*.02,l=f-1,liquidity=f*1e6)
    series=f[:,0].copy()
    return SimpleNamespace(p=p,op=series.copy(),close=series.copy(),ma=series.copy(),liq=series*10000,
                           gaps=np.full(519,False))


class Invested(TestCase):
    def test_defense(self):
        self.assertFalse(ai.defense(96,100,102,False))
        self.assertFalse(ai.defense(99,100,125,False))
        self.assertTrue(ai.defense(89,100,100,False))
        self.assertTrue(ai.defense(96,100,110,True))
        self.assertFalse(ai.defense(101,100,120,True))

    def test_residual_and_liquidity(self):
        m=fixtures()
        m.liq[510]=10000
        with patch.object(ai,'select',return_value=[]):
            s,t,d=ai.simulate(m,511,514)
        self.assertEqual(t[0]['qty'],100)
        self.assertLess(d[1]['cash'],101)
        self.assertAlmostEqual(s['net'],-s['fees']/ai.CAPITAL)
        self.assertEqual(d[-1]['stocks']+d[-1]['core'],0)
        self.assertTrue(all(x['cash']>=0 for x in d))

    def test_stop_cash_waits(self):
        m=fixtures()
        m.p.l[511]=90
        with patch.object(ai,'select',return_value=['A']):
            s,t,d=ai.simulate(m,511,514)
        self.assertGreater(d[0]['cash'],5000)
        self.assertLess(d[1]['cash'],101)
        self.assertEqual(t[2]['reason'],'Trailing stop')
        self.assertGreater(t[3]['day'],t[2]['day'])

    def test_defensive_rebalance(self):
        m=fixtures()
        m.close[511:514]=85
        m.op[512:514]=85
        with patch.object(ai,'select',return_value=[]):
            s,t,d=ai.simulate(m,511,516)
        self.assertAlmostEqual(d[1]['core']/d[1]['value'],.4,delta=.003)
        self.assertLess(d[4]['cash'],101)

    def test_receipts(self):
        r,audit=view.load()
        doc=study.check()
        used=set()
        for key,info in r['fresh'].items():
            self.assertEqual(len(info['names']),32)
            self.assertFalse(used.intersection(info['names']))
            used.update(info['names'])
            self.assertTrue(all(doc['first'].get(s,'9999')>str(info['end'])+'-12-31' for s in info['names']))
        for key in ('daily','trades'):
            path=src.OUTPUT.with_name('adaptive-'+key+'.csv')
            self.assertEqual(src.digest(path),r[key])
        trades=pd.read_csv(path)
        self.assertTrue((trades.signal<trades.day).all())
        for (kind,k,method,cost),f in trades.groupby(['sample','group','method','cost']):
            self.assertTrue((f.groupby('name').qty.sum()==0).all())
            s=r[kind][k]['windows']['Full'][method][str(cost)]['books']['Adaptive']
            self.assertAlmostEqual(s['net'],-sum(f.qty*f.price+f.fees)/ai.CAPITAL)
            self.assertAlmostEqual(s['fees'],f.fees.sum())

    def test_timing(self):
        m,d=study.panel(study.check(),'2022')
        a=m.p.dates.searchsorted(pd.Timestamp(d['start']))
        b=a+125
        expected=ai.simulate(m,a,b)
        p=m.p
        f={s:pd.DataFrame({k:v[:b+1,j] for k,v in zip(src.COLUMNS,[p.o,p.h,p.l,p.c,p.v])},
                index=p.dates[:b+1]) for j,s in enumerate(p.names)}
        m.p=study.Panel(f,p.sectors)
        m.model=study.Signals(m.p)
        for key in ['op','close','liq','ma','gaps']:
            setattr(m,key,getattr(m,key)[:b+1])
        self.assertEqual(expected,ai.simulate(m,a,b))

    def test_dashboard(self):
        app=AppTest.from_string('from desk.adaptive_view import show\nshow()',default_timeout=25).run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertEqual(len(app.dataframe),3)
        app.checkbox(key='adaptive_stress').check().run()
        app.checkbox(key='adaptive_capacity').check().run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertEqual(len(app.dataframe),2)
