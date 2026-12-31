import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd

from desk.v56 import Market, CAPITAL, SETTINGS
from desk.v57 import guard, Trial, evaluate, rebounds
from desk.v57_study import ROOT, PLAN, REPORT, MANIFEST, read_results


def trial(values=None, volume=1e7):
    prices = np.full((505,3),100.) if values is None else values
    frames = {s:pd.DataFrame(dict(Open=p,Close=p,Volume=volume),
                            index=pd.bdate_range('2019-01-01',periods=len(prices)))
              for s,p in zip(('ETF','A','B'),prices.T)}
    return Trial(Market(frames,'IN'))


class RecoveryTests(unittest.TestCase):
    def test_persistent_weakness_and_immediate_recovery(self):
        p = np.full((505,3),100.)
        p[270:286] = 85
        p[275:277,0] = 97
        g = guard(p)
        self.assertTrue((g[:279]==1).all())
        self.assertTrue((g[279:286]==.7).all())
        self.assertEqual(g[286],1.)
        self.assertEqual(trial(p).events.tolist(),[280,287])
        p[283,1:] = 105.
        self.assertEqual(guard(p)[283],1.)

    def test_spikes_and_future_data(self):
        p = np.full((505,3),100.)
        p[[270,275]] = 80
        a = trial(p)
        self.assertFalse(len(a.events))
        p[320:] = 65
        b = trial(p)
        np.testing.assert_array_equal(a.path[:320],b.path[:320])
        for method in ['V57','Drift','Reserve']:
            self.assertEqual(a.run(method,253,320,SETTINGS[0])[0],b.run(method,253,320,SETTINGS[0])[0])
        with self.assertRaises(ValueError):
            guard(np.zeros((505,3)))

    def test_trading_costs_and_cash_reserve(self):
        m = trial()
        for k in ['V57','Drift','Reserve']:
            x,nav = m.run(k,253,505,SETTINGS[0])
            self.assertEqual(x['fills'],2)
            self.assertLess(nav[-1],nav[-2])
            self.assertAlmostEqual(nav[-1]+x['fees'],CAPITAL)
            self.assertLess(m.run(k,253,505,SETTINGS[1])[0]['net'],x['net'])
        self.assertAlmostEqual(m.run('Reserve',253,505,SETTINGS[0])[0]['traded'],.8)
        self.assertEqual(m.run('Drift',253,505,SETTINGS[0])[0],m.run('V57',253,505,SETTINGS[0])[0])

    def test_entry_sized_before_execution(self):
        p = np.full((505,3),100.)
        p[253:,:] = 50.
        m = trial(p)
        self.assertEqual(m.run('V57',253,255,SETTINGS[0])[0]['traded'],.5)
        with self.assertRaises(ValueError):
            m.run('V57',252,400,SETTINGS[0])

    def test_limited_liquidity_and_reversals(self):
        m = trial(volume=100.)
        x,_ = m.run('V57',253,505,SETTINGS[0])
        self.assertTrue(x['over_cap'])
        self.assertEqual(x['fills'],10)
        self.assertEqual(x['residual'],2)
        self.assertFalse(evaluate(m,SETTINGS[-1])['passed'])
        p = np.full((505,3),100.)
        p[270:280] = 80.
        m = trial(p)
        first = m.run('V57',253,280,SETTINGS[0])[0]
        self.assertEqual(first['fills'],2)
        self.assertGreater(m.run('V57',253,281,SETTINGS[0])[0]['fills'],2)

    def test_recovery_boundaries(self):
        p = np.full((505,3),100.)
        for a in [270,300,380,480]:
            p[a:a+12] = 80
        m = trial(p)
        curves = {'V57':np.linspace(0,1,252).tolist()}
        r = rebounds(m,curves)
        self.assertEqual([x['start'] for x in r],[m.m.dates[283],m.m.dates[393]])
        self.assertEqual(r[0]['end'],m.m.dates[345])
        self.assertAlmostEqual(r[0]['V57'],(1+92/251)/(1+29/251)-1)

    @unittest.skipUnless(REPORT.exists(),'No V5.7 archive')
    def test_receipt_counts_and_verdict(self):
        self.assertLess(json.loads(PLAN.read_text())['created'],json.loads(MANIFEST.read_text())['created'])
        data = read_results()
        passed = []
        for panel in data['panels'].values():
            if panel['region']!='AX':
                passed.append(panel['passed'])
            if not panel['runs']:
                self.assertFalse(panel['passed'])
                continue
            self.assertEqual(len(panel['runs']),5)
            if panel['asof']:
                self.assertLess(panel['asof'],panel['dates'][0])
            self.assertEqual(panel['passed'],all(r['passed'] for r in panel['runs']))
            for r in panel['runs']:
                self.assertEqual(r['passed'],all(r['checks'].values()))
                for key,w in r['windows'].items():
                    self.assertEqual(int(key)*len(w['rows']),len(panel['dates']))
                    for b,c in w['counts'].items():
                        wins = [x['V57']['net']>x[b]['net'] for x in w['rows']]
                        lower = [x['V57']['dd']<x[b]['dd'] for x in w['rows']]
                        self.assertEqual(c,dict(wins=sum(wins),lower=sum(lower),
                                                both=sum(a and d for a,d in zip(wins,lower))))
        self.assertEqual(len(passed),4)
        self.assertEqual(data['passed'],all(passed))

    @unittest.skipUnless(REPORT.exists(),'No V5.7 archive')
    def test_view_only(self):
        from streamlit.testing.v1 import AppTest
        with patch('desk.v52_ui.worker') as worker, patch('desk.v52_ui.storage') as store:
            store.return_value.read.return_value = (None,None)
            app = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            app.segmented_control(key='v52_view').set_value('Results').run()
            app.radio(key='desk_study').set_value('V5.7 recovery').run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(len(app.get('plotly_chart')),1)
            app.radio(key='v57_chart').set_value('Drawdown').run()
            app.selectbox(key='v57_panel').set_value('US archive').run()
            app.selectbox(key='v57_length').set_value('252').run()
            app.selectbox(key='v57_scenario').set_value(3).run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertFalse(app.error)
            worker.return_value.enable.assert_not_called()
            worker.return_value.disable.assert_not_called()
            store.return_value.save.assert_not_called()
