import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import v91_view as view

fw, s, sig = view.fw, view.study, view.sig


class TestV91(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = fw.load()
        cls.m = s.s.f.market()

    def test_slope_without_future_information(self):
        samples = [dict(end='2025-%02d-28' % i, xx=.04, xy=.01) for i in range(1, 6)]
        self.assertEqual(sig.resize(samples, '2025-04-28')['scale'], 0.)
        samples[-1]['xy'] = 999.
        fit = sig.resize(samples, '2025-05-28')
        self.assertEqual(fit['scale'], .25)
        self.assertEqual(fit['through'], '2025-04-28')
        self.assertEqual(sig.resize(samples, '2025-06-30')['scale'], 1.)
        samples[-1]['xy'] = -999.
        self.assertEqual(sig.resize(samples, '2025-06-30')['scale'], 0.)
        with self.assertRaises(ValueError):
            sig.resize(samples * 2, '2025-06-30')

    def test_historical_audit(self):
        for key in s.FILES:
            self.assertEqual(s.digest(s.path(key)), self.report[key])
        rows = pd.read_csv(s.path('signals'))
        valid = rows.dropna(subset=['through'])
        self.assertTrue((valid.through < valid.day).all())
        self.assertTrue(rows.scale.between(0, 1).all())
        self.assertFalse(((rows.decision > 0) & ~rows.confirmed).any())
        self.assertFalse(((rows.months < 4) & (rows.decision != 0)).any())
        np.testing.assert_allclose(rows.raw * rows.scale, rows.calibrated, atol=1e-12)
        self.assertFalse(self.report['passed'])
        self.assertEqual(self.report['omitted'], ['2024-11-01'])
        rolling = pd.read_csv(s.path('rolling'))
        self.assertEqual(rolling['first'].nunique(), 23)
        self.assertTrue((rolling.groupby('first').method.nunique() == 5).all())

    def test_controls_and_accounts(self):
        old = s.baseline()
        for label, case in self.report['cases'].items():
            for key, window in case['windows'].items():
                for scenario, run in window['costs'].items():
                    source = old['cases'][label]['windows'][key]['costs'][scenario]['books']
                    self.assertEqual(source[sig.ENSEMBLE], run['books'][sig.BASE])
                    for k in s.CONTROLS:
                        self.assertEqual(run['books'][k], source[k])
        trades = pd.read_csv(s.path('trades'))
        self.assertTrue((trades.signal < trades.day).all())
        for (case, method, scenario), orders in trades.groupby(['case','method','scenario']):
            book = self.report['cases'][case]['windows']['Full']['costs'][str(scenario)]['books'][method]
            self.assertTrue((orders.groupby('name').qty.sum() == 0).all())
            self.assertAlmostEqual(book['net'], -sum(orders.qty*orders.price+orders.cost)/100000)
            self.assertAlmostEqual(orders.cost.sum(), book['fees'])
        daily = pd.read_csv(s.path('daily'))
        self.assertGreaterEqual(daily.cash.min(), -.0001)
        np.testing.assert_allclose(daily.value, daily.stocks+daily.cash+daily.gold+daily.etf)

    def test_calibration_errors(self):
        rows = pd.read_csv(s.path('calibration'))
        scored = rows[(rows.months >= 4) & (rows.end >= '2024-01-01')]
        for name, subset in scored.groupby('case'):
            metric = self.report['cases'][name]['errors']
            self.assertEqual(metric['observations'], int(subset.n.sum()))
            for k in ('raw_mae','calibrated_mae','zero_mae'):
                self.assertAlmostEqual(metric[k], subset[k].mean())

    def test_live_signal_matches_archived_panel(self):
        m = self.m
        day = str(m.p.dates[-1].date())
        inputs = s.s.f.history(json.loads(s.s.f.facts.FACTS.read_bytes())['accepted'])
        a = s.s.f.screen(m, inputs, len(m.close)-1)
        raw = pd.read_csv(s.ARCHIVE)
        raw = raw[(raw['case']=='Standard') & (raw.signal==day)].set_index('name')
        source = dict(forecast=dict(screen=a.to_dict('records'),
            pred={sig.ENSEMBLE:raw.loc[a.name].Ensemble.tolist()},meta=dict(through='2026-11-30')),
            day=day,data=m.data_id,receipt='dry',source='paper')
        evidence = [dict(day=day,receipt='paper')]
        seed = self.report['seed']
        result = fw.decision(m, source, [], evidence, seed)
        self.assertFalse(result['outcomes'])
        expected = pd.read_csv(s.path('signals'))
        same = expected[(expected['case']=='Standard') & (expected.day==day)].set_index('name')
        np.testing.assert_allclose(same.loc[a.name].decision, result['state']['decision'], atol=1e-12)
        self.assertEqual(len(a),26)
        self.assertTrue(fw.trial.encode(result))
        _, no_prior = sig.make_signal((a,source['forecast']['pred'],{}),None,seed['samples'])
        self.assertLessEqual(max(no_prior['decision']),0.)
        with self.assertRaises(ValueError):
            fw.decision(m, dict(source,data='changed'), [], evidence, seed)
        with self.assertRaises(ValueError):
            fw.selection(dict(source,forecast=dict(source['forecast'],meta=dict(through=day))),None,[])

    def test_paired_accounts_and_no_late_results(self):
        day = fw.dates[-1]
        self.assertIsNone(sig.observe(None, dict(active=True, day=fw.dates[-3]), day))
        self.assertEqual(fw.fw.outcomes(None,dict(day=fw.dates[-3]),day,[]), {})
        self.assertIn('Paused',fw.collect(lambda:False))
        self.assertIn('Waiting', self.waiting())
        m = type('Market', (), {'data_id':'d','p':type('Panel',(),{'dates':[pd.Timestamp(day)]})})
        rows = [dict(day=fw.dates[-2], state=dict(active=False), sample=None)]
        def accounts():
            return {c:{sig.ENSEMBLE:dict(net=.02),fw.fw.book.PASSIVE:dict(net=.01),
                       fw.fw.book.MIX:dict(net=.015)} for c in ('1','2')}
        source = dict(day=day,data='d',receipt='v90',source='trial',forecast=None,outcomes=accounts())
        evidence = [dict(day=day,receipt='trial')]
        with patch.object(fw.fw, 'outcomes', side_effect=lambda *args: accounts()):
            res = fw.decision(m, source, rows, evidence, self.report['seed'])
            self.assertEqual(res['outcomes']['1'][sig.BASE],res['outcomes']['1'][sig.COMBINED])
            self.assertIsNone(res['state'])
            source['outcomes']['2'][fw.fw.book.MIX]['net'] = -.1
            with self.assertRaises(ValueError):
                fw.decision(m, source, rows, evidence, self.report['seed'])

    def waiting(self):
        with patch.object(fw.fw.src, 'ist_now', return_value=pd.Timestamp(fw.dates[0]+' 16:59',tz='Asia/Kolkata')):
            return fw.collect(lambda: True)

    def test_receipt_integrity(self):
        day = fw.dates[0]
        stamp = day+'T17:30:00+05:30'
        evidence = dict(day=day,stamp=stamp,data='d',receipt='source')
        record = dict(day=day,stamp=stamp,data='d',prior=fw.locked(),source='source',outcomes={})
        record['receipt'] = sha256(fw.trial.encode(record)).hexdigest()
        with TemporaryDirectory() as folder, patch.object(fw.fw, 'read', return_value=[evidence]):
            p = Path(folder) / ('month-'+day+'.json')
            p.write_bytes(fw.trial.encode(record))
            self.assertEqual(fw.read(p.parent),[record])
            p.write_bytes(fw.trial.encode(dict(record,source='different')))
            with self.assertRaises(ValueError):
                fw.read(p.parent)
        with patch.object(fw, 'rules', return_value={}):
            with self.assertRaises(ValueError):
                fw.locked()

    def test_dashboard(self):
        app = AppTest.from_string('from desk.v91_view import show\nshow()',default_timeout=50).run()
        self.assertFalse(app.exception or app.warning)
        self.assertEqual(app.dataframe[0].value.iloc[0]['Portfolio'],sig.COMBINED)
        app.checkbox(key='v91_cost').check()
        app.checkbox(key='v91_ids').check()
        app.checkbox(key='v91_parts').check().run()
        self.assertEqual(len(app.dataframe),2)
        app.selectbox(key='v91_window').select('2025').run()
        self.assertFalse(app.exception or app.warning)
        app.radio(key='v91_page').set_value('Consistency').run()
        self.assertEqual(len(app.dataframe),2)
        app.radio(key='v91_page').set_value('Forward check').run()
        self.assertFalse(app.exception or app.warning)
