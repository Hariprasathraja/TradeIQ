import json, unittest
from unittest.mock import patch
import pandas as pd
from data.market import demo_data
from risk.manager import Settings
from intelligence.lab import experiment,window,regime,eligible
from intelligence.research import catalog,validate_selection,reference_review
from strategies.indicators import enrich
from strategies.signals import evaluate,exit_signal,STRATEGIES

class LabTests(unittest.TestCase):
    def test_four_strategies(self):
        r=enrich(demo_data('ABC')).iloc[-1]
        for s in STRATEGIES: self.assertIn(evaluate(r,s)['signal'],['NO TRADE','LONG CANDIDATE'])
        self.assertEqual(len(STRATEGIES),4)
    def test_mean_exit(self):
        r=pd.Series(dict(Close=95,EMA20=100,EMA50=90))
        self.assertFalse(exit_signal(r,'Mean reversion')); self.assertTrue(exit_signal(r,'Trend pullback'))
    def test_window_future_isolation(self):
        f=demo_data('ABC',500); other=f.copy(); other.loc[other.index[350:],['Open','High','Low','Close']]*=2
        self.assertEqual(window(f,Settings(),'Momentum',100,350),window(other,Settings(),'Momentum',100,350))
    def test_short_history(self):
        with self.assertRaises(ValueError): experiment(demo_data('ABC',200),Settings())
    def test_walk_forward_and_final_holdout(self):
        f=demo_data('ABC',650); r=experiment(f,Settings(),train=150,test=100)
        dates=[x['start'] for x in r['selected']]; self.assertEqual(dates,sorted(set(dates)))
        self.assertEqual(r['selected'][-1]['end'],str(f.index[-1].date()))
        self.assertNotIn(r['holdout']['start'],[d['start'] for d in r['diagnostics']])
        json.dumps(r,allow_nan=False)
    def test_final_fold_selection_does_not_see_final_prices(self):
        f=demo_data('ABC',550); other=f.copy(); other.loc[other.index[-80:],['Open','High','Low','Close']]*=1.1
        a=experiment(f,Settings(),train=150,test=80); b=experiment(other,Settings(),train=150,test=80)
        self.assertEqual(a['holdout']['strategy'],b['holdout']['strategy']); self.assertEqual(a['selected'][:-1],b['selected'][:-1])
    def test_regime(self):
        self.assertEqual(regime(pd.Series(dict(Close=105,EMA20=100,EMA50=90,ATR=2))),'Bullish')
    def test_gate_abstains(self):
        self.assertFalse(eligible(dict(closed_trades=100,return_pct=-1,profit_factor=.5,open_position=False)))

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.technical={'rsi':49.57,'score':83,'checks':{'Close above EMA20':False,'Volume':True}}
        self.context={'fundamentals':{'marketCap':1000,'currency':'INR'},'headlines':[{'title':'Unverified event','date':'2026-12-04','url':'https://example.com'}]}
        self.items=catalog(self.technical,self.context)
    def test_rsi_score_distinct(self):
        self.assertIn('49.5700',self.items['T_rsi']); self.assertIn('83.0000',self.items['T_score'])
    def test_no_invented_id_or_prose(self):
        for invalid in ['invented','RSI is 83']:
            with self.assertRaises(ValueError): validate_selection(json.dumps({'support':[invalid],'risk':[],'uncertain_news':[]}),self.items)
    def test_failed_rule_not_support(self):
        with self.assertRaises(ValueError): validate_selection('{"support":["R1"],"risk":[],"uncertain_news":[]}',self.items)
    def test_news_not_factual_support(self):
        with self.assertRaises(ValueError): validate_selection('{"support":["N1"],"risk":[],"uncertain_news":[]}',self.items)
    def test_retry_and_copy_exact_values(self):
        with patch('intelligence.research.requests.post') as p:
            p.return_value.json.side_effect=[{'response':'{}'},{'response':'{"support":["T_rsi"],"risk":["R1"],"uncertain_news":["N1"]}'}]
            r=reference_review('model','ABC',self.technical,self.context)
            self.assertEqual(p.call_count,2); self.assertIn('49.5700',r['bull_case']); self.assertIn('failed',r['bear_case'])
