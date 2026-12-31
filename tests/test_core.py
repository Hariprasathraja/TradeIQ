import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from data.market import demo_data,normalize
from strategies.indicators import enrich
from strategies.signals import evaluate
from risk.manager import Settings,plan
from backtesting.engine import simulate
from paper_trading.replay import Replay
from database.store import Journal

class CoreTests(unittest.TestCase):
    def setUp(self): self.frame=demo_data('RELIANCE.NS'); self.cfg=Settings()
    def test_demo_repeatable(self): pd.testing.assert_frame_equal(self.frame,demo_data('RELIANCE.NS'))
    def test_indicators_no_future(self): pd.testing.assert_frame_equal(enrich(self.frame).iloc[:100],enrich(self.frame.iloc[:100]))
    def test_rsi_range(self): self.assertTrue(enrich(self.frame).RSI.dropna().between(0,100).all())
    def test_prior_high(self): self.assertAlmostEqual(enrich(self.frame).PriorHigh20.iloc[-1],self.frame.High.iloc[-21:-1].max())
    def test_invalid_risk(self):
        with self.assertRaises(ValueError): Settings(risk_fraction=.5)
    def test_plan_budget(self):
        p=plan(100000,100,2,self.cfg); self.assertGreater(p['qty'],0)
        self.assertLessEqual(p['qty']*p['entry']+p['entry_fee'],20000)
        self.assertLessEqual(p['qty']*(p['entry']*(1+.001)-p['stop']*(1-.0005)*(1-.001)),500)
    def test_plan_reject(self): self.assertIsNone(plan(100,5,10,self.cfg))
    def test_no_future_fills(self):
        start=self.frame.index[70]; x=simulate(self.frame.iloc[:90],self.cfg,start_after=start)
        y=simulate(self.frame,self.cfg,start_after=start)
        pd.testing.assert_frame_equal(x['equity'],y['equity'].iloc[:len(x['equity'])])
    def test_next_open_stop_priority(self):
        x=self.frame.iloc[:65].copy(); signal_date=x.index[60]; fill_date=x.index[61]
        x.loc[fill_date,['Open','High','Low','Close']]=[100,200,1,100]
        def fake(row,strategy): return {'signal':'LONG CANDIDATE' if row.name==signal_date else 'NO TRADE'}
        with patch('backtesting.engine.evaluate',side_effect=fake):
            result=simulate(x,self.cfg,start_after=x.index[59])
        self.assertEqual(len(result['trades']),1)
        t=result['trades'][0]; self.assertEqual(t['entry_date'],str(fill_date.date())); self.assertEqual(t['exit_date'],str(fill_date.date())); self.assertTrue(t['reason'].startswith('stop')); self.assertLess(t['pnl'],0)
    def test_replay(self):
        r=Replay(self.frame,self.cfg,'Trend pullback'); self.assertEqual(len(r.visible),60); self.assertEqual(r.result()['metrics']['closed_trades'],0)
        r.advance(10); self.assertEqual(len(r.visible),70)
        expected=simulate(self.frame.iloc[:70],self.cfg,start_after=self.frame.index[59]); pd.testing.assert_frame_equal(r.result()['equity'],expected['equity'])
    def test_journal(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(Path(d)/'test.db'); j.record('test','ABC',{'ok':True}); self.assertEqual(j.recent()[0]['kind'],'test')
    def test_bad_candle_removed(self):
        x=self.frame.copy(); x.iloc[-1,x.columns.get_loc('High')]=0; self.assertEqual(len(normalize(x)),len(x)-1)
    def test_signal_score(self):
        s=evaluate(enrich(self.frame).iloc[-1]); self.assertTrue(0<=s['score']<=100)

if __name__=='__main__': unittest.main()
