import json
from copy import copy,deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from autonomous.store import PortfolioStore
from config import ROOT
from database.store import Preferences
from data.hybrid_quotes import local,row
from data.market import demo_data
from desk.engine import Limits,levels,replay,summary
from desk.feed import signals,BASKETS
from desk.model import Panel,UNIVERSE
from desk.service import KEY as ORIGINAL
from desk.v51 import Signals, FULL, BASE, initial,step,simulate,reserve
from desk.v51_forward import KEY,record,advance,TrendMonitor
from desk.v51_study import protocol,PLAN,OUTPUT,metrics


class TrendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames={s:demo_data(s,830) for s in UNIVERSE}
        cls.p=Panel(cls.frames)
        cls.cfg=Limits()
        cls.cost=cls.cfg.costs()
        cls.now=local('2025-12-31 19:00')

    def test_training_window_and_weekly_data_are_causal(self):
        cut=610
        changed=deepcopy(self.frames)
        for f in changed.values():
            f.iloc[cut+1:]*=2
        a,b=Signals(self.p),Signals(Panel(changed))
        self.assertEqual(a.forecast(cut)[3],cut-1)
        self.assertEqual(a.scan(cut),b.scan(cut))
        self.assertEqual(reserve(a,cut,initial(self.cfg),self.cost),reserve(b,cut,initial(self.cfg),self.cost))
        self.assertTrue(all(a.entry_day[i]==(self.p.dates[i].weekday()==0) for i in range(1,cut)))
        with self.assertRaises(ValueError):
            a.forecast(100)

    def fixture(self):
        p=copy(self.p)
        for field in ('o','h','l','c','v','atr'):
            setattr(p,field,getattr(p,field).copy())
        p.regime=lambda i:'Trend'
        p.atr[601:,0]=2.
        p.o[601:,0]=100.
        p.h[601:,0]=114.
        p.l[601:,0]=99.
        p.c[601:,0]=110.
        p.c[550:601,0]=100.
        name=p.names[0]
        q=levels(dict(price=100.,atr=2.,symbol=name,sector=p.sectors[name]),1e5,1e5,2000,'Trend',self.cfg,self.cost)
        q.update(signal=str(p.dates[600].date()),initial_stop=q['stop'],reference=q.pop('target'))
        s=initial(self.cfg)
        s['pending']=[q]
        return Signals(p),s,name

    def test_trail_first_applies_tomorrow_and_never_falls(self):
        model,s,n=self.fixture()
        step(model,601,s,self.cost)
        self.assertEqual(len(s['fills']),1)
        self.assertEqual(s['holdings'][n]['stop'],104.)
        p=model.p
        p.o[602,0],p.l[602,0],p.c[602,0],p.atr[602,0]=109.,105.,107.,4.
        step(model,602,s,self.cost)
        self.assertEqual(s['holdings'][n]['stop'],104.)
        p.o[603,0]=108.
        step(model,603,s,self.cost)
        self.assertEqual(s['fills'][-1]['price'],104.)
        self.assertEqual(s['fills'][-1]['reason'],'Trailing stop')
        self.assertEqual(s['cooldown'][n],10)
        self.assertAlmostEqual(s['cash']-self.cfg.capital,s['fills'][-1]['pnl'])
        for i in range(604,614):
            step(model,i,s,self.cost)
        self.assertNotIn(n,s['cooldown'])

    def test_stop_gap_and_cancellation(self):
        model,s,n=self.fixture()
        step(model,601,s,self.cost)
        model.p.o[602,0]=99.
        step(model,602,s,self.cost)
        self.assertEqual(s['fills'][-1]['price'],99.)
        self.assertEqual(s['fills'][-1]['reason'],'Opening gap')
        for case in ['band','date','halt','risk']:
            model,s,n=self.fixture()
            if case=='band':
                model.p.o[601,0]=102.
            if case=='date':
                s['pending'][0]['signal']=str(model.p.dates[599].date())
            if case=='halt':
                s['peak']=120000
            if case=='risk':
                s['pending'][0]['loss']=510.
            step(model,601,s,self.cost)
            self.assertFalse(s['holdings'] or s['pending'] or s['fills'])
            self.assertEqual(len(s['events']),1)

    def test_early_trend_break_and_maximum_age(self):
        for age in (9,62):
            model,s,n=self.fixture()
            step(model,601,s,self.cost)
            s['holdings'][n]['age']=age
            model.p.o[602,0],model.p.l[602,0]=110.,106.
            model.ma50=model.ma50.copy()
            model.ma50[602,0]=111.
            step(model,602,s,self.cost)
            if age==9:
                self.assertTrue(s['holdings'][n]['exit_next'])
                model.p.o[603,0]=108.
                step(model,603,s,self.cost)
                self.assertEqual(s['fills'][-1]['reason'],'Trend break')
                self.assertEqual(s['fills'][-1]['price'],108.)
            else:
                self.assertEqual(s['fills'][-1]['reason'],'Maximum age')

    def test_no_midweek_reservations(self):
        model=Signals(self.p)
        i=next(i for i in range(600,700) if not model.entry_day[i])
        s=initial(self.cfg)
        rows=reserve(model,i,s,self.cost)
        self.assertFalse(s['pending'])
        self.assertTrue(all(not r['checks']['First close of the week'] for r in rows))
        j=next(i for i in range(600,700) if model.entry_day[i])
        s['cooldown']={n:2 for n in self.p.names}
        reserve(model,j,s,self.cost)
        self.assertFalse(s['pending'])

    def test_replay_reconciles(self):
        m=Signals(self.p)
        for multiple in (1,2):
            a=simulate(m,578,830,BASE,self.cfg,multiple)
            b=simulate(m,578,830,FULL,self.cfg,multiple)
            self.assertEqual(summary(a),summary(replay(self.p,self.cfg,252,multiple)))
            self.assertEqual(metrics(a)['passive'],metrics(b)['passive'])
            self.assertFalse(b['holdings'] or b['pending'])
            self.assertTrue(all(t['date']>t['reason'] for t in b['fills'] if t['action']=='Buy'))

    def test_observation_isolation_and_lock(self):
        with TemporaryDirectory() as d:
            db=PortfolioStore(Path(d)/'books.db')
            db.save(ORIGINAL,None,{'unrelated':True})
            prev=Panel({n:f.iloc[:-3] for n,f in self.frames.items()})
            first=record(prev,self.cfg,db,local(prev.dates[-1])+pd.Timedelta(hours=19))
            self.assertFalse(first['curve'] or first['fills'])
            last=record(self.p,self.cfg,db,self.now)
            self.assertEqual(len(last['curve']),3)
            self.assertEqual(len(last['reviews']),2)
            self.assertIn('missed closes',last['events'][-1]['reason'])
            self.assertLess(last['curve'][-1]['passive_net'],last['curve'][-1]['passive'])
            self.assertEqual(last,record(self.p,self.cfg,db,self.now))
            self.assertEqual(db.read(KEY)[0],1)
            self.assertEqual(db.read(ORIGINAL),(0,{'unrelated':True}))
            json.dumps(last,allow_nan=False)
            with self.assertRaises(ValueError):
                advance(self.p,self.now.replace(hour=14),self.cfg)
            with self.assertRaises(ValueError):
                advance(self.p,self.now,Limits(capital=200000),last)
            last['reviews'][-1]['data_id']='revised'
            with self.assertRaises(ValueError):
                advance(self.p,self.now,self.cfg,last)

    def test_monitor_one_daily_record(self):
        with TemporaryDirectory() as d,patch('desk.v51_forward.ist_now',return_value=self.now),patch('desk.v51_forward.refresh',return_value=self.p) as fetch:
            db=PortfolioStore(Path(d)/'test.db')
            monitor=TrendMonitor(db)
            self.assertIn('recorded',monitor.tick(self.cfg))
            self.assertIn('Waiting',monitor.tick(self.cfg))
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(db.names(),[KEY])

    def test_trailing_quote_alerts(self):
        now=self.now.replace(hour=11)
        scan=dict(groups=[dict(key=k,rows=[row(s,now,100.,101.) for s in names]) for k,names in BASKETS.items()])
        s=initial(self.cfg)
        n=self.p.names[0]
        rows=Signals(self.p).scan(615)
        s['holdings'][n]={'stop':102}
        self.assertEqual(signals(s,scan,rows,now)[0][0]['Observation'],'Below stop')
        s['holdings'][n].update(stop=99)
        self.assertEqual(signals(s,scan,rows,now)[0][0]['Observation'],'Holding')
        s['holdings'][n]['exit_next']=True
        self.assertEqual(signals(s,scan,rows,now)[0][0]['Observation'],'Exit scheduled')
        self.assertEqual(signals(s,scan,rows,now,False)[0][0]['Observation'],'Snapshot only')

    @unittest.skipUnless(OUTPUT.exists(),'Study archive not installed')
    def test_locked_artifacts(self):
        d=json.loads(OUTPUT.read_text(encoding='utf8'))
        self.assertEqual(d['plan'],json.loads(PLAN.read_text(encoding='utf8')))
        self.assertEqual(d['plan']['protocol'],protocol())
        self.assertEqual(len(d['groups']),3)
        for g in d['groups'].values():
            self.assertEqual(len(g['variants']),5)
            self.assertEqual(len(g['blocks']),5)
            self.assertEqual(len(g['detail']['curve']),1260)
            for r in g['windows']:
                self.assertEqual(r['base']['passive'],r['trial']['passive'])

    def test_workflow(self):
        with TemporaryDirectory() as d:
            f=Path(d)/'ui.db'
            db=PortfolioStore(f)
            with (patch('dashboard.ui.Preferences',return_value=Preferences(f)),patch('desk.page.storage',return_value=db),
                  patch('desk.v51_ui.trend_worker',return_value=TrendMonitor(db)),
                  patch('desk.page.path',return_value=Path(__file__)),patch('desk.page.panel',return_value=self.p),
                  patch('desk.page.ist_now',return_value=self.now),patch('desk.v51_ui.ist_now',return_value=self.now),
                  patch('desk.v51_forward.ist_now',return_value=self.now)):
                a=AppTest.from_file(str(ROOT/'main.py'),default_timeout=25)
                a.session_state['page']='Decision desk'
                a.run()
                a.segmented_control(key='desk_view').set_value('V5.1').run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.get('plotly_chart')),1)
                a.toggle(key='v51_all').set_value(True).run()
                self.assertEqual(len(a.dataframe[0].value),32)
                for view in ('Results','Quotes','Forward book','Watchlist'):
                    a.segmented_control(key='v51_view').set_value(view).run()
                    self.assertFalse(a.exception,list(a.exception))
                    if view=='Results' and OUTPUT.exists():
                        self.assertEqual(len(a.dataframe[0].value),3)
                        self.assertEqual(len(a.dataframe[1].value),5)
                    if view=='Forward book':
                        next(b for b in a.button if b.label=='Start V5.1 book').click().run()
                        self.assertFalse(a.exception,list(a.exception))
                        self.assertEqual(db.names(),[KEY])
