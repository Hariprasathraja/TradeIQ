import json
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from desk import v61
from desk.v60 import ETF, PANELS, GROUPS, CAPITAL, advance, verify
if __package__:
    from . import test_v60 as base
else:
    import test_v60 as base


class ExecutionChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base.ShadowTest.setUpClass()
        cls.fixture = base.ShadowTest()
        f = cls.fixture
        cls.state = f.first
        cls.report = v61.build(f.first,f.sample(0),f.meta,f.facts,f.stamp(0),'test')

    def test_launch_no_side_effects(self):
        verify(self.state)
        self.assertEqual(self.state['sessions'],0)
        self.assertTrue(self.report['history_match'])
        for key in PANELS:
            self.assertFalse(self.state['panels'][key]['fills'])
            cases = self.report['panels'][key]
            self.assertEqual(len(cases),6)
            for group in cases.values():
                self.assertEqual(set(group),set(GROUPS))
                for v in group.values():
                    self.assertGreaterEqual(v['cash'],0)
                    self.assertAlmostEqual(v['cash']+v['bought']+v['entry'],CAPITAL)
                    self.assertGreater(v['entry'],0)
                    self.assertGreater(v['exit'],0)
                    self.assertLessEqual(v['filled'],1+1e-10)
            self.assertTrue(cases['Up 2%']['Buy and hold']['short'])
            self.assertGreater(cases['Double costs']['V5.9']['entry'],cases['Flat']['V5.9']['entry'])

    def test_exact_flat_open_parity(self):
        f = self.fixture
        data = f.sample(1)
        for df in data.values():
            for col in ('Open','High','Low','Close'):
                df.loc[df.index[-1],col] = df.Close.iloc[-2]
        one = advance(data,f.meta,f.facts,f.stamp(1),self.state)
        for key,panel in one['panels'].items():
            for label,x in panel['curve'][0]['values'].items():
                sim = self.report['panels'][key]['Flat'][label]
                self.assertAlmostEqual(x['fees'],sim['entry'])
                self.assertAlmostEqual(x['exit'],sim['exit'])
                self.assertAlmostEqual(x['net'],sim['cash']+sim['bought']-sim['exit'])

    def test_mismatch_and_no_future_data(self):
        f = self.fixture
        for error in ('price','date','late','orders'):
            data = f.sample(int(error=='date'))
            stamp = f.stamp(int(error=='late'))
            if error=='price':
                data[ETF].loc[data[ETF].index[-1],'Close'] *= 1.001
            if error=='orders':
                data[ETF]['Volume'] = 1000.
            with self.subTest(error=error),self.assertRaises(ValueError):
                v61.build(self.state,data,f.meta,f.facts,stamp,'test')

    def test_receipt_and_binding(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'launch.json'
            path.write_text(json.dumps(self.report))
            self.assertEqual(v61.read(self.fixture.move(2),path),self.report)
            stale = deepcopy(self.state)
            stale['opened'] = 'another trial'
            with self.assertRaises(ValueError):
                v61.read(stale,path)
            broken = deepcopy(self.report)
            broken['history_match'] = False
            path.write_text(json.dumps(broken))
            with self.assertRaises(ValueError):
                v61.read(self.state,path)

    def test_attribution_does_not_double_count(self):
        self.assertEqual(v61.attribution(self.state['panels'][PANELS[0]]),[])
        for panel in self.fixture.move(21)['panels'].values():
            values = panel['curve'][-1]['values']
            a = values['V5.9']
            for r in v61.attribution(panel):
                b = values[r['benchmark']]
                self.assertAlmostEqual(r['before']+r['cost_effect'],a['net']-b['net'])
                self.assertAlmostEqual(r['net'],CAPITAL*(a['ret']-b['ret']))
                self.assertAlmostEqual(r['dd_advantage'],b['dd']-a['dd'])
            values['V5.9']['net'] += 1
            with self.assertRaises(ValueError):
                v61.attribution(panel)

    def test_view_pre_and_post(self):
        src = """from desk.v61_view import view
import streamlit as st
view(st.session_state['trial'],'India G')"""
        with patch('desk.v61_view.read',return_value=self.report):
            a = AppTest.from_string(src,default_timeout=30)
            a.session_state['trial'] = self.state
            a.run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[0].value),6)
            a.session_state['trial'] = self.fixture.move(2)
            a.radio(key='v61_scenario').set_value('Passive 70/30').run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[0].value),2)
            self.assertEqual(len(a.dataframe[1].value),6)
