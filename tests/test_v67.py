import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk import v67_feed as feed,v67_reviews as reviews
from desk.v67 import simulate,evaluate
from desk.v64 import Trial
from desk.v67_plan import INDEX,GOLD
from desk.v67_study import read


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.days = feed.dates_between(pd.Timestamp('2026-11-10'),pd.Timestamp('2026-12-24'))
        self.end = self.days[-1]
        self.start = '2026-12-18'
        self.f = pd.DataFrame([[100.,101.,99.,100.,20000.]]*len(self.days),
                              columns=feed.COLUMNS,index=self.days)
        self.data = {INDEX:self.f.drop(pd.to_datetime(['2026-12-18','2026-12-21'])),'TEST.NS':self.f}
        self.saved = {(INDEX,self.start):dict(self.f.loc[self.start],Volume=19999.)}

    def reader(self,day):
        row = dict(zip(feed.FIELDS,[100.,101.,99.,100.,20000.]))
        return pd.DataFrame([dict(**row,ISIN='INF204KB14I2',PrvsClsgPric=100.)],index=['NIFTYBEES']),{}

    def run_check(self,reader=None):
        return feed.reconcile(self.data,self.start,self.end,self.saved,reader or self.reader)

    def test_calendar(self):
        self.assertNotIn(pd.Timestamp('2026-11-24'),self.days)
        self.assertEqual(feed.latest(pd.Timestamp('2026-12-26 18:30',tz='Asia/Kolkata')),self.end)
        self.assertFalse(reviews.eligible(pd.Timestamp('2026-12-25 18:30',tz='Asia/Kolkata')))
        self.assertTrue(reviews.eligible(pd.Timestamp('2026-12-28 17:00',tz='Asia/Kolkata')))

    def test_preserves_saved_reference(self):
        d,audit = self.run_check()
        self.assertEqual(d[INDEX].loc[self.start,'Volume'],19999)
        self.assertEqual(len(audit['events']),2)
        self.assertNotIn(pd.Timestamp(self.start),self.data[INDEX].index)
        self.assertEqual(d[INDEX].loc['2026-12-21','Volume'],20000)
        self.assertTrue(d[INDEX].index.equals(self.days))

    def test_missing_from_all(self):
        self.data['TEST.NS'] = self.f.drop(pd.Timestamp('2026-12-21'))
        with self.assertRaises(ValueError):
            self.run_check()

    def test_complete_data_never_needs_exchange(self):
        self.data[INDEX] = self.f
        d,audit = self.run_check(lambda t:self.fail('Unexpected request'))
        self.assertEqual(audit['events'],[])

    def test_bad_prices_block(self):
        self.data[INDEX].loc['2026-12-22','Close'] = 97.
        with self.assertRaises(ValueError):
            self.run_check()

    def test_bad_exchange_blocks(self):
        for field,value in [('ISIN','INE123456789'),('PrvsClsgPric',111.),('TtlTradgVol',0.),('HghPric',95.)]:
            def corrupt(t):
                f,r = self.reader(t)
                f[field] = value
                return f,r
            with self.assertRaises(ValueError):
                self.run_check(corrupt)

    def test_saved_conflict(self):
        self.saved[(INDEX,self.start)]['Close'] = 96
        with self.assertRaises(ValueError):
            self.run_check()

    def test_terminal_gap_uses_two_anchors(self):
        self.data[INDEX] = self.f.iloc[:-1]
        d,a = self.run_check()
        self.assertEqual(d[INDEX].index[-1],self.end)
        self.assertEqual(len(a['sources']),3)
        self.data[INDEX] = self.f.iloc[:-1].copy()
        self.data[INDEX].iloc[-2,0] = 90.
        with self.assertRaises(ValueError):
            self.run_check()

    def test_corrupt_zip(self):
        with self.assertRaises(ValueError):
            feed.parse(b'not a zip',self.end)

    def test_weekend_does_not_post(self):
        stamp = pd.Timestamp('2026-12-26 18:30',tz='Asia/Kolkata')
        with patch.object(reviews,'ist_now',return_value=stamp),patch.object(reviews,'fetch') as fetch:
            from unittest.mock import Mock
            db = Mock()
            db.read.return_value = (2,{'last':self.start})
            with self.assertRaises(ValueError):
                reviews.refresh(db)
            db.save.assert_not_called()
            fetch.assert_not_called()


class DriftTests(unittest.TestCase):
    def trial(self,jump):
        days = pd.bdate_range('2010-01-01',periods=1028)
        symbols = [f'S{i}' for i in range(10)]
        d = {}
        for s in [INDEX,GOLD,*symbols]:
            p = np.full(len(days),100.)
            if s==GOLD:
                p[jump:] = 200.
            d[s] = pd.DataFrame(dict(Open=p,Close=p,Volume=10000000.),index=days)
        return Trial(d,INDEX,GOLD,symbols)

    def test_halfway(self):
        f,c,orders = simulate(self.trial(145),20,1028,('Open',1,.01),True)
        first,second = orders['Half'][:2]
        self.assertEqual(first,orders['Passive'][0])
        self.assertEqual(second['day'],146)
        gold = first['shares'][1]*200.
        total = first['cash']+gold+first['shares'][0]*100
        self.assertAlmostEqual(second['weights'][1],(gold/total+2/7)/2)
        self.assertEqual(c['Passive'][:126],c['Half'][:126])

    def test_no_lookahead(self):
        f,c,orders = simulate(self.trial(146),20,1028,('Open',1,.01),True)
        self.assertEqual(orders['Half'][1]['day'],272)

    def test_ties_and_window_count(self):
        r = evaluate(self.trial(1028),('Open',1,.01),20)
        self.assertFalse(r['cheaper'])
        self.assertFalse(r['passed'])
        self.assertEqual([len(w['rows']) for w in r['windows'].values()],[4,3,2])

    def test_no_replacement(self):
        p = read()['panels']
        self.assertEqual(len(p),24)
        for v in p.values():
            self.assertEqual('runs' in v,v['complete'])
            self.assertEqual(len(v['symbols']),10)
