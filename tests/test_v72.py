from io import StringIO
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk import v72 as v
from desk.v72_view import export, paired


def annual(y):
    return dict(end=f'{y}-03-31',available=f'{y+1}-03-31',profit=1.,cashflow=1.,
                assets=10.,basis='Standalone')


class Decision(TestCase):
    def setUp(self):
        self.days = pd.bdate_range('2022-06-01',periods=383)
        self.names = list('ABCDEFGHIJ')
        self.data = {}
        for j,s in enumerate([v.INDEX,v.GOLD,*self.names]):
            series = np.linspace(100,110+j*10,383)
            self.data[s] = pd.DataFrame(dict(Open=series,High=series,Low=series,Close=series,
                                             Volume=1e6),index=self.days)
        self.facts = {s:dict(rows=[annual(2020),annual(2021)]) for s in self.names}

    def evaluate(self):
        return v.window(self.data,self.names,self.facts,self.days[:131],self.days[131:])

    def test_quality_rejects_partial_mixed_or_nonpositive(self):
        self.assertEqual(v.accounting([], '2022-12-01'),'Missing')
        good = self.facts['A']['rows']
        self.assertEqual(v.accounting(good,'2022-12-01'),'Pass')
        for edit in [dict(cashflow=0),dict(profit=-2),dict(basis='Other'),dict(assets=np.nan),
                     dict(available='2022-12-01'),dict(end='2019-03-31')]:
            self.assertNotEqual(v.accounting([good[0],dict(good[1],**edit)],'2022-12-01'),'Pass')
        self.assertEqual(v.accounting(good+[good[1]],'2022-12-01'),'Missing')

    def test_no_future_signal(self):
        a = self.evaluate()
        self.data['J'].loc[self.days[131]:,'Volume'] = 100.
        self.facts['J']['rows'].append(dict(annual(2022),profit=-100))
        b = self.evaluate()
        self.assertEqual(a['decision'],b['decision'])
        self.assertEqual(len(a['decision']['selected']['V72']),5)

    def test_low_turnover_and_hurdle(self):
        self.data['J']['Volume'] = 1.
        self.data['I'] = self.data[v.INDEX].copy()
        picks = self.evaluate()['decision']['selected']
        self.assertNotIn('J',picks['Liquid'])
        self.assertNotIn('I',picks['V72'])

    def test_no_picks_matches_passive_exactly(self):
        self.facts = {}
        x = self.evaluate()
        for r in x['runs']:
            self.assertEqual(r['V72'],r['Matched'])
        c = v.stats({'first':x},0)
        self.assertEqual((c['tied'],c['both'],c['higher']),(1,0,0))

    def test_missing_entry_signal_blocks(self):
        self.data.pop('A')
        x = self.evaluate()
        self.assertIsNone(x['decision'])
        self.assertTrue(x['runs'][0]['Matched']['feasible'])
        self.assertFalse(x['runs'][0]['V72']['feasible'])
        self.assertEqual(v.stats({'missing':x},0)['invalid'],1)

    def test_missing_exit_does_not_change_selection(self):
        before = self.evaluate()
        chosen = before['decision']['selected']['V72'][0]
        self.data[chosen] = self.data[chosen].iloc[:-1]
        after = self.evaluate()
        self.assertEqual(before['decision'],after['decision'])
        self.assertFalse(after['runs'][0]['V72']['feasible'])
        self.assertEqual(before['runs'][0]['Matched'],after['runs'][0]['Matched'])

    def test_unused_history_never_shifts_dates(self):
        a = self.evaluate()
        name = next(s for s in self.names if s not in a['decision']['selected']['V72'])
        self.data[name] = self.data[name].iloc[:131]
        b = self.evaluate()
        self.assertEqual(a['runs'][0]['V72'],b['runs'][0]['V72'])
        self.assertEqual(a['entry'],b['entry'])

    def test_retry_cannot_overwrite(self):
        with self.assertRaises(ValueError):
            v.refreshed(self.facts,self.facts)


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = v.read()
        cls.p = cls.report['panels']

    def test_coverage(self):
        self.assertEqual(len(v.subset(self.p)),12)
        self.assertEqual(len(v.subset(self.p,unique=True)),9)
        self.assertEqual(len(v.subset(self.p,'Full')),10)
        self.assertEqual(len({s for x in self.p.values() for s in x['names']}),120)
        self.assertFalse(self.report['met'])
        self.assertTrue(self.report['paper_only'])

    def test_all_scenarios(self):
        for p in self.p.values():
            for x in p['windows'].values():
                self.assertLess(x['signal'],x['entry'])
                self.assertEqual(len(x['runs']),4)
                if x['decision']:
                    d = x['decision']
                    picks = d['selected']['V72']
                    self.assertLessEqual(len(picks),5)
                    for row in d['audit']:
                        if row['symbol'] in picks:
                            self.assertEqual(row['accounts'],'Pass')
                            self.assertGreaterEqual(row['turnover'],1e7)
                            self.assertGreater(row['momentum'],d['hurdle'])
                    if not picks:
                        self.assertTrue(all(r['V72']==r['Matched'] for r in x['runs']))

    def test_export_and_pairs(self):
        df = pd.read_csv(StringIO(export(self.p)))
        self.assertEqual(len(df),32*4*7)
        self.assertEqual(len(df.drop_duplicates(['basket','window','scenario','model'])),len(df))
        for i in range(4):
            c = paired(v.subset(self.p),i,'V72','Quality')
            self.assertEqual(c['total'],12)
            self.assertLessEqual(c['higher']+c['invalid']+c['tied'],12)

    def test_tamper(self):
        with patch.object(v,'receipt',return_value={}):
            with self.assertRaises(ValueError):
                v.read()
