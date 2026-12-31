from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import index_study as s,index_core as core,index_view as view


class IndexCore(TestCase):
    def test_sector_and_costs(self):
        dates=pd.bdate_range('2020-01-01',periods=520)
        names=['A','B','C','D','E','F']
        sectors=dict(zip(names,'XXYZQW'))
        rows=[dict(symbol=n,sector=sectors[n],through='2019-12-31',rank=i+1,
                   forecast=.08,relative=.08,status='Eligible') for i,n in enumerate(names)]
        m=SimpleNamespace(p=SimpleNamespace(dates=dates,sectors=sectors),
                          model=SimpleNamespace(scan=lambda _:rows))
        self.assertEqual(core.select(m,510,{}, {},1),['A','C','D'])
        rows[2]['relative']=.0001
        self.assertEqual(core.select(m,510,{}, {'A':520},1),['B','D','E'])
        rows[2]['through']='2030-01-01'
        with self.assertRaises(ValueError):
            core.select(m,510,{}, {},1)

    def test_cash_and_funding(self):
        self.assertEqual(core.fund_order(100000,0,100,0,50,1),50)
        q=core.fund_order(0,1000,100,5000,1,1)
        self.assertLess(q,0)
        self.assertGreaterEqual(-q*100-core.fee(core.CORE,-q*100,True,1),5000)
        self.assertEqual(core.fund_order(0,1,100,5000,1,1),-1)

    def test_stock_limits_and_stop(self):
        x=np.full((540,4),100.)
        p=SimpleNamespace(names=list('ABCD'),dates=pd.bdate_range('2020-01-01',periods=540),
                          c=x,o=x,atr=x*.02,l=x.copy()-1,liquidity=x*1e5)
        m=SimpleNamespace(p=p,op=x[:,0],close=x[:,0],liq=x[:,0]*1e5,gaps=np.zeros(539,dtype=bool))
        p.l[512,0]=85.
        with patch.object(core,'select',return_value=list('ABC')):
            stats,t,d=core.simulate(m,511,522)
        self.assertEqual(stats['buys'],3)
        self.assertLessEqual(d[0]['stocks'],15000)
        self.assertGreaterEqual(d[0]['core'],84900)
        self.assertEqual([r['price'] for r in t if r['reason']=='Trailing stop'],[93.])
        self.assertGreater(d[1]['cash'],4000)
        self.assertLess(d[2]['cash'],101)
        self.assertEqual(d[-1]['stocks']+d[-1]['core'],0)

    def test_future_hidden(self):
        m,info=s.panel(s.check(),'D')
        a=int(m.p.dates.searchsorted(pd.Timestamp(info['start'])))
        b=a+145
        expected=core.simulate(m,a,b)
        p=m.p
        frames={sym:pd.DataFrame({k:v[:b+1,j] for k,v in zip(s.src.COLUMNS,[p.o,p.h,p.l,p.c,p.v])},
                index=p.dates[:b+1]) for j,sym in enumerate(p.names)}
        m.p=s.Panel(frames,p.sectors)
        m.model=s.Signals(m.p)
        for key in ['op','close','liq','ma','gaps']:
            setattr(m,key,getattr(m,key)[:b+1])
        self.assertEqual(expected,core.simulate(m,a,b))

    def test_archives(self):
        doc=s.check()
        result=view.load()
        used=set()
        for k,info in result['fresh'].items():
            self.assertEqual(len(info['names']),32)
            self.assertTrue(used.isdisjoint(info['names']))
            used.update(info['names'])
            for n in info['names']:
                self.assertLess(doc['latest'].get(n,'0000'),info['start'])
            self.assertEqual(info['previous_fund'],doc['latest'].get(info['fund'],'0000')>=info['start'])
            self.assertGreaterEqual(info['sessions']/info['calendar'],.97)
        for label in ('daily','trades'):
            path=s.REPORT.with_name('index-core-'+label+'.csv')
            self.assertEqual(s.src.digest(path),result[label])
        trades=pd.read_csv(path,dtype={'group':str})
        self.assertTrue((trades.signal<trades.day).all())
        daily=pd.read_csv(s.REPORT.with_name('index-core-daily.csv'))
        self.assertTrue((daily.cash>=-1e-6).all())
        np.testing.assert_allclose(daily.cash+daily.core+daily.stocks,daily.value)
        for (kind,k,method,cost),f in trades.groupby(['sample','group','method','cost']):
            self.assertTrue((f.groupby('name').qty.sum()==0).all())
            stats=result[kind][k]['windows']['Full'][method][str(cost)]['books']['Index core']
            self.assertAlmostEqual(stats['net'],-sum(f.qty*f.price+f.fees)/core.CAPITAL)
            self.assertAlmostEqual(stats['fees'],f.fees.sum())

    def test_dashboard(self):
        app=AppTest.from_string('from desk.index_view import show\nshow()',default_timeout=30).run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertGreaterEqual(len(app.dataframe),2)
        app.checkbox(key='index_stress').check().run()
        self.assertFalse(app.exception,list(app.exception))
        with patch.object(view.src,'digest',return_value='invalid'):
            with self.assertRaises(ValueError):
                view.load()
