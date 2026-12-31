import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk import v68, v68_plan, v68_history, v68_study
from desk.v64 import Trial
from desk.v67 import simulate


def sample():
    dates = pd.bdate_range('2020-01-01',periods=524)
    names = list('abcdefghij')
    def bars():
        return pd.DataFrame(dict(Open=100.,Close=100.,Volume=500000.),index=dates)
    frames = {k:bars() for k in ['index','gold',*names]}
    return Trial(frames,'index','gold',names)


class RecoveryTests(unittest.TestCase):
    def test_input(self):
        for x in [np.ones((19,10)),np.zeros((20,10)),np.full((20,10),np.nan)]:
            with self.assertRaises(ValueError):
                v68.signal(x,False)

    def test_threshold_and_stay(self):
        x = np.full((20,10),100.)
        x[-1,:6] = 89
        self.assertFalse(v68.signal(x,False)[0])
        x[-1,6] = 90
        self.assertTrue(v68.signal(x,False)[0])
        self.assertTrue(v68.signal(np.ones_like(x),True)[0])

    def test_rapid_recovery_takes_priority(self):
        x = np.full((20,10),100.)
        x[-6:,:] = 80
        x[-1,:6] = 83
        state,c = v68.signal(x,True)
        self.assertFalse(state)
        self.assertEqual((c['down'],c['strong'],c['rebound']),(10,0,6))

    def test_slow_recovery(self):
        x = np.full((20,10),100.)
        x[-1,:6] = 101
        self.assertFalse(v68.signal(x,True)[0])

    def test_causality_and_execution(self):
        t = sample()
        x = t.m.price['Close']
        x[24:29,1:] = 80
        _,events = v68.protected(t,20,524,v68.SETTINGS[0])
        self.assertEqual([e['day'] for e in events],[25,30])
        self.assertEqual(events[0]['signal'],t.m.dates[24])
        x[25:,1:] = 125
        _,new = v68.protected(t,20,524,v68.SETTINGS[0])
        self.assertEqual(events[0],new[0])

    def test_same_entry_and_passive_parity(self):
        t = sample()
        for s in v68.SETTINGS:
            result = v68.run(t,20,524,s,True)
            self.assertFalse(result['events'])
            self.assertEqual(result['full']['Guard'],result['full']['Passive'])
            original = simulate(t,20,524,s)[0]
            for b in v68.CONTROLS:
                self.assertEqual(result['full'][b],{k:v for k,v in original[b].items() if k!='rebalances'})

    def test_higher_fees_reduce_flat_result(self):
        t = sample()
        runs = [v68.evaluate(t,s) for s in v68.SETTINGS]
        self.assertLess(runs[2]['full']['Guard']['net'],runs[0]['full']['Guard']['net'])
        self.assertFalse(any(r['passed'] for r in runs))
        self.assertEqual(len(runs[0]['annual']),2)

    def test_rejects_short_or_duplicate(self):
        t = sample()
        t.symbols[0] = t.symbols[1]
        with self.assertRaises(ValueError):
            v68.run(t,20,524,v68.SETTINGS[0])
        with self.assertRaises(ValueError):
            v68.run(sample(),19,524,v68.SETTINGS[0])

    def test_missing_coverage_blocks(self):
        p = {i:dict(complete=True,runs=[dict(passed=True) for _ in v68.SETTINGS]) for i in range(10)}
        self.assertTrue(v68.qualify(p))
        p[0]['runs'][-1]['passed'] = False
        self.assertFalse(v68.qualify(p))
        p[0] = dict(complete=False)
        self.assertFalse(v68.qualify(p))
        del p[0]
        self.assertFalse(v68.qualify(p))

    def test_locked_universe(self):
        members = [m for c in v68_plan.locked().values() for m in c['members']]
        self.assertEqual(len({m['isin'][:7] for m in members}),100)
        prior = json.loads(v68_plan.ARCHIVE.read_text())['protocol']['members']
        earlier = {m['symbol'] for group in prior.values() for m in group}
        self.assertFalse(earlier.intersection(m['symbol'] for m in members))

    def test_pinned_inputs(self):
        with patch.object(v68_study,'hashes',return_value={'test':'changed'}):
            with self.assertRaises(ValueError):
                v68_study.read()

    def test_strict_separation(self):
        r = v68_study.read()
        self.assertEqual(sum(p['complete'] for p in r['panels'].values()),3)
        self.assertFalse(r['passed'])
        self.assertIn('POLICYBZR.NS',r['panels']['2024 A']['issues'])
        s = v68_history.verified()
        self.assertFalse(s['eligible'])
        self.assertIn('2024 A',s['panels'])

    def test_refuse_bad_anchor(self):
        dates = pd.bdate_range('2020-01-01',periods=3)
        f = pd.DataFrame(np.ones((3,5)),index=dates,columns=v68_history.COLS)
        with patch.object(v68_history,'quote',return_value=(np.full(5,2.),1.,None)):
            with self.assertRaises(ValueError):
                v68_history.anchored(f,'id','s',dates,[])
