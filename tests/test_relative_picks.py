from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import relative_study as s,relative_picks as p,relative_forward as f,relative_view as view


class RelativePicks(TestCase):
    def test_equal_debit(self):
        for scale in [1,2]:
            r=p.matched('S',10,500,530,254,264,scale)
            self.assertEqual(r['etf_units'],19)
            self.assertAlmostEqual(r['budget'],5000+p.fee('S',5000,False,scale))
            self.assertAlmostEqual(r['stock'],5300-p.fee('S',5300,True,scale)-r['budget'])
            self.assertAlmostEqual(r['etf'],19*10-p.fee(p.CORE,19*254,False,scale)-p.fee(p.CORE,19*264,True,scale))
            self.assertAlmostEqual(r['edge'],r['stock']-r['etf'])

    def test_exit_times(self):
        h=dict(name='A',qty=10,entry=400,etf_entry=200,signal='s',opened='a')
        gap=p.comparison(h,'b',350,'Trailing stop',190,220,1,True)
        stop=p.comparison(h,'b',350,'Trailing stop',190,220,1,False)
        self.assertFalse(gap['proxy'])
        self.assertTrue(stop['proxy'])
        self.assertAlmostEqual(stop['open_edge'],gap['edge'])
        self.assertLess(stop['edge'],gap['edge'])

    def test_no_future(self):
        m,info=s.panel(s.check(),'G')
        a=int(m.p.dates.searchsorted(pd.Timestamp(info['start'])))
        b=a+150
        expected=p.simulate(m,a,b)
        self.assertTrue(expected[-1])
        x=m.p
        frames={sym:pd.DataFrame({k:v[:b+1,j] for k,v in zip(s.src.COLUMNS,[x.o,x.h,x.l,x.c,x.v])},
                index=x.dates[:b+1]) for j,sym in enumerate(x.names)}
        m.p=s.Panel(frames,x.sectors)
        m.model=s.Signals(m.p)
        for key in ['op','close','liq','ma','gaps']:
            setattr(m,key,getattr(m,key)[:b+1])
        self.assertEqual(expected,p.simulate(m,a,b))
        with self.assertRaises(ValueError):
            p.forecasts(m,509)

    def test_forward(self):
        dates=pd.bdate_range('2026-12-28',periods=3)
        def market(k):
            days=pd.bdate_range(end=dates[k-1],periods=k+25)
            k=len(days)
            bars=np.full((k,1),100.)
            return SimpleNamespace(p=SimpleNamespace(names=['A'],dates=days,c=bars,o=bars,l=bars,atr=bars*.02),
                                   op=bars[:,0],close=bars[:,0],volume=bars[:,0]*1e5,data_id='v')
        def run(k,prior=None,hour=18):
            stamp=dates[k-1].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=hour)
            source=dict(day=str(stamp.date()),data='v',receipt='source')
            m=market(k)
            with patch.object(p,'plan',return_value=[]):
                return f.advance(m,prior,stamp,source,'pin')
        r=run(1)
        self.assertEqual(r['orders'],[])
        r2=run(3,r)
        self.assertEqual(len(r2['marks']),2)
        self.assertEqual(r2['state']['pending'],[])
        self.assertEqual(r['state'],p.initial())
        with self.assertRaises(ValueError):
            run(3,r2)
        with self.assertRaises(ValueError):
            run(2,r,16)
        self.assertIn('Paused',f.collect(lambda:False))
        with TemporaryDirectory() as tmp, patch.object(f,'locked',return_value=({'baseline':'2026-12-24','receipt':'before'},'pin')),patch.object(f.stock,'read',return_value=[dict(day='2026-12-24',receipt='before'),dict(day=r['day'],receipt='source')]):
            out=Path(tmp)/('close-'+r['day']+'.json')
            out.write_bytes(f.stock.encode(r))
            self.assertEqual(f.read(Path(tmp)),[r])
            r['state']['cash']+=5000
            out.write_bytes(f.stock.encode(r))
            with self.assertRaises(ValueError):
                f.read(Path(tmp))

    def test_evidence(self):
        f.locked()
        doc=s.check()
        result,all_pairs=view.load()
        self.assertFalse(result['passed'])
        self.assertIn('reason',result['incomplete'])
        g,h=result['fresh'].values()
        self.assertTrue(set(g['names']).isdisjoint(h['names']))
        for info in (g,h):
            self.assertEqual(len(info['names']),32)
            for n in [*info['names'],info['fund']]:
                self.assertLess(doc['latest'].get(n,'0000'),info['start'])
        self.assertTrue((all_pairs.signal<all_pairs.opened).all())
        self.assertTrue((all_pairs.opened<=all_pairs.sold).all())
        np.testing.assert_allclose(all_pairs.stock-all_pairs.etf,all_pairs.edge)
        for label in ['daily','trades']:
            path=s.REPORT.with_name('relative-picks-'+label+'.csv')
            self.assertEqual(s.src.digest(path),result[label])
        trades=pd.read_csv(path,dtype={'group':str})
        for (kind,k,method,cost),rows in trades.groupby(['sample','group','method','cost']):
            self.assertTrue((rows.groupby('name').qty.sum()==0).all())
            stats=result[kind][k]['windows']['Full'][method][str(cost)]['books']['Relative']
            self.assertAlmostEqual(stats['net'],-sum(rows.qty*rows.price+rows.fees)/p.CAPITAL)
            picks=all_pairs[(all_pairs.group==k)&(all_pairs.method==method)&(all_pairs.cost==cost)&(all_pairs.strategy=='Relative')]
            self.assertEqual(stats['buys'],len(picks))
            self.assertAlmostEqual(stats['matched'],picks.edge.sum())

    def test_view(self):
        app=AppTest.from_string('from desk.relative_view import show\nshow()',default_timeout=30).run()
        self.assertFalse(app.exception,list(app.exception))
        app.selectbox(key='pair_group').select('D').run()
        app.selectbox(key='pair_model').select('Index core').run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertEqual(len(app.dataframe[-1].value),8)
        app.checkbox(key='pair_stress').check().run()
        self.assertFalse(app.exception,list(app.exception))
        with patch.object(view.src,'digest',return_value='changed'):
            with self.assertRaises(ValueError):
                view.load()
