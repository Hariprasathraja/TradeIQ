import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from autonomous.engine import new_state, prepare, advance
from data.market import behind, completed, cutoff, demo_data, from_csv, historical_many, intraday, ticker, universe
from data.snapshot import quotes
from database.ledger import Ledger, summarize
from intelligence.patterns import analyze, neighbors, samples, K, HORIZON
from risk.manager import Settings, scenario
from strategies.indicators import enrich


class MarketTests(unittest.TestCase):
    def setUp(self):
        self.frame = demo_data('ABC', 220)
        self.day = pd.Timestamp('2025-12-31 17:00', tz='Asia/Kolkata')

    def test_daily_boundary_uses_ist(self):
        morning = self.day - pd.Timedelta(seconds=1)
        self.assertEqual(cutoff(morning),pd.Timestamp('2025-12-31'))
        self.assertEqual(cutoff(self.day.tz_convert('UTC')),pd.Timestamp('2026-01-01'))
        self.assertEqual(len(completed(self.frame,morning)),219)
        self.assertEqual(len(completed(self.frame,self.day)),220)
        self.assertTrue(behind(self.frame.index[-2],self.day))
        self.assertFalse(behind(self.frame.index[-2],morning))
        self.assertFalse(behind('2025-12-26','2025-12-29 10:00'))
        self.assertTrue(behind('2025-12-26','2025-12-29 17:00'))

    def test_csv_validation_and_trimming(self):
        export = lambda f: f.to_csv(index_label='Date').encode()
        actual = from_csv(export(self.frame),self.day)
        self.assertTrue(np.allclose(actual.Close,self.frame.Close))
        self.assertEqual(len(from_csv(export(self.frame),self.day-pd.Timedelta(hours=1))),219)
        with self.assertRaisesRegex(ValueError,'unique'):
            from_csv(export(pd.concat([self.frame,self.frame.tail(1)])),self.day)
        bad = self.frame.copy()
        bad.loc[bad.index[-1],'Low'] = -10
        with self.assertRaisesRegex(ValueError,'Invalid'):
            from_csv(export(bad),self.day)
        with self.assertRaises(ValueError):
            from_csv(b'foo,bar\n1,2')

    def test_watchlist_normalization(self):
        self.assertEqual(universe('TCS, tcs.ns\nM&M.ns, 500325.BO'),['TCS.NS','M&M.NS','500325.BO'])
        with self.assertRaises(ValueError):
            universe('X,Y', limit=1)
        for invalid in ['=1-1', 'TCS</b>', 'X.US', '^NSEI', '']:
            with self.assertRaises(ValueError):
                ticker(invalid)

    def test_batch_isolation_on_missing_symbol(self):
        raw = pd.concat({'TCS.NS':self.frame,'ABC.NS':self.frame*2},axis=1)
        with patch('yfinance.download',return_value=raw):
            frames,errors = historical_many(['ABC.NS','XYZ.NS','TCS.NS'],now=self.day)
        self.assertEqual(set(errors),{'XYZ.NS'})
        self.assertTrue(np.allclose(frames['ABC.NS'].Close,2*self.frame.Close))
        self.assertTrue(np.allclose(frames['TCS.NS'].Close,self.frame.Close))

    def test_intraday_ignores_partial_bar(self):
        f = self.frame.tail(5).copy()
        f.index = pd.date_range('2025-12-31 09:15',periods=5,freq='5min',tz='Asia/Kolkata')
        with patch('yfinance.Ticker') as provider, patch('data.market.ist_now',return_value=f.index[-1]+pd.Timedelta(minutes=2)):
            provider.return_value.history.return_value = f
            pd.testing.assert_frame_equal(intraday('ABC.NS'),f.iloc[:-1])

    def test_outage_only_recovers_matching_period_and_symbol(self):
        with tempfile.TemporaryDirectory() as d, patch('data.snapshot.historical_many') as get:
            path = Path(d)/'prices.db'
            get.return_value = ({'ABC.NS':self.frame},{})
            quotes(['ABC.NS'],'2y',path)
            get.side_effect = OSError('network')
            frames,errors,saved,_ = quotes(['ABC.NS','XYZ.NS'],'2y',path)
            self.assertEqual(set(saved),{'ABC.NS'})
            self.assertEqual(set(frames),{'ABC.NS'})
            self.assertEqual(len(errors),2)
            self.assertFalse(quotes(['ABC.NS'],'5y',path)[0])

    def test_forward_cutoff_and_stale_block(self):
        sym = 'ABC.NS'
        state = new_state(Settings(),[sym],'Trend pullback')
        x,d,days = prepare(state,{sym:self.frame},self.day.date(),exclusive_end=cutoff(self.day))
        self.assertEqual(d,self.frame.index[-1])
        rows = [dict(symbol=sym,signal='LONG CANDIDATE',atr=10,close=100)]
        s = advance(state,x,d,days,rows,{},self.day.date(),allow_new=False)
        self.assertFalse(s['pending'])
        self.assertEqual(s['last_date'],'2025-12-31')


class LedgerTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.ledger = Ledger(Path(root.name)/'history.db')
        self.ledger.record('2025-02-03','tcs','Buy',3,100,.01)

    def test_average_cost_partial_sales(self):
        self.ledger.record('2025-02-03','TCS.NS','Buy',2,150,1)
        self.ledger.record('2025-02-04','TCS','Sell',2,140,1)
        pos,pnl,sales = summarize(self.ledger.rows())
        self.assertEqual(pos['TCS.NS']['cost'],36061)
        self.assertEqual(pnl,3860)
        self.ledger.record('2025-02-04','TCS','Sell',3,100,2)
        pos,pnl,sales = summarize(self.ledger.rows())
        self.assertFalse(pos)
        self.assertEqual(pnl,-2401)
        self.assertEqual(len(sales),2)

    def test_backdated_sale_and_invalid_void_rollback(self):
        self.ledger.record('2025-02-06','TCS','Sell',3,105)
        with self.assertRaises(ValueError):
            self.ledger.record('2025-02-04','TCS','Sell',1,101)
        with self.assertRaises(ValueError):
            self.ledger.void(1)
        self.assertEqual(len(self.ledger.rows()),2)
        self.ledger.void(2)
        self.assertEqual(len(self.ledger.rows()),1)

    def test_rejects_invalid_fills(self):
        for qty,price in [(0,1),(2,-1),(1,float('nan')),(2.5,3)]:
            with self.assertRaises(ValueError):
                self.ledger.record('2025-02-07','TCS','Buy',qty,price)
        with self.assertRaises(ValueError):
            self.ledger.record('2099-02-07','TCS','Buy',1,1)


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.x = enrich(demo_data('MODEL.NS',500))
        self.cfg = Settings()

    def test_future_perturbation_cannot_change_neighbors(self):
        at = 355
        before = neighbors(*samples(self.x,self.cfg),at)
        f = self.x.copy()
        f.loc[f.index[at+1:],['Open','High','Low','Close']] *= 3
        after = neighbors(*samples(enrich(f),self.cfg),at)
        self.assertEqual(before,after)
        spans = sorted(before['indices'])
        self.assertEqual(len(spans),K)
        self.assertTrue(all(b-a>=HORIZON for a,b in zip(spans,spans[1:])))
        self.assertLessEqual(spans[-1]+HORIZON,at)

    def test_label_includes_both_costs(self):
        _,r = samples(self.x,self.cfg)
        expected = self.x.Close.iloc[5]*.9995*.999 / (self.x.Open.iloc[1]*1.0005*1.001)-1
        self.assertAlmostEqual(r[0],expected)
        self.assertTrue(np.isnan(r[-5:]).all())

    def test_walk_forward_scoring_and_short_history(self):
        self.assertIsNone(analyze(self.x.iloc[:100],self.cfg))
        result = analyze(self.x,self.cfg)
        self.assertEqual(len(result['tests']),52)
        self.assertEqual(len(result['matches']),K)
        self.assertAlmostEqual(result['model_brier'],np.mean([(r['Model']-r['Positive'])**2 for r in result['tests']]))

    def test_risk_scenario_matches_fills(self):
        p = scenario(100000,100,2,self.cfg)
        self.assertLessEqual(p['loss'],500)
        self.assertLessEqual(p['cost'],20000)
        self.assertGreater(p['gap_loss'],p['loss'])
        self.assertLess(p['net_rr'],2)
        self.assertAlmostEqual(p['break_even']*p['qty']*.999*.9995,p['cost'])
        self.assertIsNone(scenario(1000,2000,2,self.cfg))
