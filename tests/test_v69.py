import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk import v69 as model,v69_study as study,v69_extra as extra
from desk.v69_plan import PLAN,locked,universe,prices,SETTINGS
from desk.v68 import run as previous
from desk.v64 import Trial
import json


def trial():
    dates = pd.bdate_range('2020-01-01',periods=631)
    names = list('abcdefghij')
    def bars(i):
        v = np.linspace(100.,100.+i*4,len(dates))
        return pd.DataFrame(dict(Open=v,Close=v,Volume=900000.),index=dates)
    return Trial({s:bars(i) for i,s in enumerate(['idx','gold',*names])},'idx','gold',names)


class SelectionTests(unittest.TestCase):
    def test_invalid_inputs(self):
        for x in [np.zeros((127,10)),np.ones((128,10)),np.full((127,10),np.inf)]:
            with self.assertRaises(ValueError):
                model.factors(x,[None]*10)

    def test_excludes_last_month_from_momentum(self):
        a = np.ones((127,10))
        a[-21:,0] = .5
        ranks = model.factors(a,[None]*10)
        self.assertTrue((ranks['Momentum']==.5).all())
        self.assertLess(ranks['Resilient'][0],ranks['Resilient'][1])
        self.assertTrue((ranks['Quality']==.5).all())

    def test_fundamental_signal_cutoff(self):
        t = trial()
        day = pd.Timestamp(t.m.dates[126])
        facts = {s:{'rows':[dict(end='2018-03-31',available=str((day-pd.Timedelta(days=n)).date()),
                  profit=10,assets=100,cashflow=5,source='test')]}
                 for s,n in zip('abcd',[1,0,-1,551])}
        _,log = model.selection(t,facts,127)
        self.assertEqual(log['coverage'],1)
        self.assertTrue(log['ranking'][0]['year'])

    def test_quality_does_not_affect_price(self):
        x = np.ones((127,10))
        records = [dict(assets=100,profit=i,cashflow=i*2) for i in range(10)]
        ranks = model.factors(x,records)
        self.assertEqual(ranks['Quality'][9],1.)
        self.assertTrue((ranks['Price']==.5).all())
        self.assertGreater(ranks['Select'][9],ranks['Select'][0])

    def test_no_future_ranking(self):
        t = trial()
        _,a = model.selection(t,{},127)
        t.m.price['Close'][127:,2] *= 10
        _,b = model.selection(t,{},127)
        self.assertEqual(a,b)
        self.assertLess(a['signal'],a['entry'])

    def test_ties_use_roster_order_and_cash_only(self):
        b = model.stocks(trial(),127,631,SETTINGS[0],np.ones(10))
        self.assertEqual(b.reviews[0]['weights'],[.2]*5+[0.]*5)
        self.assertGreaterEqual(b.reviews[0]['cash'],0.)
        self.assertEqual(b.q.sum(),0)

    def test_parity_and_attribution(self):
        t = trial()
        t.m.price['Close'][131:139,1:] *= .70
        for setting in SETTINGS:
            r = model.run(t,{},127,631,setting,True)
            base = previous(t,127,631,setting,True)
            self.assertGreater(r['switches'],0)
            for k in ['ETF','Passive','GoldMix','Guard']:
                self.assertEqual(r['full'][k]['net'],base['full'][k]['net'])
                self.assertEqual(r['full'][k]['dd'],base['full'][k]['dd'])
            a = r['attribution']
            self.assertAlmostEqual(a['selection']+a['defense'],a['total'])

    def test_annual_starts_and_coverage(self):
        r = model.evaluate(trial(),{},SETTINGS[0])
        self.assertEqual(r['coverage'],0)
        self.assertFalse(r['passed'])
        self.assertEqual(len(r['annual']),2)
        self.assertLess(r['annual'][0]['end'],r['annual'][1]['audit']['entry'])

    def test_zero_volume_guard(self):
        t = trial()
        t.m.med[127:132,1:] = .01
        r = model.run(t,{},127,631,SETTINGS[0])
        self.assertFalse(r['full']['Combined']['feasible'])
        self.assertFalse(r['attribution'])

    def test_ten_panels_required(self):
        cases = {n:dict(complete=True,runs=[dict(passed=True) for _ in SETTINGS]) for n in range(10)}
        self.assertTrue(model.qualify(cases))
        cases[2]['runs'][1]['passed'] = False
        self.assertFalse(model.qualify(cases))
        del cases[2]
        self.assertFalse(model.qualify(cases))

    def test_roster_and_exclusions(self):
        doc = json.loads(PLAN.read_text())
        self.assertEqual(universe(doc['excluded']),locked())
        rows = [m for c in doc['lists'].values() for m in c['members']]
        self.assertEqual(100,len({r['isin'][:7] for r in rows}))
        self.assertFalse({r['symbol'][:-3] for r in rows}.intersection(doc['excluded']))

    def test_tampering(self):
        with patch.object(study,'hashes',return_value={}):
            with self.assertRaises(ValueError):
                study.read()

    def test_reconciliation_isolated(self):
        p = study.read()['panels']
        self.assertEqual(sum(v['complete'] for v in p.values()),4)
        self.assertIn('PARAS.NS',p['2024 B']['issues'])
        d = extra.verified()
        self.assertFalse(d['eligible'])
        self.assertEqual([len(d['panels'][k]['dates']) for k in ['2022 B','2022 C','2024 B']],[126,252,504])

    def test_view_exports_primary_and_extra(self):
        from desk.v69_view import summary,export
        from io import StringIO
        primary = {k:v for k,v in study.read()['panels'].items() if v['complete']}
        other = extra.verified()['panels']
        self.assertEqual(len(summary(other,0)),3)
        df = pd.read_csv(StringIO(export(primary,other)))
        self.assertEqual(len(df),7*len(SETTINGS)*len(model.LABELS))
        self.assertEqual(df[df['sample']=='Primary'].basket.nunique(),4)
        self.assertEqual(len(df[(df['sample']=='Primary') & (df.portfolio=='NIFTYBEES') & ~df.feasible]),1)

    def test_split_anchors(self):
        f = study.load(prices('2024'))['PARAS.NS']
        self.assertLess(extra.paras(f).Close.pct_change().abs().max(),.30)
        self.assertGreater(f.Close.pct_change().abs().max(),.4)
        f.loc['2025-01-02','Volume'] += 1
        with self.assertRaises(ValueError):
            extra.paras(f)
