from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import dec28_check as d, trial_health as h, v74_view, v70_monitor, v81_monitor as m


class DecemberVerification(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = d.read()
        cls.raw = d.v.inputs(d.DAY)[0]
        cls.start = d.v.initial()

    def test_revisions(self):
        self.assertEqual(self.doc['receipt'],h.PIN)
        q = self.doc['verification']
        self.assertEqual(q['plan'],m.locked()[1])
        self.assertEqual(q['start'],v70_monitor.START_RECEIPT)
        self.assertEqual(q['exact'],12)
        self.assertEqual(q['confirmed'],12)
        self.assertEqual(len([r for r in q['rows'] if r['current']!=r['prior']]),7)
        self.assertTrue(all(r['current']==r['nse'] for r in q['rows']))
        self.assertEqual(q['etfs'],m.locked()[0]['warmup'][-1])

    def test_original_gate_replay_in_memory(self):
        # Historical acceptance test only. Use the original attempt's trading date.
        # No ledger writes or timestamps are published.
        data = {s:pd.DataFrame.from_dict(bars,orient='index',columns=d.v.fw.COLUMNS)
                for s,bars in self.doc['provider'].items()}
        for f in data.values():
            f.index = pd.to_datetime(f.index)
        original = d.v.verified(d.v.REPORT)
        x = d.v.fw.advance(self.start,data,pd.Timestamp(original['stamp']),d.v.v76.archive_copy)
        self.assertEqual(x['last'],h.DAY)
        self.assertEqual(self.start['curve'],[])
        self.assertTrue(x['fills'])
        self.assertFalse(x['adjustments'])
        self.assertEqual(self.start['receipt'],v70_monitor.START_RECEIPT)

    def test_change_one_unit_or_price_rejected(self):
        for key in (0,4):
            p = deepcopy(self.doc['provider'])
            p[d.ASSETS[0]][h.DAY][key] += 1
            with self.assertRaises(ValueError):
                d.compare(p,self.raw)
        with self.assertRaises(ValueError):
            d.compare(self.doc['provider'],dict(self.raw,delivery=b'wrong'))

    def test_do_not_post_or_hide_timing(self):
        now = pd.Timestamp(self.doc['stamp'])
        with patch.object(v70_monitor,'publish',side_effect=AssertionError('Unexpected ledger write')):
            self.assertEqual(v74_view.guidance(self.start,now,True)[0],'Quotes verified')
            self.assertEqual(v74_view.guidance(self.start,now,False)[0],'Review off')
            self.assertEqual(v74_view.guidance(self.start,now.replace(hour=18),True)[0],'Batch pending')
            self.assertEqual(v74_view.guidance(self.start,now-pd.Timedelta(minutes=5),True)[0],'Close pending')
            self.assertEqual(v74_view.guidance(dict(last=h.DAY,curve=[{}]),now,True)[0],'Recorded '+h.DAY)

    def test_agreement_by_date(self):
        q = self.doc['verification']
        state = dict(observations=[dict(sources={h.DAY:q['sources']['primary']})])
        snapshot = dict(day=h.DAY,refs={k:q['sources'][k] for k in d.FILES},bars=q['etfs'])
        validation = [dict(check=d.v.verified(d.v.REPORT)['known'])]
        self.assertEqual(h.shared(state,[],validation),0)
        self.assertEqual(h.shared(state,[snapshot],validation),1)
        for k in d.FILES:
            bad = deepcopy(snapshot)
            bad['refs'][k]['sha256'] = 'changed'
            with self.assertRaises(ValueError):
                h.shared(state,[bad],validation)
        bad = deepcopy(snapshot)
        bad['bars'][0][5] += 1
        with self.assertRaises(ValueError):
            h.shared(state,[bad],validation)
        with patch.object(h,'fetch',return_value=(snapshot['bars'],snapshot['refs'])):
            h.source_check([snapshot])
            with self.assertRaises(ValueError):
                h.source_check([bad])

    def test_offline_dashboard(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'),patch('desk.v76_view.gap_view'), \
             patch('requests.get',side_effect=AssertionError('Unexpected network')):
            for study in ('v76','v77','v81'):
                app = AppTest.from_file(str(m.BASE/'main.py'),default_timeout=45)
                app.query_params['study'] = study
                app.run()
                self.assertFalse(app.exception,list(app.exception))
                self.assertFalse(app.error,list(app.error))
                self.assertTrue(any('12/12 Yahoo' in c.value for c in app.caption),study)
