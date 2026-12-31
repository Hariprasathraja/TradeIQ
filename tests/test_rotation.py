import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from autonomous.engine import new_state
from autonomous.rotation import advance_rotation
from autonomous.worker import Worker
from autonomous.store import PortfolioStore
from backtesting.rotation import Costs, exposure_risk, simulate_portfolio, size, step
from data.market import demo_data
from database.ledger import charge_audit
from intelligence.lab import robust_score
from intelligence.portfolio import validate, evaluate_period
from risk.manager import Settings
from strategies.rotation import Panel, MOMENTUM, DEFENSIVE, shortlist


class RotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {s:demo_data(s,800) for s in ('A.NS','B.NS','C.NS','D.NS','E.NS','F.NS')}
        cls.panel = Panel(cls.frames)
        cls.cfg = Settings()
        cls.costs = Costs.for_settings(cls.cfg)
        cls.i = next(i for i in range(300,500) if cls.panel.review[i])

    def state(self):
        return new_state(self.cfg,self.panel.symbols,MOMENTUM,4)

    def mutable_fixture(self):
        panel = Panel(self.frames)
        for field in ('open','low','close','atr','broken','above','r6','r12','turnover'):
            setattr(panel,field,getattr(panel,field).copy())
        return panel

    def test_panel_rejects_calendar_holes_and_bad_candles(self):
        data = dict(self.frames)
        data['C.NS'] = data['C.NS'].drop(data['C.NS'].index[400])
        with self.assertRaisesRegex(ValueError,'calendar'):
            Panel(data)
        data['C.NS'] = self.frames['C.NS'].assign(Volume=-1)
        with self.assertRaisesRegex(ValueError,'invalid'):
            Panel(data)

    def test_ranking_and_earlier_trades_ignore_the_future(self):
        at = 595
        data = {s:f.copy() for s,f in self.frames.items()}
        for frame in data.values():
            frame.loc[frame.index[at+1:],['Open','High','Low','Close']] *= 1.5
        changed = Panel(data)
        for rule in (MOMENTUM,DEFENSIVE):
            self.assertEqual(self.panel.ranking(at,rule),changed.ranking(at,rule))
            self.assertEqual(simulate_portfolio(self.panel,self.cfg,rule,260,at+1),
                             simulate_portfolio(changed,self.cfg,rule,260,at+1))

    def test_budget_accounting_and_downsize_only(self):
        cfg = Settings(risk_fraction=.02,max_allocation=.5)
        first = size(cfg,self.costs,100000,100000,0,100,2)
        self.assertLessEqual(first['initial_risk'],2000)
        self.assertAlmostEqual(first['initial_risk'],exposure_risk({'A':first},self.costs))
        self.assertIsNone(size(cfg,self.costs,100000,90000,1999,100,2))
        self.assertEqual(size(cfg,self.costs,100000,90000,0,100,2,limit=3)['qty'],3)
        self.assertIsNone(size(cfg,self.costs,100000,100000,0,10,4))

    def test_journal_charge_audit_excludes_slippage(self):
        rows = [dict(side='Buy',price=10000,qty=100,charges=1600),
                dict(side='Sell',price=10000,qty=50,charges=0)]
        buy,sell = charge_audit(rows,self.costs)
        self.assertEqual(buy['difference'],1.)
        self.assertEqual(buy['bps'],16.)
        self.assertEqual(sell['modeled'],22.5)
        self.assertEqual(sell['zero_rows'],1)

    def test_gaps_cannot_be_filled_and_stops_use_old_level(self):
        i = self.i
        panel = self.mutable_fixture()
        sym = panel.symbols[0]
        state = self.state()
        state['pending'][sym] = dict(close=100,atr=2,qty=10,observed=str(panel.dates[i-1].date()))
        panel.open[i,0] = 103
        step(state,panel,i,self.cfg,self.costs,observe=False)
        self.assertFalse(state['trades'] or state['positions'])
        state['pending'][sym] = dict(close=100,atr=2,qty=10,observed=str(panel.dates[i].date()))
        panel.open[i+1,0],panel.low[i+1,0],panel.close[i+1,0],panel.atr[i+1,0] = 100,96,110,2
        panel.broken[i+1,0] = False
        step(state,panel,i+1,self.cfg,self.costs,observe=False)
        self.assertEqual(state['positions'][sym]['stop'],102)
        self.assertFalse(state['trades'])
        panel.open[i+2,0] = 98
        step(state,panel,i+2,self.cfg,self.costs,observe=False)
        self.assertEqual(state['trades'][0]['reason'],'gap stop')
        self.assertAlmostEqual(state['trades'][0]['exit'],98*(1-self.costs.slip))

    def test_trade_totals_reconcile_to_liquidated_equity(self):
        state = simulate_portfolio(self.panel,self.cfg,MOMENTUM,252,800)
        self.assertTrue(state['trades'])
        self.assertFalse(state['positions'] or state['pending'])
        self.assertAlmostEqual(state['cash'],state['equity'])
        self.assertAlmostEqual(state['cash']-self.cfg.capital,sum(t['pnl'] for t in state['trades']))
        self.assertTrue(all(t['entry_date']>t['signal_date'] and t['costs']>0 for t in state['trades']))
        self.assertTrue(all(r['exposure_pct']<=100 for r in state['curve']))
        json.dumps(state,allow_nan=False)

    def test_failed_breadth_and_correlation_block_setups(self):
        panel = self.mutable_fixture()
        i = self.i
        panel.breadth[i]=0
        self.assertTrue(all(r['signal']=='WAIT' for r in shortlist(panel,i,MOMENTUM,4,{},{})))
        panel.breadth[i]=1
        panel.above[i]=True
        panel.r6[i]=panel.r12[i]=.1
        panel.broken[i]=False
        panel.turnover[i]=20_000_000
        with patch.object(panel,'correlation',return_value=.95):
            rows=shortlist(panel,i,MOMENTUM,4,{},{})
            self.assertEqual(sum(r['signal']=='PAPER SETUP' for r in rows),1)
            self.assertIn('correlation',rows[1]['bear_case'][0])

    def test_insufficient_data_and_cost_stress_scoring(self):
        with self.assertRaises(ValueError):
            validate(self.panel,self.cfg,MOMENTUM)
        row = dict(closed_trades=10,profit_factor=2,return_pct=5,max_drawdown_pct=1,open_position=False)
        self.assertIsNone(robust_score(row,dict(row,return_pct=-1),3))
        self.assertLess(robust_score(row,dict(row,max_drawdown_pct=5),3),robust_score(row,row,3))
        plain = evaluate_period(self.panel,self.cfg,DEFENSIVE,300,750,detail=True)
        self.assertEqual(len(plain['curve']),450)
        self.assertAlmostEqual(plain['net_pct'],100*(plain['curve'][-1]['portfolio']/self.cfg.capital-1))

    def test_forward_same_day_idempotence_and_revision(self):
        data = {s:f.iloc[:self.i+1] for s,f in self.frames.items()}
        stamp = self.panel.dates[self.i].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=18)
        first = advance_rotation(self.state(),data,stamp)
        self.assertFalse(first['positions'] or first['trades'])
        self.assertEqual(first,advance_rotation(first,data,stamp))
        data['C.NS'] = data['C.NS'].copy()
        data['C.NS'].iloc[-1,4]+=100000
        with self.assertRaisesRegex(ValueError,'changed'):
            advance_rotation(first,data,stamp)

    def test_worker_uses_same_step_and_no_llm(self):
        stamp = self.panel.dates[self.i].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=18)
        with tempfile.TemporaryDirectory() as directory:
            store = PortfolioStore(Path(directory)/'worker.db')
            store.save('paper',None,self.state())
            worker = Worker(store)
            with patch('autonomous.worker.historical_many',return_value=(self.frames,{})), \
                 patch('autonomous.worker.ist_now',return_value=stamp), \
                 patch('autonomous.worker.reference_review') as review:
                worker.cycle('paper','',False,1)
                worker.cycle('paper','',False,1)
                review.assert_not_called()
            rev,s = store.read('paper')
            self.assertEqual(rev,1)
            control = self.state()
            step(control,self.panel,self.i,self.cfg,self.costs,show_scan=True)
            self.assertEqual(s['pending'],control['pending'])
            self.assertEqual(s['last_date'],str(stamp.date()))
            self.assertEqual(s['curve'][0]['passive'],self.cfg.capital)
            after = advance_rotation(s,self.frames,stamp+pd.Timedelta(days=10))
            self.assertGreater(len(after['curve']),1)
            self.assertFalse(after['pending'])
            self.assertTrue(after['reference']['shares'])
            self.assertTrue(all(t['signal_date']==s['last_date'] for t in after['trades']))
