import json
import unittest
import numpy as np
import pandas as pd

from backtesting.v4 import Book, simulate
from data.market import demo_data
from data.v4 import Market, SECTORS, import_panel
from intelligence.v4_study import study
from risk.charges import Delivery
from strategies.v4 import Ranking, RULES, PASSIVE, LEADERS, RIDGE


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {s: demo_data(s, 2780) for s in SECTORS}
        cls.m = Market.fixed(cls.frames)

    def test_ridge_strict_embargo_and_lookahead(self):
        i = 1200
        changed = {s:x.copy() for s,x in self.frames.items()}
        for k,x in enumerate(changed.values()):
            x.loc[x.index[i+1:], ['Open','Close']] *= 1+k
        a, b = Ranking(self.m), Ranking(Market.fixed(changed))
        self.assertLess(max(a.training(i)[2]),i)
        self.assertEqual(a.scores(i,RIDGE),b.scores(i,RIDGE))
        for rule in RULES:
            self.assertEqual(a.choose(i,rule),b.choose(i,rule))
            self.assertEqual(simulate(a,rule,800,i+1,1e5,Delivery()),
                             simulate(b,rule,800,i+1,1e5,Delivery()))

    def test_trade_timing_and_cost_reconciliation(self):
        rank = Ranking(self.m)
        for rule in (*RULES,PASSIVE):
            r = simulate(rank,rule,600,910,1e5,Delivery(),True)
            first = r['fills'][0]
            self.assertEqual(first['date'],str(self.m.dates[600].date()))
            self.assertEqual(first['price'], self.m.open[600,self.m.names.index(first['symbol'])])
            self.assertAlmostEqual(1e5-sum(f['price']*f['shares'] for f in r['fills'])-r['costs'], r['values'][-1])
            self.assertEqual(sum(f['shares'] for f in r['fills']),0)
            if rule == PASSIVE:
                self.assertEqual(len(r['fills']),2*len(SECTORS))
            else:
                selected = rank.choose(599,rule)
                self.assertEqual(len(selected),6)
                self.assertLessEqual(max([self.m.sectors[j] for j in selected].count(s) for s in set(self.m.sectors)),2)

    def test_delivery(self):
        c = Delivery(slippage=0)
        buy, sell = c.bill(100000), c.bill(100000,True)
        self.assertEqual(buy['stt'],100)
        self.assertAlmostEqual(buy['nse'],3.07)
        self.assertAlmostEqual(buy['stamp'],15)
        self.assertEqual(buy['dp'],0)
        self.assertEqual(sell['dp'],15.34)
        self.assertEqual(sell['stamp'],0)
        self.assertAlmostEqual(sell['gst'],.18*(3.07+.1+.0001))
        self.assertAlmostEqual(Delivery(slippage=0,multiple=2).cost(100000,True),2*c.cost(100000,True))

    def test_delisting_and_removal(self):
        raw = b'Date,Symbol,Sector,Open,Close,Member,Settlement\n2021-01-04,ABC,X,100,100,1,\n2021-01-05,ABC,X,80,80,0,\n2021-01-06,ABC,X,,,0,'
        with self.assertRaises(ValueError):
            import_panel(raw)
        for price in [0,37]:
            m = import_panel(raw + str(price).encode())
            b = Book(10.,[5])
            b.session(m,1,Delivery())
            self.assertEqual(b.shares,[5])
            b.session(m,2,Delivery())
            self.assertEqual(b.shares,[0])
            self.assertEqual(b.cash,10+5*price)

    def test_no_early_entry_or_silent_drop(self):
        with self.assertRaises(ValueError):
            Market.fixed(dict(list(self.frames.items())[1:]))
        flags = pd.DataFrame(True,index=self.m.dates,columns=self.m.names)
        flags.iloc[:700,0] = False
        m = Market.fixed(self.frames,snapshots=flags)
        self.assertNotIn(0,Ranking(m).choose(699,PASSIVE))
        self.assertNotIn(0,Ranking(m).scores(699,LEADERS))
        self.assertIn(0,Ranking(m).choose(700,PASSIVE))

    def test_protocol(self):
        r = study(self.m,2018)
        json.dumps(r,allow_nan=False)
        self.assertEqual(len(r['blocks']),5)
        self.assertEqual(sum(x['days'] for x in r['blocks'][1:]),len(r['dates']))
        for rule in RULES:
            self.assertEqual(r['decisions'][rule]['passed'],all(r['decisions'][rule]['checks'].values()))
        with self.assertRaises(ValueError):
            study(self.m,2019)
