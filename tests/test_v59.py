import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from desk.v56 import Market, CAPITAL, SETTINGS
from desk.v59 import Book,Trial,summary,capacity,evaluate,BENCHMARKS
from desk.v59_data import expanded_sec,quality_on
from desk.v59_study import ROOT,REPORT,PLAN,MANIFEST,read_results


def sample(volume=1e7,prices=None):
    prices = np.full((505,11),100.) if prices is None else prices
    frames = {str(i):pd.DataFrame(dict(Open=p,Close=p,Volume=volume),
                     index=pd.bdate_range('2019-01-01',periods=len(p))) for i,p in enumerate(prices.T)}
    return Trial(Market(frames,'IN'),list(frames)[1:],{})


class HybridTests(unittest.TestCase):
    def test_alternative_tags_and_dates(self):
        base = dict(form='10-K',fp='FY',end='2021-12-31',filed='2022-02-11',accn='one')
        tags = {}
        alt = 'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations'
        for k in ['Assets','ProfitLoss',alt]:
            tags[k] = {'units':{'USD':[dict(base,start='2021-01-01',val=25)]}}
        data = {'facts':{'us-gaap':tags}}
        rows = expanded_sec(data)
        self.assertEqual(rows[0]['tags']['cashflow'],alt)
        self.assertIsNone(quality_on(rows,'2022-02-11'))
        self.assertIsNotNone(quality_on(rows,'2022-02-12'))
        tags['NetIncomeLoss']={'units':{'USD':[dict(base,start='2021-01-01',val=12)]}}
        self.assertEqual(expanded_sec(data)[0]['profit'],12)
        tags[alt]['units']['USD'][0]['accn']='two'
        self.assertEqual(expanded_sec(data),[])
        tags[alt]['units']['USD'][0].update(accn='one',start='2021-01-04')
        self.assertEqual(expanded_sec(data),[])

    def test_reject_and_substitute_peer_before_buying(self):
        trial = sample()
        m = trial.m
        w = trial.choose(253,30000.,.01)
        self.assertAlmostEqual(w[0],.20)
        m.med[253,1]=1000
        w = trial.choose(253,30000.,.01)
        self.assertAlmostEqual(w[1],.20)
        m.med[253,2]=1000
        w = trial.choose(253,30000.,.01)
        self.assertEqual(w[0]+w[1],0.)
        self.assertAlmostEqual(w.sum(),.80)

    def test_no_leverage_and_no_market_timing(self):
        t=sample()
        b = t.selected(253,505,SETTINGS[0],30000.)
        self.assertTrue(all(delta>0 or i>=500 for i,j,delta,q,limit in b.orders))
        self.assertTrue(all(q<=limit//2 for i,j,delta,q,limit in b.orders if delta>0))
        self.assertAlmostEqual(b.nav[-1]+b.fees,30000.)
        self.assertEqual(b.q.sum(),0)
        self.assertGreaterEqual(b.cash,0)

    def test_capacity_falls_and_exit_starts_early(self):
        t=sample()
        m=t.m
        m.med[500:,1]=2000.
        b = t.selected(253,505,SETTINGS[0],30000.)
        self.assertEqual(b.q.sum(),0)
        self.assertGreaterEqual(len(b.exit_days),3)
        self.assertTrue(all(abs(delta)<=limit for i,j,delta,q,limit in b.orders))
        self.assertAlmostEqual(b.nav[-1]+b.fees,30000.)
        m.med[500:,1]=50.
        b = t.selected(253,505,SETTINGS[0],30000.)
        stats,_ = summary([b])
        self.assertFalse(stats['feasible'])
        self.assertIsNone(stats['net'])
        self.assertGreater(stats['residual'],0.)

    def test_caps_rechecked_and_no_forced_sale(self):
        t=sample()
        b=Book(t.m,SETTINGS[0],30000.,253,505)
        b.med[253,0]=2000.
        b.submit(253,np.full(10,.10),False)
        self.assertEqual(b.pending[0],10)
        b.med[254,0]=1000.
        self.assertEqual(b.fill(254,0,10),5)
        b.med[255,0]=100.
        b.submit(255,np.full(10,.10),False)
        self.assertEqual(b.pending[0],0)
        self.assertEqual(b.fill(255,0,10),0)
        self.assertEqual(capacity(199.9,.01),1)
        with self.assertRaises(ValueError):
            capacity(0,.01)

    def test_future_prices_and_volume_do_not_change_decisions(self):
        p=np.full((505,11),100.)
        a=sample(prices=p.copy())
        p[350:,1:]*=.4
        b=sample(prices=p)
        self.assertEqual(a.audit[:2],b.audit[:2])
        self.assertEqual(a.run(253,316,SETTINGS[0])[0],b.run(253,316,SETTINGS[0])[0])
        b.m.med[254:]=100
        np.testing.assert_array_equal(a.choose(253,30000.,.01),b.choose(253,30000.,.01))

    def test_costs_and_coverage(self):
        t=sample()
        base=evaluate(t,SETTINGS[0])
        self.assertFalse(base['checks']['Financial coverage'])
        high=t.run(253,505,SETTINGS[1])[0]
        for key,x in base['full'].items():
            self.assertTrue(x['feasible'])
            self.assertAlmostEqual(x['net']*CAPITAL,-x['fees'])
            self.assertLess(high[key]['net'],x['net'])
        self.assertEqual(len(base['windows']['63']['rows']),4)

    @unittest.skipUnless(REPORT.exists(),'No archived study')
    def test_evidence_and_windows(self):
        d=read_results()
        self.assertEqual(len(d['panels']),4)
        self.assertLess(json.loads(PLAN.read_text())['created'],json.loads(MANIFEST.read_text())['created'])
        self.assertEqual(d['passed'],all(x['passed'] for x in d['panels'].values()))
        for p in d['panels'].values():
            if not p['runs']:
                self.assertFalse(p['passed'])
                continue
            self.assertEqual(len(p['runs']),5)
            for signal in p['audit']:
                for stock in signal['stocks']:
                    if stock['available']:
                        self.assertLess(stock['available'],signal['signal'])
            for r in p['runs']:
                self.assertEqual(r['passed'],all(r['checks'].values()))
                for t,j,delta,limit in r['full']['V59']['exits']:
                    self.assertLessEqual(abs(delta),limit)
                for k,window in r['windows'].items():
                    rows=window['rows']
                    self.assertEqual(len(rows)*int(k),len(p['dates']))
                    for b in BENCHMARKS:
                        count=window['counts'][b]
                        valid=[x for x in rows if x['V59']['feasible'] and x[b]['feasible']]
                        wins=[x for x in valid if x['V59']['net']>x[b]['net']]
                        self.assertEqual(count['invalid'],len(rows)-len(valid))
                        self.assertEqual(count['wins'],len(wins))
                        self.assertEqual(count['both'],sum(x['V59']['dd']<x[b]['dd'] for x in wins))

    @unittest.skipUnless(REPORT.exists(),'No archived study')
    def test_view_only(self):
        from streamlit.testing.v1 import AppTest
        with patch('desk.v52_ui.worker') as worker,patch('desk.v52_ui.storage') as db:
            db.return_value.read.return_value=(None,None)
            a=AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            a.segmented_control(key='v52_view').set_value('Results').run()
            a.radio(key='desk_study').set_value('V5.9 index and stocks').run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.get('plotly_chart')),1)
            a.radio(key='v59_chart').set_value('Drawdown').run()
            a.selectbox(key='v59_panel').set_value('US G').run()
            a.selectbox(key='v59_length').set_value('252').run()
            a.selectbox(key='v59_scenario').set_value(3).run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertFalse(a.error)
            worker.return_value.enable.assert_not_called()
            worker.return_value.disable.assert_not_called()
            db.return_value.save.assert_not_called()
