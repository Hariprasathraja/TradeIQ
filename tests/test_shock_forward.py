from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import shock_forward as s, shock_forward_view as ui, year_end_history as y, shock_study as q


class Research(TestCase):
    def test_frozen_registration(self):
        doc = s.locked()
        self.assertEqual(s.DAYS[:2],['2026-12-30','2026-12-31'])
        self.assertEqual(s.DAYS[-1],'2027-01-29')
        self.assertEqual(doc['anchor'],s.source.read()[0]['receipt'])
        with patch('desk.shock_forward_lock.PIN','bad'):
            with self.assertRaises(ValueError):
                s.locked()

    def test_history(self):
        dates,bars = y.inputs()
        for p in q.load(q.RESULT)['primary']:
            start = dates.index(p['start'])-1
            h = bars[start-232:start]
            x = None
            for n,day in enumerate(s.DAYS):
                b = bars[start+n]
                x = s.step(h,x,n,day,b)
                h.append(b)
                for mode,books in x.items():
                    for fill in books[s.NAME]['fills']:
                        self.assertLess(fill['signal'],fill['day'])
            for mode in s.e.MODES:
                expected = p['cases'][mode]['21'][s.NAME]
                for k in ('net','dd','fees','valid','count'):
                    self.assertAlmostEqual(x[mode][s.NAME][k],expected[k])

    def test_no_backdated_fills_or_mutation(self):
        src = s.source.read()[:1]
        plan = s.locked()
        h = s.source.locked()[0]['warmup']
        self.assertFalse(s.compare(plan,h,src)['rows'])
        bars = [[b[4]]*5+[b[5]] for b in src[0]['bars']]
        for day in s.DAYS[:2]:
            src.append(dict(day=day,receipt=day,late=False,stamp=day+'T17:05:00+05:30',bars=bars))
        before = deepcopy(src)
        r = s.compare(plan,h,src)
        self.assertEqual(before,src)
        self.assertEqual(r['decision'],'Pending')
        for mode in s.e.MODES:
            first = r['rows'][0]['values'][mode][s.NAME]
            self.assertFalse(first['fills'])
            self.assertFalse(any(first['held']))
            self.assertTrue(r['rows'][1]['values'][mode][s.NAME]['fills'])
        self.assertEqual(len(ui.table(r['rows'][1])),10)
        with self.assertRaises(ValueError):
            s.compare(plan,h,[src[0],src[2]])
        with self.assertRaises(ValueError):
            s.compare(dict(plan,anchor='wrong'),h,src)
        src[1]['stamp']=plan['created']
        with self.assertRaises(ValueError):
            s.compare(plan,h,src)

    def test_strict_result(self):
        books={m:{k:dict(valid=True,net=.09 if k==s.NAME else .07,dd=.02 if k==s.NAME else .03)
                  for k in ui.LABELS} for m in s.e.MODES}
        rows=[dict(late=False,values=books) for _ in range(22)]
        self.assertEqual(s.result(rows[:-1]),'Pending')
        self.assertIn('Criteria met',s.result(rows))
        books['Double costs'][s.e.strategy.MIX]['dd']=.02
        self.assertEqual(s.result(rows),'Criteria missed')
        books['Base'][s.NAME]['valid']=False
        self.assertEqual(s.result(rows),'Invalid fills')
        rows[1]['late']=True
        self.assertEqual(s.result(rows),'Late evidence')

    def test_dashboard_is_read_only(self):
        with patch('requests.get',side_effect=AssertionError('network')), \
             patch.object(s.source,'once',side_effect=AssertionError('paper write')):
            app=AppTest.from_string('from desk.shock_forward_view import panel\npanel()',default_timeout=30).run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(len(app.get('download_button')),1)
            self.assertTrue(any('V8.1 stays frozen' in e.label for e in app.expander))
