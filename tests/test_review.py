from copy import copy
import json
import unittest
from hashlib import sha256
from pathlib import Path

import numpy as np
from data.market import demo_data
from desk.model import Panel, UNIVERSE, HORIZON
from desk.review import OUTPUT, TrendContext, trial
from desk import review


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = Panel({s:demo_data(s,620) for s in UNIVERSE})

    def test_only_cost_input_changes(self):
        p = copy(self.panel)
        p.daily = np.full_like(p.daily,0.001)
        p.regime = lambda i:'Trend'
        p.cache = {}
        model = TrendContext(p)
        original = p.scan(550)
        changed = model.scan(550)
        self.assertAlmostEqual(model.market_term(550),1.001**HORIZON-1)
        for before,after in zip(original,changed):
            self.assertEqual(before['forecast'],after['relative'])
            self.assertEqual(before['checks'],after['checks'])
            self.assertEqual(before['rank'],after['rank'])
            self.assertAlmostEqual(after['forecast'],before['forecast']+model.market_term(550))
        p.daily[551:] = -.3
        self.assertEqual(changed,model.scan(550))
        self.assertEqual(original,p.scan(550))

    def test_trend_confirmation(self):
        p = copy(self.panel)
        p.daily = np.full_like(p.daily,.002)
        t = TrendContext(p)
        for state in ['Defensive','Risk off']:
            p.regime = lambda i:state
            self.assertEqual(t.market_term(550),0)
        p.regime = lambda i:'Trend'
        p.daily[488:551] = -.001
        self.assertEqual(t.market_term(550),0)
        p.daily[:488] = -.01
        p.daily[488:551] = .001
        self.assertEqual(t.market_term(550),0)

    def test_benchmark_cash_and_costs(self):
        for multiple in [1,2]:
            a,b = (trial(self.panel,519,615,multiple,flag) for flag in (False,True))
            self.assertEqual(a['passive'],b['passive'])
            for m in [a,b]:
                self.assertLessEqual(m['cost_reject'],m['qualified'])
                self.assertEqual(m['reserved'],m['closed']+m['skipped'])
                self.assertAlmostEqual(m['gross_pnl']-m['costs'],m['net']*1000)
                self.assertLessEqual(m['trend_invested'],m['trend_days'])

    @unittest.skipUnless(OUTPUT.exists(),'No research export installed')
    def test_saved_comparisons(self):
        data = json.loads(OUTPUT.read_text(encoding='utf8'))
        self.assertEqual(data['experiment'],sha256(Path(review.__file__).read_bytes()).hexdigest())
        self.assertEqual(len(data['groups']),2)
        for group in data['groups'].values():
            self.assertEqual(len(group['windows']),5)
            for a,b in zip(group['windows'],group['windows'][1:]):
                self.assertLess(a['end'],b['start'])
            for r in group['periods']:
                self.assertEqual(r['desk']['passive'],r['trend']['passive'])
                self.assertEqual(r['desk_stress']['passive'],r['trend_stress']['passive'])
                self.assertEqual(r['desk']['qualified'],r['trend']['qualified'])
