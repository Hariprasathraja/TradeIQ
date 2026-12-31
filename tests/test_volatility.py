from unittest import TestCase
from unittest.mock import patch
import json
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import vol_study as s, volatility as vol, vol_view as view


class Volatility(TestCase):
    def test_exposure(self):
        calm=np.ones(61)
        shock=np.array([100.,106.]*31)
        self.assertEqual(vol.exposure(calm,None,False),(1.,0.))
        self.assertEqual(vol.exposure(shock,None,False)[0],.4)
        self.assertAlmostEqual(vol.exposure(shock,1.,False)[0],.9)
        self.assertAlmostEqual(vol.exposure(calm,.4,False)[0],.5)
        self.assertAlmostEqual(vol.exposure(calm,1.,True)[0],.4)
        for bad in (calm[:-1],np.r_[calm,np.nan],np.r_[calm,0]):
            with self.assertRaises(ValueError):
                vol.exposure(bad,None,False)

    def test_funding(self):
        self.assertEqual(vol.rebalance(20000,800,100,0,0,.79,1000,1),0)
        self.assertEqual(vol.rebalance(100000,0,100,0,0,.90,50,1),50)
        self.assertEqual(vol.rebalance(0,1000,100,0,0,.4,10,1),-600)
        order=vol.rebalance(0,1000,100,0,3000,1.,500,1)
        self.assertGreaterEqual(-order*100-vol.fee(vol.CORE,-order*100,True,1),3000)

    def test_unavailable_future(self):
        m,info=s.panel(s.check(),'C')
        a=int(m.p.dates.searchsorted(pd.Timestamp(info['start'])))
        b=a+90
        expected=vol.simulate(m,a,b)
        p=m.p
        frames={sym:pd.DataFrame({k:v[:b+1,j] for k,v in zip(s.src.COLUMNS,[p.o,p.h,p.l,p.c,p.v])},
                index=p.dates[:b+1]) for j,sym in enumerate(p.names)}
        m.p=s.Panel(frames,p.sectors)
        m.model=s.Signals(m.p)
        for key in ['op','close','liq','ma','gaps']:
            setattr(m,key,getattr(m,key)[:b+1])
        self.assertEqual(expected,vol.simulate(m,a,b))
        m.close=m.close.copy()
        m.close[a]*=.75
        _,_,d=vol.simulate(m,a,b)
        self.assertEqual(d[0]['target'],expected[2][0]['target'])
        self.assertEqual(d[0]['volatility'],expected[2][0]['volatility'])
        self.assertTrue(d[1]['defense'])

    def test_archives(self):
        doc=s.check()
        result=view.load()
        first=json.loads(s.src.OUTPUT.read_bytes())
        used=set()
        for k,info in result['fresh'].items():
            self.assertEqual(len(info['names']),32)
            self.assertTrue(used.isdisjoint(info['names']))
            used.update(info['names'])
            for n in [*info['names'],info['fund']]:
                self.assertLess(doc['latest'].get(n,'0000'),info['start'])
            self.assertGreaterEqual(info['sessions']/info['calendar'],.97)
            if 'windows' in first['fresh'][k]:
                self.assertEqual(info['windows'],first['fresh'][k]['windows'])
        for label in ('daily','trades'):
            path=s.REPORT.with_name('volatility-aligned-'+label+'.csv')
            self.assertEqual(s.src.digest(path),result[label])
        trades=pd.read_csv(path,dtype={'group':str})
        self.assertTrue((trades.signal<trades.day).all())
        daily=pd.read_csv(s.REPORT.with_name('volatility-aligned-daily.csv'))
        self.assertTrue((daily.cash>=-1e-6).all())
        self.assertTrue((daily.target.between(.4,1.)).all())
        np.testing.assert_allclose(daily.cash+daily.core+daily.stocks,daily.value)
        for (kind,k,method,cost),f in trades.groupby(['sample','group','method','cost']):
            self.assertTrue((f.groupby('name').qty.sum()==0).all())
            stats=result[kind][k]['windows']['Full'][method][str(cost)]['books']['Adjusted']
            self.assertAlmostEqual(stats['net'],-sum(f.qty*f.price+f.fees)/vol.CAPITAL)
            self.assertAlmostEqual(stats['fees'],f.fees.sum())

    def test_dashboard(self):
        app=AppTest.from_string('from desk.vol_view import show\nshow()',default_timeout=30).run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertGreaterEqual(len(app.dataframe),2)
        app.checkbox(key='vol_stress').check().run()
        self.assertFalse(app.exception,list(app.exception))
        with patch.object(view.src,'digest',return_value='invalid'):
            with self.assertRaises(ValueError):
                view.load()
