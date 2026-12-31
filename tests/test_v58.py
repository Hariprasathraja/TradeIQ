import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk.v56 import Market, SETTINGS, CAPITAL
from desk.v58_data import annual_india, annual_sec
from desk.v58 import Trial, quality_on, allocate, severe, evaluate, BENCHMARKS
from desk.v58_study import ROOT, PLAN, MANIFEST, REPORT, read_results


def synthetic(returns=None,volume=1e7):
    prices = np.full((505,11),100.) if returns is None else returns
    frames = {str(i):pd.DataFrame(dict(Open=p,Close=p,Volume=volume),
              index=pd.bdate_range('2020-01-01',periods=len(p))) for i,p in enumerate(prices.T)}
    return Trial(Market(frames,'IN'),list(frames)[1:],{})


def record(year=2019):
    return dict(end=f'{year}-03-31',available=f'{year+1}-03-31',
                assets=100.,profit=12.,cashflow=15.)


class QualityTests(unittest.TestCase):
    def test_fiscal_dates_are_not_publication_dates(self):
        r = [record(),record(2020)]
        self.assertIsNone(quality_on(r,'2020-03-31'))
        self.assertEqual(quality_on(r,'2020-04-01'),r[0])
        self.assertEqual(quality_on(r,'2021-03-31'),r[0])
        self.assertEqual(quality_on(r,'2021-04-01'),r[1])
        self.assertIsNone(quality_on(r,'2024-01-01'))
        self.assertIsNone(quality_on([dict(record(),assets=-5)],'2020-04-01'))

    def test_sec_same_accession_only(self):
        base = dict(form='10-K',fp='FY',end='2020-12-31',filed='2021-02-15',accn='one')
        tags = {}
        for tag in ['Assets','NetIncomeLoss','NetCashProvidedByUsedInOperatingActivities']:
            tags[tag] = {'units':{'USD':[dict(base,start='2020-01-01',val=20),
                dict(base,start='2019-01-01',end='2019-12-31',val=80)]}}
        company = {'facts':{'us-gaap':tags}}
        self.assertEqual(len(annual_sec(company)),1)
        self.assertEqual(annual_sec(company)[0]['available'],'2021-02-15')
        tags['Assets']['units']['USD'][0]['accn']='other'
        self.assertEqual(annual_sec(company),[])

    def test_march_only_no_ttm_and_full_delay(self):
        html = ''
        for section,row,value in [('profit-loss','Net Profit+','35'),
                                  ('cash-flow','Cash from Operating Activity+','41'),
                                  ('balance-sheet','Total Assets','1,200')]:
            html += (f'<div id="{section}"><table><thead><tr><th></th><th>Mar 2021</th>'
                     f'<th>TTM</th></tr></thead><tbody><tr><td>{row}</td><td>{value}</td>'
                     '<td>999</td></tr></tbody></table></div>')
        self.assertEqual(annual_india(html),[dict(end='2021-03-31',available='2022-03-31',
                         profit=35,assets=1200,cashflow=41)])

    def test_pairs_and_matched_volatility(self):
        rng = np.random.default_rng(309)
        p = np.exp(rng.normal(0,.015,(253,12)).cumsum(0))
        rows = [dict(record(),profit=j,cashflow=j+1) for j in range(12)]
        w,match,info = allocate(p,rows)
        self.assertLessEqual(w.max(),.1400001)
        self.assertGreater(w.min(),0)
        self.assertLessEqual(w.sum(),1.000001)
        self.assertLessEqual(match,1.)
        r = p[-126:]/p[-127:-1]-1
        self.assertAlmostEqual((r@w).std(),(r.mean(axis=1)*match).std(),places=10)
        self.assertEqual(info['quality'][0],0.)
        self.assertEqual(info['quality'][-1],1.)
        base = np.full((253,12),100.)
        neutral = allocate(base,[None]*12)
        np.testing.assert_allclose(neutral[0],1/12)
        tilted = allocate(base,rows)[0]
        self.assertGreater(tilted[1],tilted[0])
        np.testing.assert_allclose(allocate(base,rows,False)[0],1/12)

    def test_guard_requires_both_drawdown_and_weakness(self):
        prices = np.full((300,3),100.)
        prices[260:,0] = 81.
        prices[270:,0] = 78.
        weak = np.ones(300)
        weak[255:266] = weak[275:280] = .70
        path = severe(prices,weak)
        np.testing.assert_equal(path[:275],1.)
        np.testing.assert_equal(path[275:280],.8)
        np.testing.assert_equal(path[280:],1.)

    def test_future_prices_do_not_change_current_orders(self):
        p = np.full((505,11),100.)
        a = synthetic(p.copy())
        p[320:] *= .6
        b = synthetic(p)
        self.assertEqual(a.audit[:2],b.audit[:2])
        np.testing.assert_array_equal(a.path[:320],b.path[:320])
        for key in ['V58','Matched','Price','Unguarded']:
            self.assertEqual(a.run(key,253,320,SETTINGS[0])[0],b.run(key,253,320,SETTINGS[0])[0])

    def test_fees_and_coverage_gate(self):
        trial = synthetic()
        base,nav = trial.run('V58',253,505,SETTINGS[0])
        stress,_ = trial.run('V58',253,505,SETTINGS[1])
        self.assertLess(stress['net'],base['net'])
        self.assertAlmostEqual(nav[-1]+base['fees'],CAPITAL)
        self.assertEqual(base,trial.run('Matched',253,505,SETTINGS[0])[0])
        self.assertFalse(evaluate(trial,SETTINGS[0])['checks']['Financial coverage'])
        thin = synthetic(volume=100)
        x = thin.run('V58',253,505,SETTINGS[0])[0]
        self.assertTrue(x['over_cap'])
        self.assertEqual(x['residual'],10)

    @unittest.skipUnless(REPORT.exists(),'No V5.8 archive')
    def test_holdout_receipts_and_counts(self):
        data = read_results()
        self.assertLess(json.loads(PLAN.read_text())['created'],json.loads(MANIFEST.read_text())['created'])
        self.assertEqual(len(data['panels']),4)
        self.assertEqual(data['passed'],all(p['passed'] for p in data['panels'].values()))
        for p in data['panels'].values():
            if not p['runs']:
                self.assertFalse(p['passed'])
                continue
            self.assertEqual(len(p['runs']),5)
            self.assertEqual(len(p['audit']),p['years']*4)
            for a in p['audit']:
                self.assertLess(a['signal'],a['execution'])
                for s in a['stocks']:
                    if s['available']:
                        self.assertLess(s['available'],a['signal'])
                    if p['region']=='US' and s['end']:
                        self.assertTrue(s['accession'])
            for run in p['runs']:
                self.assertEqual(run['passed'],all(run['checks'].values()))
                for n,w in run['windows'].items():
                    self.assertEqual(len(w['rows'])*int(n),len(p['dates']))
                    for key in BENCHMARKS:
                        wins = [r['V58']['net']>r[key]['net'] for r in w['rows']]
                        lower = [r['V58']['dd']<r[key]['dd'] for r in w['rows']]
                        self.assertEqual(w['counts'][key],dict(wins=sum(wins),lower=sum(lower),
                              both=sum(a and b for a,b in zip(wins,lower))))

    @unittest.skipUnless(REPORT.exists(),'No V5.8 archive')
    def test_ui_cannot_trade(self):
        from streamlit.testing.v1 import AppTest
        with patch('desk.v52_ui.worker') as worker, patch('desk.v52_ui.storage') as store:
            store.return_value.read.return_value = (None,None)
            a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            a.segmented_control(key='v52_view').set_value('Results').run()
            a.radio(key='desk_study').set_value('V5.8 stock selection').run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.get('plotly_chart')),1)
            a.radio(key='v58_chart').set_value('Drawdown').run()
            a.selectbox(key='v58_panel').set_value('US E').run()
            a.selectbox(key='v58_length').set_value('252').run()
            a.selectbox(key='v58_scenario').set_value(3).run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertFalse(a.error)
            worker.return_value.enable.assert_not_called()
            worker.return_value.disable.assert_not_called()
            store.return_value.save.assert_not_called()
