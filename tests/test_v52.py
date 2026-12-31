import unittest,json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from copy import deepcopy
import pandas as pd
from streamlit.testing.v1 import AppTest
from config import ROOT
from database.store import Preferences
from autonomous.store import PortfolioStore
from data.market import demo_data
from data.hybrid_quotes import local
from desk.model import UNIVERSE
from desk.v52_data import paired,common
from desk.v52_study import PLAN,REPORT,protocol
from desk.v52_forward import advance,record,KEY,CoreMonitor
from desk.v52 import ETF,create,review,regime,rebalance,costs,process_day,simulate,metrics,Limits


class PortfolioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data={s:demo_data(s,815) for s in [*UNIVERSE,ETF]}
        cls.m=paired(cls.data)
        cls.cfg=Limits()
        cls.now=local('2025-12-31 19:05')

    def test_trend_band_retains_position(self):
        self.assertEqual(regime(.99,None),'Reduced')
        self.assertEqual(regime(1.,None),'Full')
        self.assertEqual(regime(.98,'Full'),'Full')
        self.assertEqual(regime(1.01,'Reduced'),'Reduced')
        self.assertEqual(regime(.96,'Full'),'Reduced')
        self.assertEqual(regime(1.04,'Reduced'),'Full')

    def test_missing_and_zero_data(self):
        frames=deepcopy(self.data)
        frames[ETF].iloc[-2,frames[ETF].columns.get_loc('Volume')]=0
        dates,missing=common(frames)
        self.assertEqual(len(missing),1)
        with self.assertRaises(ValueError):
            paired(frames)
        frames.pop(ETF)
        with self.assertRaises(ValueError):
            paired(frames)

    def test_equal_cash_and_etf_costs(self):
        with self.assertRaises(ValueError):
            create(Limits(capital=40000.))
        s=create()
        stock,fund=costs(s)
        self.assertEqual(fund.bill(100000)['stt'],0)
        self.assertAlmostEqual(fund.bill(100000,True)['stt'],stock.bill(100000,True)['stt']*.01)
        self.assertEqual(s['core']['cash']+s['sat']['cash'],100000)
        f=s['core']
        rebalance(f,100.,1.,'Full',fund,'2020-01-01')
        self.assertTrue(0<=f['cash']<101.)
        rebalance(f,100.,.5,'Reduced',fund,'2020-01-02')
        self.assertTrue(395<=f['units']<=400)
        rebalance(f,100.,0.,'Halted',fund,'2020-01-03')
        self.assertEqual(f['units'],0)
        self.assertAlmostEqual(f['cash'],80000-sum(x['costs'] for x in f['fills']))

    def test_no_future_orders(self):
        data=deepcopy(self.data)
        for f in data.values():
            f.iloc[611:]*=2
        later=paired(data)
        s,t=create(),create()
        review(self.m,610,s)
        review(later,610,t)
        self.assertEqual(s,t)
        self.assertEqual(s['core']['fills'],[])
        process_day(self.m,611,s)
        self.assertEqual(s['core']['fills'][0]['price'],self.m.op[611])
        with self.assertRaises(ValueError):
            process_day(self.m,611,s)

    def test_halt_is_latched_and_forces_exit(self):
        s=create()
        review(self.m,600,s)
        s['peak']=200000.
        process_day(self.m,601,s)
        self.assertTrue(s['halted'])
        review(self.m,601,s)
        self.assertFalse(s['sat']['pending'])
        process_day(self.m,602,s)
        self.assertEqual(s['core']['units'],0)
        self.assertEqual(s['core']['fills'][-1]['reason'],'Halted')
        self.assertEqual(review(self.m,602,s),'Halted')

    def test_accounting_reconciles(self):
        for k in [1,2]:
            s=simulate(self.m,560,815,multiple=k)
            out=metrics(s)
            self.assertFalse(s['sat']['holdings'] or s['sat']['pending'])
            self.assertEqual(s['core']['units'],0)
            self.assertEqual(s['etf']['units'],0)
            self.assertAlmostEqual(out['ai_pp'],(s['sat']['cash']-20000)/1000)
            self.assertAlmostEqual(s['curve'][-1]['total'],s['sat']['cash']+s['core']['cash'])
            self.assertGreater(out['costs'],0)

    def test_forward_lock_and_missed_days(self):
        earlier=paired({k:v.iloc[:-3] for k,v in self.data.items()})
        with TemporaryDirectory() as tmp:
            db=PortfolioStore(Path(tmp)/'paper.db')
            first=record(earlier,self.cfg,db,local(earlier.p.dates[-1])+pd.Timedelta(hours=19))
            self.assertFalse(first['curve'] or first['core']['fills'])
            s=record(self.m,self.cfg,db,self.now)
            self.assertEqual(len(s['observations']),2)
            self.assertEqual(len(s['curve']),3)
            self.assertEqual(s,record(self.m,self.cfg,db,self.now))
            self.assertEqual(db.read(KEY)[0],1)
            self.assertEqual(db.names(),[KEY])
            self.assertIn('missed reviews',s['events'][0]['reason'])
            self.assertLess(s['observations'][-1]['liquidation']['passive'],s['curve'][-1]['passive'])
            json.dumps(s,allow_nan=False)
            with self.assertRaises(ValueError):
                advance(self.m,self.cfg,self.now.replace(hour=14))
            with self.assertRaises(ValueError):
                advance(self.m,Limits(capital=120000),self.now,s)
            s['observations'][-1]['data']='changed'
            with self.assertRaises(ValueError):
                advance(self.m,self.cfg,self.now,s)

    def test_auto_only_once(self):
        with TemporaryDirectory() as tmp,patch('desk.v52_forward.ist_now',return_value=self.now),patch('desk.v52_forward.refresh',return_value=self.m) as fetch:
            db=PortfolioStore(Path(tmp)/'auto.db')
            w=CoreMonitor(db)
            self.assertIn('Recorded',w.tick(self.cfg))
            self.assertIn('Waiting',w.tick(self.cfg))
            self.assertEqual(fetch.call_count,1)

    @unittest.skipUnless(REPORT.exists(),'Archived price study unavailable')
    def test_protocol(self):
        data=json.loads(REPORT.read_text(encoding='utf8'))
        self.assertEqual(data['plan'],json.loads(PLAN.read_text(encoding='utf8')))
        self.assertEqual(data['plan']['protocol'],protocol())
        self.assertEqual(len(data['groups']),4)
        self.assertEqual(len({g['windows'][4]['passive'] for g in data['groups'].values()}),1)
        for g in data['groups'].values():
            self.assertEqual(len(g['blocks']),5)
            self.assertEqual(len(g['windows']),6)
            self.assertEqual(len(g['detail']['curve']),1260)

    def test_portfolio_home(self):
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'ui.db'
            db=PortfolioStore(file)
            with (patch('dashboard.ui.Preferences',return_value=Preferences(file)),
                  patch('desk.v52_ui.worker',return_value=CoreMonitor(db)),
                  patch('desk.v52_ui.storage',return_value=db),
                  patch('desk.v52_ui.PRICES',Path(__file__)),
                  patch('desk.v52_ui.market_cache',return_value=self.m),
                  patch('desk.v52_ui.ist_now',return_value=self.now),
                  patch('desk.v52_forward.ist_now',return_value=self.now)):
                a=AppTest.from_file(str(ROOT/'main.py'),default_timeout=25).run()
                self.assertFalse(a.exception,list(a.exception))
                self.assertEqual(len(a.get('plotly_chart')),1)
                for name in ['Results','Settings','Paper account','Validation','Overview']:
                    a.segmented_control(key='v52_view').set_value(name).run()
                    self.assertFalse(a.exception,list(a.exception))
                    if name=='Results' and REPORT.exists():
                        self.assertEqual(len(a.dataframe[0].value),4)
                        a.radio(key='core_factor').set_value(2).run()
                        self.assertFalse(a.exception,list(a.exception))
                    if name=='Paper account':
                        next(b for b in a.button if b.label=='Start paper account').click().run()
                        self.assertFalse(a.exception,list(a.exception))
                        self.assertEqual(db.names(),[KEY])
                    if name=='Validation':
                        self.assertIn('No fills',a.info[0].value)
                        self.assertEqual(len(a.get('download_button')),1)
