import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from data.market import demo_data
from risk.manager import Settings
from autonomous.engine import new_state,prepare,advance,scan_rows
from autonomous.store import PortfolioStore,Conflict
from autonomous.evidence import normalize_context,dual_review
from agents.analyst import review,FIELDS
from autonomous.worker import Worker

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.sym='RELIANCE.NS'; self.frame=demo_data(self.sym); self.s=new_state(Settings(),[self.sym],'Trend pullback')
        self.first=self.frame.index[-4]; self.today=self.frame.index[-3]
    def initialize(self,review_required=False):
        x,latest,dates=prepare(self.s,{self.sym:self.frame.loc[:self.first]},self.today)
        rows=[dict(symbol=self.sym,signal='LONG CANDIDATE',atr=10.,close=float(x[self.sym].loc[latest].Close))]
        return advance(self.s,x,latest,dates,rows,{},self.today,review_required)
    def test_initial_no_fills(self):
        s=self.initialize(); self.assertFalse(s['trades']); self.assertFalse(s['positions']); self.assertIn(self.sym,s['pending'])
    def test_review_gate(self): self.assertFalse(self.initialize(True)['pending'])
    def test_same_bar_idempotent(self):
        s=self.initialize(); x,d,dates=prepare(s,{self.sym:self.frame.loc[:self.first]},self.today)
        self.assertEqual(s,advance(s,x,d,dates,[],{},self.today))
    def test_observation_day_not_filled_and_stop_priority(self):
        s=self.initialize(); frame=self.frame.copy(); day=frame.index[-2]; price=s['pending'][self.sym]['close']; frame.loc[day,['Open','High','Low','Close']]=[price,price+100,price-100,price]
        x,d,dates=prepare(s,{self.sym:frame.loc[:day]},day+pd.Timedelta(days=1))
        result=advance(s,x,d,dates,[],{},day+pd.Timedelta(days=1))
        self.assertEqual(len(result['trades']),1); t=result['trades'][0]; self.assertEqual(t['entry_date'],str(day.date())); self.assertTrue(t['reason'].startswith('stop')); self.assertLess(t['pnl'],0)
    def test_revision_refused(self):
        s=self.initialize(); frame=self.frame.copy(); frame.loc[self.first,'Volume']+=1000
        with self.assertRaisesRegex(ValueError,'changed'): prepare(s,{self.sym:frame},frame.index[-1]+pd.Timedelta(days=1))
    def test_stale_refused(self):
        with self.assertRaisesRegex(ValueError,'old'): prepare(self.s,{self.sym:self.frame},self.frame.index[-1]+pd.Timedelta(days=8))
    def test_incomplete_refused(self):
        with self.assertRaisesRegex(ValueError,'Incomplete'): prepare(self.s,{},self.today)
    def test_atomic_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            db=PortfolioStore(Path(d)/'a.db'); db.save('one',None,self.s); rev,state=db.read('one'); self.assertEqual(state,self.s)
            db.save('one',rev,state)
            with self.assertRaises(Conflict): db.save('one',rev,state)
    def test_evidence(self):
        raw={'fundamentals':{'debtToEquity':44.325,'profitMargins':.06848},'headlines':[{'title':'Accenture and Jio set up $480m enterprise autonomy venture','date':'2026-12-04T10:00Z'},{'title':'Jio enterprise autonomy venture with Accenture $480m','date':'2026-12-03T10:00Z'},{'title':'future','date':'2026-12-06T10:00Z'}]}
        r=normalize_context(raw,'2026-12-04T12:00Z'); self.assertAlmostEqual(r['fundamentals']['debt_to_equity_ratio_assuming_provider_percent'],.44325); self.assertEqual(len(r['headlines']),1); self.assertEqual(len(r['headlines'][0]['related_headlines']),1)
    def test_dual_review(self):
        with patch('autonomous.evidence.review',return_value=dict.fromkeys(FIELDS,'example')) as mock:
            r=dual_review('model','ABC',{},{}); self.assertEqual(mock.call_count,2); self.assertIn('bear_case',r)
    def test_ollama_retry(self):
        import json
        with patch('agents.analyst.requests.post') as mock:
            mock.return_value.json.side_effect=[{'response':'{}'},{'response':json.dumps(dict.fromkeys(FIELDS,'example'))}]
            self.assertEqual(review('model','ABC',{}, {})['summary'],'example'); self.assertEqual(mock.call_count,2)
    def test_worker_cycle_no_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            db=PortfolioStore(Path(d)/'a.db'); db.save('one',None,self.s); w=Worker(db)
            frame=self.frame.copy(); now=pd.Timestamp.now(tz='Asia/Kolkata').tz_localize(None).normalize(); frame.index=frame.index+(now-pd.Timedelta(days=1)-frame.index[-1]);
            with patch('autonomous.worker.historical',return_value=frame):
                w.cycle('one','model',False,1); rev,s=db.read('one'); w.cycle('one','model',False,1); self.assertEqual(db.read('one'),(rev,s))
    def test_worker_stop_before_save(self):
        with tempfile.TemporaryDirectory() as d:
            db=PortfolioStore(Path(d)/'a.db'); db.save('one',None,self.s); w=Worker(db); w.stop();
            with patch('autonomous.worker.historical') as mock:
                w.cycle('one','model',False,1); mock.assert_not_called(); self.assertEqual(db.read('one'),(0,self.s))
