import json
import unittest
from copy import copy,deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

from autonomous.store import PortfolioStore
from config import ROOT
from data.market import demo_data
from data.hybrid_quotes import row,local
from database.store import Preferences
from desk.engine import Limits,new,levels,decide,process,replay,summary
from desk.model import Panel,UNIVERSE
from desk.service import advance,commit,Monitor,KEY
from desk.feed import signals,BASKETS
from desk.holdout import NAMES,PLAN,REPORT,protocol
from desk.review import OUTPUT


class Decisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {s:demo_data(s,850) for s in UNIVERSE}
        cls.p = Panel(cls.frames)
        cls.cfg = Limits()
        cls.cost = cls.cfg.costs()
        cls.now = local('2025-12-31 19:00')

    def test_no_future_labels(self):
        data = deepcopy(self.frames)
        for frame in data.values():
            frame.iloc[601:] *= 2
        later = Panel(data)
        self.assertNotEqual(self.p.data_id,later.data_id)
        self.assertEqual(self.p.scan(600),later.scan(600))
        self.assertEqual(self.p.scores(600)[-1],599)

    def test_incomplete_panel(self):
        data = self.frames.copy()
        data[self.p.names[0]] = data[self.p.names[0]].drop(self.p.dates[-3])
        with self.assertRaises(ValueError):
            Panel(data)

    def test_research_isolation(self):
        self.assertTrue(set(NAMES).isdisjoint(UNIVERSE))
        trial = Panel(dict(zip(NAMES,self.frames.values())),NAMES)
        self.assertNotEqual(trial.rules_id,self.p.rules_id)
        self.assertEqual(set(r['symbol'] for r in trial.scan(600)),set(NAMES))
        with self.assertRaises(ValueError):
            advance(trial,self.now,self.cfg)

    @unittest.skipUnless(REPORT.exists(),'No saved independent study')
    def test_frozen_study(self):
        frozen = json.loads(PLAN.read_text(encoding='utf8'))
        report = json.loads(REPORT.read_text(encoding='utf8'))
        self.assertEqual(frozen['protocol'],protocol())
        self.assertEqual(report['plan'],frozen)
        self.assertEqual(report['rules_id'],protocol()['rules_id'])
        self.assertEqual([x['sessions'] for x in report['runs']],protocol()['windows'])

    def test_sizing_includes_cost_and_gap(self):
        r = dict(price=100.,atr=2.,symbol='test',sector='test')
        for regime,maximum in [('Trend',500),('Defensive',250)]:
            t = levels(r,1e5,1e5,2000,regime,self.cfg,self.cost)
            self.assertTrue(0<t['loss']<=maximum)
            self.assertGreater(t['gap'],t['loss'])
            self.assertLessEqual(t['basis'],15000)
            self.assertGreater(t['friction'],0)
        self.assertIsNone(levels(r,1e5,1e5,5,'Trend',self.cfg,self.cost))
        with self.assertRaises(ValueError):
            Limits(impact=float('nan'))

    def test_portfolio_limits_and_cost_screen(self):
        p = copy(self.p)
        def scan(i):
            return [dict(symbol=s,sector=sector,price=100.,atr=1.,forecast=.05 if k else .00001,
                         status='Eligible') for k,(s,sector) in enumerate(UNIVERSE.items())]
        p.scan = scan
        p.regime = lambda i:'Defensive'
        s = new(self.cfg)
        first = decide(p,600,s,self.cost,True)[0]
        self.assertIn('round-trip cost',first['reason'])
        plans = s['pending']
        self.assertTrue(0<len(plans)<=5)
        self.assertEqual(len(plans),len(set(q['sector'] for q in plans)))
        self.assertLessEqual(sum(q['basis'] for q in plans),40000)
        self.assertLessEqual(sum(q['loss'] for q in plans),2000)
        s['halted'] = True
        decide(p,600,s,self.cost,True)
        self.assertEqual(s['pending'],[])

    def order(self):
        p = copy(self.p)
        p.cache = {}
        p.regime = lambda i:'Defensive'
        p.o,p.h,p.l = p.o.copy(),p.h.copy(),p.l.copy()
        p.o[601,0],p.h[601,0],p.l[601,0] = 100.,115.,94.
        s = new(self.cfg)
        q = levels(dict(symbol=p.names[0],sector='Sample',price=100.,atr=2.),1e5,1e5,2000,'Defensive',self.cfg,self.cost)
        q['signal'] = str(p.dates[600].date())
        s['pending'] = [q]
        return p,s

    def test_next_open_stop_priority(self):
        p,s = self.order()
        process(p,601,s,self.cost)
        buy,sell = s['fills']
        self.assertGreater(buy['date'],buy['reason'])
        self.assertEqual(sell['reason'],'Stop')
        self.assertEqual(sell['price'],96)
        self.assertAlmostEqual(s['cash']-1e5,sell['pnl'])
        self.assertGreater(summary(s)['costs'],0)
        with self.assertRaises(ValueError):
            process(p,601,s,self.cost)

    def test_cancel_on_gap_stale_signal_and_halt(self):
        for reason in ['Open outside band','Unverified session','Risk halt','Opening risk or cash limit']:
            p,s = self.order()
            if reason.startswith('Open outside'):
                p.o[601,0] = 109.
            elif reason.startswith('Unverified'):
                s['pending'][0]['signal'] = str(p.dates[599].date())
            elif reason.startswith('Risk'):
                s['peak'] = 120000
            else:
                s['pending'][0]['loss'] = 251.
            process(p,601,s,self.cost)
            self.assertEqual(s['events'][0]['reason'],reason)
            self.assertFalse(s['fills'] or s['pending'])

    def test_historical_liquidation(self):
        s = replay(self.p,self.cfg,80)
        self.assertFalse(s['holdings'] or s['pending'])
        self.assertAlmostEqual(s['cash']-1e5,summary(s)['realized'])
        self.assertEqual(len(s['curve']),80)

    def test_frozen_observations(self):
        with self.assertRaises(ValueError):
            advance(self.p,self.now.replace(hour=15),self.cfg)
        with TemporaryDirectory() as d:
            db = PortfolioStore(Path(d)/'test.db')
            first = Panel({n:f.iloc[:-3] for n,f in self.frames.items()})
            original = commit(first,self.cfg,db,local(first.dates[-1])+pd.Timedelta(hours=19))
            self.assertFalse(original['fills'] or original['curve'])
            state = commit(self.p,self.cfg,db,self.now)
            self.assertEqual(len(state['reviews']),2)
            self.assertEqual(len(state['curve']),3)
            self.assertIn('missed reviews',state['events'][-1]['reason'])
            self.assertLess(state['curve'][-1]['passive_net'],state['curve'][-1]['passive'])
            self.assertEqual(commit(self.p,self.cfg,db,self.now),state)
            self.assertEqual(db.read(KEY)[0],1)
            json.dumps(state,allow_nan=False)
            with self.assertRaises(ValueError):
                advance(self.p,self.now,Limits(capital=150000.),state)
            state['rules_id'] = 'changed'
            with self.assertRaises(ValueError):
                advance(self.p,self.now,self.cfg,state)

    def test_worker_idempotent(self):
        with TemporaryDirectory() as d, patch('desk.service.ist_now',return_value=self.now),patch('desk.service.refresh',return_value=self.p) as get:
            worker = Monitor(PortfolioStore(Path(d)/'paper.db'))
            self.assertIn('Recorded',worker.tick(self.cfg))
            self.assertIn('Waiting',worker.tick(self.cfg))
            self.assertEqual(get.call_count,1)

    def test_feed_gates(self):
        now = self.now.replace(hour=11)
        scan = dict(groups=[dict(key=k,rows=[row(s,now,100.,101.) for s in names]) for k,names in BASKETS.items()])
        p,s = self.order()
        args = (s,scan,p.scan(600))
        marks,live = signals(*args,now)
        self.assertTrue(live)
        self.assertEqual(marks[0]['Observation'],'Open in band')
        for stamp in (self.now,now+pd.Timedelta(minutes=16),now-pd.Timedelta(minutes=1)):
            self.assertFalse(signals(*args,stamp)[1])
        self.assertFalse(signals(*args,now,False)[1])
        scan['groups'].pop()
        self.assertFalse(signals(*args,now)[1])

    def test_workspace(self):
        with TemporaryDirectory() as d:
            f = Path(d)/'app.db'
            db = PortfolioStore(f)
            with (patch('dashboard.ui.Preferences',return_value=Preferences(f)),patch('desk.service.storage',return_value=db),
                  patch('desk.page.storage',return_value=db),patch('desk.page.worker',return_value=Monitor(db)),
                  patch('desk.page.path',return_value=Path(__file__)),patch('desk.page.panel',return_value=self.p) as panels,
                  patch('desk.page.ist_now',return_value=self.now),patch('desk.service.ist_now',return_value=self.now)):
                a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=25)
                a.session_state['page']='Decision desk'
                a.run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(panels.call_args.args[-1],self.p.rules_id)
                self.assertEqual(len(a.get('plotly_chart')),1)
                a.selectbox(key='desk_filter').select('All stocks').run()
                decision_table = next(t.value for t in a.dataframe if 'Decision' in t.value.columns)
                self.assertEqual(len(decision_table),32)
                checks = next(t.value for t in a.dataframe if 'Stocks failing' in t.value.columns)
                self.assertEqual(len(checks),7)
                for section in ['Market pulse','Limits','Evidence','Paper account','Today']:
                    a.segmented_control(key='desk_view').set_value(section).run()
                    self.assertFalse(a.exception,list(a.exception))
                    self.assertFalse(a.error,list(a.error))
                    if section=='Evidence' and REPORT.exists():
                        a.segmented_control(key='v5_universe').set_value('Separate 32 stocks').run()
                        self.assertFalse(a.exception,list(a.exception))
                        self.assertEqual(len(a.dataframe[0].value),3)
                        self.assertIn('Passive DD %',a.dataframe[0].value.columns)
                    if section=='Evidence' and OUTPUT.exists():
                        a.segmented_control(key='v5_universe').set_value('Strategy review').run()
                        self.assertFalse(a.exception,list(a.exception))
                        self.assertEqual(len(a.get('plotly_chart')),1)
                        self.assertEqual(len(a.dataframe[1].value),5)
                        a.selectbox(key='review_stocks').select('Original 32').run()
                        a.selectbox(key='review_period').set_value(252).run()
                        self.assertFalse(a.exception,list(a.exception))
                        self.assertEqual(a.dataframe[0].value.iloc[0]['Trades'],1)
                    if section=='Paper account':
                        next(b for b in a.button if b.label=='Start paper book').click().run()
                        self.assertFalse(a.exception,list(a.exception))
                        self.assertEqual(db.read(KEY)[0],0)
