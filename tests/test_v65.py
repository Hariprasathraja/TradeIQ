import unittest
import numpy as np
import pandas as pd
from desk.v65 import compare,predict,features
from desk.v65_events import back_adjust,successor,writeoff,quote


class V65Tests(unittest.TestCase):
    def setUp(self):
        self.p = np.exp(np.random.default_rng(65).normal(0,.02,(505,10)).cumsum(0))*100

    def test_no_future_or_overlapping_targets(self):
        s,n = predict(self.p[:253])
        self.assertEqual(n,6)
        self.p[253:] *= 20
        np.testing.assert_array_equal(s,predict(self.p[:253])[0])
        self.assertEqual(predict(self.p)[1],18)

    def test_rank_units_and_peers(self):
        x = predict(self.p)[0]
        np.testing.assert_allclose(x,predict(self.p*np.arange(1,11))[0],atol=1e-9)
        np.testing.assert_allclose(x,predict(self.p[:,::-1])[0][::-1],atol=1e-9)
        np.testing.assert_array_equal(features(np.ones((127,10))),np.zeros((10,6)))

    def test_bad_input(self):
        for p in (self.p[:252],self.p[:,:9],self.p*0,self.p*np.nan):
            with self.assertRaises(ValueError):
                predict(p)

    def test_invalid_run_blocks_gate_even_with_enough_wins(self):
        a = dict(net=.5,dd=.10,feasible=True)
        b = dict(net=.2,dd=.20,feasible=True)
        rows = [dict(a=a,b=b)]*4
        self.assertTrue(compare(rows,'a','b')['passed'])
        rows.append(dict(a=a,b=dict(feasible=False)))
        self.assertFalse(compare(rows,'a','b')['passed'])
        self.assertFalse(compare([dict(a=a,b=a)],'a','b')['passed'])

    def test_distribution_only_changes_earlier_prices(self):
        f = pd.DataFrame(100.,index=pd.date_range('2021-01-01',periods=3),
                         columns=['Open','High','Low','Close','Volume'])
        v = back_adjust(f,{'2021-01-02':5})
        self.assertEqual(v.Close.tolist(),[95,100,100])
        self.assertEqual(v.Volume.tolist(),[100,100,100])
        self.assertEqual(f.Close.iloc[0],100)

    def test_merger_preserves_the_price_gap(self):
        b = pd.DataFrame(800.,index=pd.date_range('2023-07-12',periods=3),
                         columns=['Open','High','Low','Close','Volume'])
        l = b.iloc[:1].copy()*3
        v = successor(l,b,{'2023-07-12':1600.,'2023-07-13':1600.})
        self.assertEqual(v.iloc[0].Close,2400)
        self.assertAlmostEqual(v.iloc[1].Close*25,42*1600)
        with self.assertRaises(ValueError):
            successor(l,b,{'2023-07-12':1400.,'2023-07-13':1600.})

    def test_isin_must_match(self):
        with self.assertRaises(ValueError):
            quote(pd.DataFrame([dict(SYMBOL='DHFL',SERIES='EQ',ISIN='wrong')]),'DHFL','INE202B01012')

    def test_no_phantom_sale(self):
        x = writeoff(274.,16.7)
        self.assertEqual(x['last_value'],167.)
        self.assertEqual(x['loss'],-2740.)
        self.assertEqual(x['recovery'],0.)
