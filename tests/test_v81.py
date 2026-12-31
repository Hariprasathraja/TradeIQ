import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import v81 as e, v81_feed as feed, v81_monitor as m
from desk import v80 as old


def fixture():
    x = np.arange(453)
    dates = pd.bdate_range(end='2025-12-31',periods=len(x))
    data = {}
    for j,s in enumerate(e.ASSETS):
        c = 100+5*np.sin(x/17)
        if not j:
            c = np.interp(x,[0,200,238,253,286,343,358,390,451],
                              [100,126,82,83,128,196,136,141,218])
        o = c*(1+.01*np.sin(x))
        data[s] = pd.DataFrame({'Open':o,'Close':c,'Adj Close':c,'Volume':80000},index=dates)
    panel = old.Panel(data,'IN')
    panel.eq.bounds = lambda first,last:(201,453)
    rows = [[[p[i-1],o[i],max(p[i],o[i]),min(p[i],o[i]),p[i],80000.]
             for p,o in [(market.close.tolist(),market.open.tolist()) for market in panel.markets]]
             for i in x]
    return panel,rows


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel,cls.bars = fixture()
        cls.path = []
        for i in range(200,453):
            cls.path.append(e.step(cls.bars[:i],cls.path[-1] if cls.path else None,
                                   i-200,cls.panel.dates[i],cls.bars[i]))

    def test_same_as_frozen_engine(self):
        for mode in e.MODES:
            for name in e.BOOKS:
                with self.subTest(mode=mode,book=name):
                    expected = self.panel.run(name,2025,2025,mode,True)
                    books = [r[mode][name] for r in self.path]
                    last = books[-1]
                    self.assertEqual(last['held'],[0,0])
                    self.assertEqual(last['valid'],expected['valid'])
                    self.assertEqual(last['count'],expected['trades'])
                    for field in ('net','dd','fees'):
                        self.assertAlmostEqual(last[field],expected[field])
                    fills = [f for b in books for f in b['fills']]
                    self.assertEqual(fills,[{k:f[k] for k in fills[0]} for f in expected['fills']])
                    np.testing.assert_allclose([v['net'] for v in books[1:]],
                        [p[1]/e.CAPITAL-1 for p in expected['curve']],rtol=0,atol=1e-12)
                    if name==old.SLOW:
                        self.assertIn('Protect',[f['action'] for f in fills])

    def test_signal_precedes_fill(self):
        for book in self.path[0]['Base'].values():
            self.assertEqual(book['net'],0.)
            self.assertFalse(book['fills'])
            self.assertTrue(any(book['pending']))
        for row in self.path:
            for b in row['Base'].values():
                self.assertGreaterEqual(b['cash'],0)
                self.assertGreaterEqual(min(b['held']),0)
                for f in b['fills']:
                    self.assertLess(f['signal'],f['day'])
                    self.assertLessEqual(abs(f['units']),800)

    def test_wrong_anchor_and_bad_price(self):
        for col in (0,1,4,5):
            bars = [r[:] for r in self.bars[201]]
            bars[1][col] = 99 if col==0 else float('nan')
            with self.assertRaises(ValueError):
                e.step(self.bars[:201],self.path[0],1,'2026-12-30',bars)

    def test_both_costs_and_all_controls_required(self):
        values = {mode:{b:dict(valid=True,net=.12 if b==old.SLOW else .10,
                    dd=.03 if b==old.SLOW else .06) for b in e.BOOKS} for mode in e.MODES}
        rows = [dict(late=False,values=values) for i in range(22)]
        self.assertEqual(e.decision(rows,63),'Pending')
        self.assertEqual(e.decision(rows,21),'Criteria met')
        values['Double costs'][old.MIX]['dd'] = .03
        self.assertEqual(e.decision(rows,21),'Criteria missed')
        values['Base'][old.HOLD]['valid'] = False
        self.assertEqual(e.decision(rows,21),'Invalid fills')
        rows[0]['late'] = True
        self.assertEqual(e.decision(rows,21),'Late data')


class Forward(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.now = pd.Timestamp(m.DAYS[0]+' 17:30',tz='Asia/Kolkata')

    def bars(self):
        return [[p,p,p,p,p,500000] for p in (288.94,102.11)]

    def test_inputs(self):
        plan,pin = m.locked()
        self.assertEqual(plan['warmup'],feed.warmup())
        self.assertEqual(len(m.DAYS),253)
        self.assertEqual(m.DAYS[21],'2027-01-28')
        self.assertNotIn('2027-01-26',m.DAYS)
        self.assertEqual(m.DAYS[1],'2026-12-30')
        self.assertFalse(m.eligible(self.now-pd.Timedelta(hours=1)))
        self.assertFalse(m.eligible(pd.Timestamp('2027-01-26 18:00',tz='Asia/Kolkata')))

    def test_exchange_coverage(self):
        day = pd.Timestamp('2026-12-28')
        raw,_ = feed.v.inputs(day)
        self.assertEqual(feed.verify(raw,day)[0][4],288.94)
        with self.assertRaises(ValueError):
            feed.verify(raw,day+pd.Timedelta(days=1))
        raw['delivery'] = feed.v.inputs(pd.Timestamp('2026-12-24'))[0]['delivery']
        with self.assertRaises(ValueError):
            feed.verify(raw,day)

    def test_closed_or_disabled(self):
        with patch.object(m,'ist_now',return_value=self.now-pd.Timedelta(hours=2)), \
                patch.object(feed,'fetch') as get:
            m.collect(lambda:True,self.folder)
            m.collect(lambda:False,self.folder)
            get.assert_not_called()
        with patch.object(m.v70_monitor,'enabled',return_value=False):
            self.assertIn('Paused',m.Watch().tick(None))

    def test_record_once_and_replay(self):
        with patch.object(m,'ist_now',return_value=self.now), \
                patch.object(feed,'fetch',return_value=(self.bars(),{})) as get:
            for i in range(2):
                m.collect(lambda:True,self.folder)
            self.assertEqual(get.call_count,1)
            row, = m.read(self.folder,replay=True)
            self.assertFalse(row['late'])
            self.assertEqual(row['values']['Base'][old.SLOW]['count'],0)
            path, = self.folder.glob('close-*.json')
            row['bars'][0][4] += 1
            path.write_text(json.dumps(row))
            with self.assertRaises(ValueError):
                m.read(self.folder)

    def test_late_and_missing(self):
        with patch.object(m,'ist_now',return_value=self.now+pd.Timedelta(days=1)), \
                patch.object(feed,'fetch',return_value=(self.bars(),{})):
            m.collect(lambda:True,self.folder)
            rows = m.read(self.folder,replay=True)
            self.assertEqual([r['late'] for r in rows],[True,False])
            self.assertTrue(rows[1]['values']['Base'][old.SLOW]['fills'])
            (self.folder/'close-2026-12-29.json').unlink()
            with self.assertRaises(ValueError):
                m.read(self.folder)

    def test_pause_during_fetch(self):
        states = iter((True,True,False))
        with patch.object(m,'ist_now',return_value=self.now), \
                patch.object(feed,'fetch',return_value=(self.bars(),{})):
            m.collect(lambda:next(states),self.folder)
            self.assertEqual(m.read(self.folder),[])

    def test_dashboard(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'), \
             patch('requests.get',side_effect=AssertionError('network')):
            app = AppTest.from_file(str(m.BASE/'main.py'),default_timeout=35)
            app.query_params['study']='v81'
            app.run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertFalse(app.error,list(app.error))
            self.assertEqual(app.radio(key='desk_study').value,'V8.1 forward comparison')
            with patch.object(m,'ist_now',return_value=self.now+pd.Timedelta(days=1)), \
                    patch.object(feed,'fetch',return_value=(self.bars(),{})):
                m.collect(lambda:True,self.folder)
            with patch.object(m,'read',return_value=m.read(self.folder)):
                app.run()
                app.radio(key='v81_costs').set_value('Double costs').run()
                self.assertFalse(app.exception,list(app.exception))
                self.assertEqual(len(app.get('plotly_chart')),1)
