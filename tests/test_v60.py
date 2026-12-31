import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from autonomous.store import PortfolioStore
from config import ROOT
from database.store import Preferences
from desk.v60 import ETF, PANELS, GROUPS, CHECKS, advance, verify
from desk.v60_feed import KEY, ShadowMonitor, remember, review, reference
from desk.v56 import Market
from desk.v59 import Trial, SETTINGS, CAPITAL


class ShadowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = {p:[f'{j}S{i}.NS' for i in range(12)] for j,p in enumerate(PANELS)}
        dates = pd.bdate_range('2025-01-01',periods=506)
        cls.dates = dates
        cls.facts = {}
        cls.frames = {}
        rng = np.random.default_rng(266)
        for j,s in enumerate([ETF]+sum(cls.meta.values(),[])):
            c = 105*np.exp(np.cumsum(rng.normal(.0002,.01,len(dates))))
            cls.frames[s] = pd.DataFrame(dict(Open=c*1.001,Close=c,Low=c*.97,
                High=c*1.03,Volume=1_000_000.),index=dates)
            cls.facts[s] = dict(rows=[dict(available='2025-06-01',end='2024-06-01',
                profit=j,cashflow=1+j,assets=50,basis='test',source='test')])
        cls.first = advance(cls.sample(0),cls.meta,cls.facts,cls.stamp(0))

    @classmethod
    def sample(cls,n):
        return {s:f.iloc[:253+n].copy() for s,f in cls.frames.items()}

    @classmethod
    def stamp(cls,n):
        return cls.dates[252+n].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=18)

    def move(self,n,old=None):
        return advance(self.sample(n),self.meta,self.facts,self.stamp(n),old or self.first)

    def test_no_backdated_fill(self):
        verify(self.first)
        self.assertEqual(self.first['sessions'],0)
        self.assertIs(self.move(0),self.first)
        for p in self.first['panels'].values():
            self.assertEqual(p['fills'],[])
            self.assertEqual(sum(x>0 for x in p['books']['Selected']['pending']),6)
        one = self.move(1)
        for p in one['panels'].values():
            for f in p['fills']:
                self.assertEqual(f['day'],one['last'])
                self.assertEqual(f['price'],self.frames[f['symbol']].Open.iloc[253])
                self.assertGreater(f['fees'],0)
            for x in p['curve'][0]['values'].values():
                self.assertAlmostEqual(x['net'],x['gross']-x['exit'])
                self.assertAlmostEqual(x['dd'],max(0,1-x['net']/CAPITAL))
        verify(self.first)

    def test_full_year_parity_and_checkpoints(self):
        day21 = self.move(21)
        full = self.move(252,day21)
        self.assertEqual(full['late'],250)
        self.assertIs(self.move(253,full),full)
        for key,p in full['panels'].items():
            self.assertEqual([c['session'] for c in p['checkpoints']],list(CHECKS))
            self.assertEqual(p['checkpoints'][0],day21['panels'][key]['checkpoints'][0])
            self.assertTrue(all(not any(b['pending']) and not any(b['qty']) for b in p['books'].values()))
            m = Market({s:f for s,f in self.sample(252).items() if s in [ETF,*self.meta[key]]},'IN')
            expected,curves = Trial(m,self.meta[key],self.facts).run(253,505,SETTINGS[0])
            for name,base in zip(GROUPS,['V59','ETF','Blend']):
                final = p['curve'][-1]['values'][name]
                self.assertAlmostEqual(expected[base]['net'],final['ret'])
                self.assertAlmostEqual(expected[base]['fees'],final['fees'])
                self.assertEqual(expected[base]['fills'],sum(f['book'] in GROUPS[name] for f in p['fills']))
                np.testing.assert_allclose([r['values'][name]['gross']/CAPITAL-1 for r in p['curve']],
                                           curves[base],atol=1e-8)

    def test_no_lookahead_on_missed_reviews(self):
        a = self.move(1)
        b = self.move(6)
        c = self.move(6,a)
        for k in PANELS:
            self.assertEqual(b['panels'][k]['books'],c['panels'][k]['books'])
            self.assertEqual(b['panels'][k]['curve'][0]['values'],a['panels'][k]['curve'][0]['values'])
            self.assertTrue(all(not any(v['pending']) for v in b['panels'][k]['books'].values()))

    def test_failed_checks_are_atomic(self):
        for reason in ('missing','stale','revision','gap','zero','negative','future'):
            d = self.sample(2)
            if reason=='missing':
                del d[ETF]
            elif reason=='stale':
                d[ETF] = d[ETF].iloc[:-1]
            elif reason=='revision':
                d[ETF].iloc[-3,:4] *= 1.5
            elif reason=='gap':
                d[ETF] = d[ETF].drop(d[ETF].index[-2])
            elif reason=='zero':
                d[ETF].loc[self.dates[253],'Volume'] = 0
            elif reason=='negative':
                d[ETF].loc[self.dates[253],'Low'] = -2
            else:
                d = self.sample(3)
            with self.subTest(reason=reason),self.assertRaises(ValueError):
                advance(d,self.meta,self.facts,self.stamp(2),self.first)
        with self.assertRaises(ValueError):
            advance(self.sample(1),self.meta,self.facts,self.stamp(1)-pd.Timedelta(hours=2),self.first)
        with self.assertRaises(ValueError):
            advance(self.sample(0),self.meta,{},self.stamp(0))
        verify(self.first)

    def test_tamper_and_adjustment(self):
        a = self.move(6)
        d = self.sample(7)
        d[ETF].iloc[-2,:4] *= .99
        r = advance(d,self.meta,self.facts,self.stamp(7),a)
        self.assertEqual(r['adjustments'][0]['symbol'],ETF)
        for k in PANELS:
            b = r['panels'][k]['books']['ETF']
            old = a['panels'][k]['curve'][-1]['values']['Buy and hold']['gross']
            self.assertAlmostEqual(b['cash']+b['qty'][0]*d[ETF].Close.iloc[-2],old)
        r['sessions'] = 13
        with self.assertRaises(ValueError):
            verify(r)

    def test_reference_only_restores_signal(self):
        etf = self.sample(2)[ETF].drop(self.dates[[252,253]])
        saved,_ = reference(etf,self.stamp(2),self.first)
        self.assertIn(self.dates[252],saved.index)
        self.assertNotIn(self.dates[253],saved.index)

    def test_unavailable_exit_is_inconclusive(self):
        data = self.sample(21)
        data[ETF].loc[self.dates[253]:,'Volume'] = 15
        state = advance(data,self.meta,self.facts,self.stamp(21),self.first)
        for p in state['panels'].values():
            self.assertEqual(p['checkpoints'][0]['verdict'],'Inconclusive')
            self.assertFalse(p['curve'][-1]['values']['Buy and hold']['valid'])

    def test_weekend_does_not_fetch_or_fill(self):
        with TemporaryDirectory() as tmp:
            db = PortfolioStore(Path(tmp)/'trial.db')
            db.save(KEY,None,self.first)
            remember(db,True)
            w = ShadowMonitor(db)
            sunday = pd.Timestamp('2026-01-04 18:00',tz='Asia/Kolkata')
            with (patch('desk.v60_feed.ist_now',return_value=sunday),
                  patch('desk.v60_feed.historical_many') as download):
                self.assertIn('Waiting',w.tick(None))
                download.assert_not_called()
                self.assertEqual(db.read(KEY),(0,self.first))

    def test_storage_restart_pause_and_idempotence(self):
        with TemporaryDirectory() as tmp:
            db = PortfolioStore(Path(tmp)/'paper.db')
            db.save('v52-core',None,dict(test=True))
            w = ShadowMonitor(db)
            with (patch('desk.v60_feed.inputs',return_value=(self.meta,self.facts)),
                  patch('desk.v60_feed.ist_now',return_value=self.stamp(0)),
                  patch('desk.v60_feed.historical_many',return_value=(self.sample(0),{})) as download):
                remember(db,True)
                w.tick(None)
                w.tick(None)
                review(db)
                self.assertEqual(download.call_count,1)
                self.assertEqual(db.read(KEY),(0,self.first))
                w.toggle(False)
                self.assertEqual(ShadowMonitor(db).tick(None),'Paused')
            self.assertEqual(db.read('v52-core'),(0,dict(test=True)))

    def test_dashboard_both_panels(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.db'
            db = PortfolioStore(path)
            db.save(KEY,None,self.first)
            w = ShadowMonitor(db)
            with (patch('dashboard.ui.Preferences',return_value=Preferences(path)),
                  patch('desk.v52_ui.worker',return_value=w),
                  patch('desk.v60_view.worker',return_value=w)):
                a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30)
                a.query_params['shadow']='1'
                a.run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.dataframe[0].value),4)
                db.save(KEY,0,self.move(21))
                a.radio(key='v60_panel').set_value(PANELS[1]).run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.dataframe[0].value),3)
                self.assertEqual(len(a.get('plotly_chart')),1)
