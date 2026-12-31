import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd

from desk.v56 import CAPITAL, Market, SETTINGS, signals, fee, evaluate
from desk.v56_study import ROOT, PLAN, MANIFEST, REPORT, clean, COLUMNS
from desk.v56_view import read_results


def flat(volume=1e6):
    return {s:pd.DataFrame({'Close':100., 'Open':100., 'Volume':volume},
                           index=pd.bdate_range('2010-01-01', periods=505))
            for s in ['ETF','A','B']}


class DiversifiedTest(unittest.TestCase):
    def test_no_future_signal_and_sector_budget(self):
        p = np.exp(np.random.default_rng(8).normal(0, .017, (505, 12)).cumsum(0))
        before = signals(p)
        p[310:, :4] *= 10
        after = signals(p)
        for key in before:
            np.testing.assert_array_equal(before[key][:310], after[key][:310])
        w = before['Selection'][252:]
        np.testing.assert_allclose(w.reshape(-1,6,2).sum(axis=2), 1/6)
        self.assertTrue((before['Protected'] <= before['Selection']).all())
        self.assertTrue((before['Protected'] >= 0).all())

    def test_breadth_and_volatility_limits(self):
        p = np.linspace(100,80,253)[:,None] * np.ones((1,2))
        self.assertAlmostEqual(signals(p)['Protected'][-1].sum(), .65)
        p[::2] *= 1.12
        self.assertLess(signals(p)['Protected'][-1].sum(),.2)
        with self.assertRaises(ValueError):
            signals(p[:, :1])

    def test_first_order_frozen_before_open(self):
        f = flat()
        for frame in f.values():
            frame.iloc[253:,:2] = 50.
        m = Market(f,'IN')
        x, _ = m.run('Protected',253,255,SETTINGS[0])
        self.assertEqual(x['traded'],.5)
        self.assertEqual(x['fills'],2)
        self.assertAlmostEqual(-x['net']*CAPITAL, x['fees'], places=6)
        self.assertAlmostEqual(x['dd'], -x['net'])

    def test_volume_is_lagged_and_orders_expire(self):
        f = flat(100.)
        for frame in f.values():
            frame.iloc[253,2] = 1e9
        x,_ = Market(f,'IN').run('Protected',253,274,SETTINGS[0])
        self.assertEqual(x['fills'],10)
        self.assertEqual(x['residual'],2)
        self.assertTrue(x['over_cap'])
        self.assertEqual(x['traded'],.01)
        self.assertFalse(evaluate(Market(f,'IN'), SETTINGS[-1])['passed'])

    def test_exit_charges_and_stress(self):
        self.assertGreater(fee(100,100,1e6,False,1,'IN'), fee(100,100,1e6,False,1,'IN',True))
        for region in ['US','IN']:
            m = Market(flat(),region)
            for method in ['Protected','Selection','Basket','ETF']:
                a, nav = m.run(method,253,505,SETTINGS[0])
                b, _ = m.run(method,253,505,SETTINGS[1])
                self.assertGreater(nav[-2],nav[-1])
                self.assertAlmostEqual(nav[-1]+a['fees'], CAPITAL)
                self.assertLess(b['net'], a['net'])

    def test_data_checks(self):
        f = pd.DataFrame(100.,index=pd.bdate_range('2020-01-01',periods=300), columns=COLUMNS)
        end = str(f.index[-1].date())
        with self.assertRaises(ValueError):
            clean(f.iloc[:-1], end)
        f.iloc[50,:] *= 1.5
        with self.assertRaises(ValueError):
            clean(f,end)
        frames = flat()
        frames['A'] = frames['A'].iloc[:-1]
        with self.assertRaises(ValueError):
            Market(frames,'IN')

    @unittest.skipUnless(REPORT.exists(), 'No archive')
    def test_archive_and_gate(self):
        self.assertLess(json.loads(PLAN.read_text())['created'],json.loads(MANIFEST.read_text())['created'])
        data = read_results()
        self.assertEqual(len(data['panels']),4)
        outcomes = []
        for p in data['panels'].values():
            self.assertEqual(len(p['runs']),5)
            for run in p['runs']:
                full = run['full']
                v = full['Protected']
                ok = v['net']>0 and not v['over_cap']
                for key in ['Basket','ETF']:
                    ok &= v['net']>full[key]['net'] and v['dd']<full[key]['dd']
                    for length, group in run['windows'].items():
                        rows = group['rows']
                        self.assertEqual(len(rows)*int(length),len(p['dates']))
                        wins = both = 0
                        for row in rows:
                            ok &= not row['Protected']['over_cap']
                            win = row['Protected']['net']>row[key]['net']
                            wins += win
                            both += win and row['Protected']['dd']<row[key]['dd']
                        self.assertEqual((wins,both),(group['counts'][key]['wins'],group['counts'][key]['both']))
                        ok &= wins*5>=3*len(rows) and both*2>=len(rows)
                self.assertEqual(ok,run['passed'])
                outcomes.append(ok)
        self.assertEqual(all(outcomes),data['passed'])

    @unittest.skipUnless(REPORT.exists(), 'No archive')
    def test_dashboard_is_read_only(self):
        from streamlit.testing.v1 import AppTest
        with patch('desk.v52_ui.worker') as worker, patch('desk.v52_ui.storage') as store:
            store.return_value.read.return_value = (None,None)
            a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            a.segmented_control(key='v52_view').set_value('Results').run()
            a.radio(key='desk_study').set_value('V5.6 diversified equity').run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[0].value),4)
            self.assertEqual(len(a.get('plotly_chart')),1)
            a.radio(key='v56_chart').set_value('Drawdown').run()
            a.selectbox(key='v56_panel').set_value('US B').run()
            a.selectbox(key='v56_length').set_value('252').run()
            a.selectbox(key='v56_scenario').set_value(3).run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[-1].value),18)
            worker.return_value.enable.assert_not_called()
            worker.return_value.disable.assert_not_called()
            store.return_value.save.assert_not_called()
