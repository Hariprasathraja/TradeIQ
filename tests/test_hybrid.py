import unittest
import numpy as np
from data.market import demo_data
from data.v4 import Market
from intelligence.hybrid import BASKETS, hybrid_test
from risk.charges import Delivery
from strategies.hybrid import HYBRID, HybridRank, HybridBook


class HybridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {s:demo_data(s,1150) for s in BASKETS['A']}
        cls.market = Market.fixed(cls.frames,BASKETS['A'])

    def test_no_future_information(self):
        a = HybridRank(self.market)
        changed = {s:f.copy() for s,f in self.frames.items()}
        for i,f in enumerate(changed.values()):
            f.loc[f.index[851:],['Open','Close']] *= 1+i
        b = HybridRank(Market.fixed(changed,BASKETS['A']))
        self.assertEqual(a.scores(850,HYBRID),b.scores(850,HYBRID))
        self.assertLess(max(a.training(850)[-1]),850)
        self.assertEqual(hybrid_test(a,600,851,Delivery(),True), hybrid_test(b,600,851,Delivery(),True))

    def test_hysteresis_and_next_open(self):
        rank = HybridRank(self.market)
        rank.loss = rank.loss.copy()
        b = HybridBook(100000.,[0]*16)
        rank.loss[610] = .12
        b.decide(rank,610,HYBRID,0)
        self.assertTrue(b.defensive_mode)
        self.assertFalse(b.fills)
        b.session(self.market,611,Delivery())
        self.assertTrue(49000 < b.cash < 57000)
        self.assertTrue(all(x['date']==str(self.market.dates[611].date()) for x in b.fills))
        rank.loss[615], rank.breadth[615] = .08,.8
        b.decide(rank,615,HYBRID,5)
        self.assertTrue(b.defensive_mode)
        self.assertIsNone(b.pending)
        rank.loss[620], rank.breadth[620] = .02,.8
        b.decide(rank,620,HYBRID,10)
        b.session(self.market,621,Delivery())
        self.assertFalse(b.defensive_mode)
        self.assertTrue(0<=b.cash<10000)

    def test_cash_reconciles(self):
        r=hybrid_test(HybridRank(self.market),600,1150,Delivery(multiple=2),True)
        self.assertAlmostEqual(1e5-sum(f['shares']*f['price']+f['charges'] for f in r['fills']),r['values'][-1])
        self.assertTrue(np.isfinite(r['values']).all())
        self.assertTrue(0<r['exposure']<=100)
