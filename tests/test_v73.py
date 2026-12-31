from io import StringIO
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd
from desk import v73, v73_extra as extra, v72, v73_plan as plan
from desk.v73_view import groups, export, year_rows


class Downside(TestCase):
    def test_peak_before_trough(self):
        a,b,loss = v73.episode([90,100,75,95,120,100])
        self.assertEqual((a,b),(1,2))
        self.assertAlmostEqual(loss,.25)
        self.assertEqual(v73.episode([12,15,16]),(0,0,0.))

    def test_invalid_prices(self):
        for x in ([15], [50,0], [1,np.nan], [2,np.inf]):
            with self.assertRaises(ValueError):
                v73.episode(x)

    def test_initial_capital_and_rolling_loss(self):
        r = v73.risk(v73.CAPITAL*np.array([.9]*20+[.8]),0,21)
        self.assertAlmostEqual(r['episode'],-.2)
        self.assertAlmostEqual(r['worst21'],-.2)
        self.assertAlmostEqual(r['worst1'],.8/.9-1)
        with self.assertRaises(ValueError):
            v73.risk(np.ones(22),2,1)

    def test_same_signal_and_execution_as_v72(self):
        names = list('abcdefghij')
        dates = pd.bdate_range('2023-01-02',periods=383)
        data = {}
        for j,k in enumerate([v73.INDEX,v73.GOLD,*names]):
            prices = np.linspace(100,105+j*10,383)
            data[k] = pd.DataFrame(dict(Open=prices,Close=prices,High=prices,Low=prices,
                                         Volume=2e6),index=dates)
        def run():
            return v73.window(data,names,dates[:131],dates[131:])
        before = run()
        prior = v72.window(data,names,{},dates[:131],dates[131:])
        for k in ('Liquid','Trend'):
            self.assertEqual(before['selected'][k],prior['decision']['selected'][k])
        for i,r in enumerate(before['runs']):
            for k in v73.LABELS:
                old = prior['runs'][i][k]
                for field in ('net','dd','fees','fills','feasible','residual'):
                    self.assertEqual(r['full'][k][field],old[field])
        data[v73.INDEX].loc[dates[150]:, ['Open','High','Low','Close']] *= .74
        after = run()
        self.assertTrue(after['stress'])
        self.assertFalse(before['stress'])
        self.assertEqual(before['selected'],after['selected'])
        self.assertEqual(before['audit'],after['audit'])
        data.pop('a')
        missing = run()
        self.assertFalse(missing['runs'][0]['full']['Trend']['feasible'])
        self.assertTrue(missing['runs'][0]['full']['Matched']['feasible'])


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = v73.read()
        cls.repairs = extra.read()
        cls.groups = groups(cls.doc['panels'],cls.repairs['windows'])

    def test_new_names(self):
        doc = plan.locked()
        issued = [r for v in doc.values() for r in v['members']]
        self.assertEqual(len({r['isin'][:7] for r in issued}),170)
        self.assertFalse(set(plan.exclusions()) & {r['symbol'][:-3] for r in issued})

    def test_primary_is_immutable(self):
        base = v73.summary(self.groups['Primary'])
        self.assertEqual((base['total'],base['invalid'],base['both']),(15,5,3))
        self.assertFalse(self.repairs['eligible'])
        self.assertFalse(self.doc['passed'])
        self.assertFalse(v73.qualifies({}))
        self.assertTrue(self.doc['paper_only'])

    def test_expanded_stress(self):
        w = self.groups['Archive']
        self.assertEqual(len(year_rows(w,0,'Matched')),5)
        for j in range(4):
            c = v73.summary(w,j)
            self.assertEqual((c['invalid'],c['stress'],c['protected']),(0,9,2))
            self.assertEqual(v73.summary(w,j,'ETF')['protected'],9)

    def test_repairs_preserve_previous_decisions(self):
        for key,x in self.repairs['windows'].items():
            old = self.doc['panels'][key]['windows']['First']
            if old['selected']:
                self.assertEqual(x['selected'],old['selected'])
            for a,b in zip(x['runs'],old['runs'],strict=True):
                self.assertEqual(a['full']['Matched'],b['full']['Matched'])

    def test_tie_is_not_win(self):
        x = self.groups['Crash']['2019 B']
        self.assertEqual(x['selected']['Trend'],[])
        c = v73.summary({'B':x})
        self.assertEqual((c['tied'],c['both'],c['higher']),(1,0,0))

    def test_conflicting_archive(self):
        with self.assertRaises(ValueError):
            extra.quote(pd.Timestamp('2024-01-15'),'BECTORFOOD','bad')

    def test_curve_matches_losses(self):
        for x in self.groups['Archive'].values():
            for r in x['runs']:
                for k,curve in r['curves'].items():
                    self.assertEqual(len(curve),252)
                    self.assertAlmostEqual(curve[-1],r['full'][k]['net'],places=7)
                    path = np.r_[1.,1+np.array(curve)]
                    self.assertAlmostEqual(v73.episode(path)[2],r['full'][k]['dd'],places=7)

    def test_export_unique(self):
        df = pd.read_csv(StringIO(export(self.groups['Primary'])))
        self.assertEqual(len(df),15*4*4)
        self.assertFalse(df.duplicated(['basket','execution','model']).any())

    def test_receipt_checks(self):
        for module in (v73,extra):
            with patch.object(module,'receipt',return_value={}):
                with self.assertRaises(ValueError):
                    module.read()
