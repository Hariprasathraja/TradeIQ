import unittest
import pandas as pd
import numpy as np
from desk.v64 import Trial
from desk.v66 import simulate,evaluate
from desk.v66_plan import screen,INDEX,GOLD
from desk.v66_study import align,read

BASE = ('Open',1,.01)


def setup(n=524,shock=False):
    dates = pd.bdate_range('2010-01-04',periods=n)
    names = [f'S{i}.NS' for i in range(10)]
    def prices(s):
        values = np.full(n,100.)
        if shock and s==GOLD:
            values[82:] = 200.
        return pd.DataFrame(dict(Open=values,Close=values,High=values,Low=values,Volume=1000000.),index=dates)
    return {s:prices(s) for s in (INDEX,GOLD,*names)},names


class V66Tests(unittest.TestCase):
    def test_identical_entry_and_no_turnover_when_flat(self):
        data,names = setup()
        r = simulate(Trial(data,INDEX,GOLD,names),20,524,BASE,True)
        self.assertEqual(r['full']['Quarterly'],r['full']['Passive'])
        self.assertEqual(r['rebalance_fills'],0)
        self.assertLess(r['full']['Passive']['net'],0)

    def test_trade_only_on_scheduled_drift(self):
        data,names = setup(shock=True)
        t = Trial(data,INDEX,GOLD,names)
        r = simulate(t,20,524,BASE,True)
        self.assertEqual(len(r['reviews']),2)
        self.assertEqual(r['reviews'][1]['signal'],t.m.dates[82])
        self.assertEqual(r['reviews'][1]['trade'],t.m.dates[83])
        self.assertLess(r['reviews'][1]['change'][1],0)
        self.assertGreater(r['full']['Quarterly']['fees'],r['full']['Passive']['fees'])
        self.assertEqual(r['curves']['Quarterly'][:63],r['curves']['Passive'][:63])

    def test_no_execution_day_leak(self):
        d,names = setup(shock=True)
        d[GOLD].iloc[82] = d[GOLD].iloc[81]
        t = Trial(d,INDEX,GOLD,names)
        self.assertEqual(simulate(t,20,524,BASE,True)['reviews'][1]['trade'],t.m.dates[146])

    def test_horizons_and_ties(self):
        data,names = setup()
        r = evaluate(Trial(data,INDEX,GOLD,names),BASE,20)
        self.assertEqual([len(w['rows']) for w in r['windows'].values()],[8,4,2])
        self.assertFalse(r['checks']['Quarterly']['Passive'])
        self.assertFalse(r['passed']['Quarterly'])

    def test_infeasible_if_fund_cannot_enter(self):
        data,names = setup()
        data[GOLD]['Volume'] = 1
        f = simulate(Trial(data,INDEX,GOLD,names),20,524,BASE)['full']
        for k in ('Passive','Quarterly'):
            self.assertFalse(f[k]['feasible'])
            self.assertIsNone(f[k]['net'])

    def test_no_substitution(self):
        data,names = setup(541)
        del data[names[0]]
        t,r = align(data,[dict(symbol=s) for s in names],str(data[GOLD].index[-1].date()))
        self.assertIsNone(t)
        self.assertIn(names[0],r['issues'])

    def test_selection_excludes_reused_ticker(self):
        a = pd.DataFrame(dict(SYMBOL=[f'A{i}' for i in range(61)],ISIN=[f'INE{i:04}01001' for i in range(61)],
                              TOTTRDVAL=np.arange(61)+1))
        old = a.copy()
        old.loc[60,'ISIN'] = 'INE999901001'
        roster = screen([old,a,a,a])
        self.assertEqual(roster[0]['symbol'],'A59.NS')
        self.assertEqual(len(set(x['symbol'] for x in roster)),60)

    def test_primary_and_prior_are_separate(self):
        evidence = read()
        self.assertEqual(len(evidence['panels']),30)
        self.assertEqual(len(evidence['replication']),4)
        for p in evidence['panels'].values():
            if p['complete']:
                self.assertEqual(len(p['dates']),504)
                self.assertEqual(len(p['runs']),5)
            else:
                self.assertNotIn('runs',p)
