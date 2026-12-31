from copy import deepcopy
from io import StringIO
import json
from unittest import TestCase
import numpy as np
import pandas as pd
from desk import v74 as v, v74_extra, v74_view as view, v73_plan
from desk.v70_forward import START, FIRST


class FilterTests(TestCase):
    def history(self,n):
        r = np.r_[np.full(n,-.01),np.full(126-n,.01)]
        def frame(a):
            return pd.DataFrame({'Close':np.cumprod(np.r_[100.,1+a])})
        return {v.INDEX:frame(r),'tie':frame(r),'better':frame(r*.5),'worse':frame(r*2)}

    def test_keep_strict_only(self):
        n,a = v.downside(self.history(20),['tie','better','worse'])
        self.assertEqual(n,20)
        self.assertEqual([r['keep'] for r in a],[False,True,False])
        self.assertAlmostEqual(a[1]['edge'],.005)
        for n in [19,0]:
            self.assertFalse(v.downside(self.history(n),['better'])[1][0]['keep'])

    def test_reject_bad_dates_or_quotes(self):
        h = self.history(40)
        h['tie'].index += 1
        with self.assertRaises(ValueError):
            v.downside(h,['tie'])
        h['better'].iloc[3,0] = np.nan
        with self.assertRaises(ValueError):
            v.downside(h,['better'])

    def test_risk_includes_first_loss(self):
        r = v.risk([-.1,-.1])
        self.assertAlmostEqual(r['downside'],.1*np.sqrt(126))
        self.assertAlmostEqual(r['sortino'],-np.sqrt(126))
        self.assertIsNone(v.risk([0.,.01])['sortino'])
        for path in [[],[-1],[np.nan]]:
            with self.assertRaises(ValueError):
                v.risk(path)

    def test_future_cannot_change_filter(self):
        dates = pd.bdate_range('2022-01-01',periods=383)
        data = {}
        names = list('abcdefghij')
        for i,k in enumerate([v.INDEX,v.GOLD,*names]):
            p = np.cumprod(1+np.tile([-.01+.0005*i,.009+.001*i],192)[:383])*100
            data[k] = pd.DataFrame(dict(Open=p,Close=p,Low=p,High=p,Volume=2e6),index=dates)
        def run():
            return v.window(data,names,dates[:131],dates[131:])
        before = run()
        self.assertTrue(before['selected']['Filter'])
        data[names[-1]].iloc[150:,:4] *= .9
        after = run()
        self.assertEqual(before['audit'],after['audit'])
        self.assertEqual(before['selected'],after['selected'])
        self.assertNotEqual(before['runs'][0]['curves']['Filter'],after['runs'][0]['curves']['Filter'])


        data[names[-1]].iloc[150:,:4] *= .5
        broken = run()
        self.assertEqual(before['selected'],broken['selected'])
        self.assertIn('Price discontinuity',broken['errors']['Filter'])
        self.assertNotIn('Filter',broken['runs'][0]['curves'])


class ObservationTests(TestCase):
    def test_guidance(self):
        x = dict(curve=[],last=START)
        def status(day,active=True):
            return view.guidance(x,pd.Timestamp(day,tz='Asia/Kolkata'),active)[0]
        self.assertEqual(status('2026-12-27 18:00'),'Review on')
        self.assertEqual(status(FIRST+' 16:59'),'Review on')
        self.assertEqual(status(FIRST+' 17:00'),'Close pending')
        self.assertEqual(status(FIRST+' 17:00',False),'Review off')
        self.assertEqual(view.paper_rows(x),[])
        x.update(last=FIRST,curve=[{}])
        self.assertEqual(status(FIRST+' 17:01'),'Recorded '+FIRST)

    def test_checkpoint_is_frozen_and_late_is_visible(self):
        row = dict(date=FIRST,late=False,values=dict(
            V70=dict(valid=True,ret=-.01,dd=.01),Matched=dict(valid=True,ret=-.02,dd=.02)))
        x = dict(curve=[deepcopy(row) for _ in range(22)])
        x['curve'][-1]['late'] = True
        before = deepcopy(x)
        a,b = view.paper_rows(x)
        self.assertEqual(a['Sessions'],21)
        self.assertEqual(a['Record'],'On time')
        self.assertAlmostEqual(a['Net gap (pp)'],1.)
        self.assertAlmostEqual(a['Drawdown saved (pp)'],1.)
        self.assertIsNotNone(a['V7.0 Sortino'])
        self.assertEqual(b['Record'],'Includes late data')
        self.assertEqual(before,x)
        x['curve'][-1]['values']['Matched']['valid'] = False
        self.assertIsNone(view.paper_rows(x)[-1]['Net gap (pp)'])


class StudyTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = v.read()
        cls.extra = v74_extra.read()
        cls.expanded = {**cls.doc['New'],**cls.extra['windows']}

    def test_isolated_roster(self):
        def issuers(plan):
            return [m['isin'][:7] for c in json.loads(plan.read_text())['lists'].values()
                    for m in c['members']]
        fresh = issuers(v.PLAN)
        self.assertEqual(len(fresh),80)
        self.assertEqual(len(set(fresh)),80)
        self.assertFalse(set(fresh)&set(issuers(v73_plan.PLAN)))

    def test_missing_and_ties_never_promote(self):
        self.assertEqual(v.summary(self.doc['New'])['invalid'],4)
        self.assertEqual(v.summary(self.doc['New'])['both'],0)
        self.assertFalse(self.doc['passed'])
        self.assertFalse(self.extra['eligible'])
        self.assertFalse(v.qualifies(self.expanded))
        c = v.summary(self.expanded)
        self.assertEqual((c['invalid'],c['higher'],c['lower'],c['both'],c['ties']),(2,2,1,1,1))
        self.assertEqual(v.summary(self.expanded,0,'ETF')['both'],3)
        self.assertEqual(v.summary(self.expanded,2,'ETF')['both'],2)

    def test_all_attributions_and_no_backfill(self):
        for w in [self.expanded,self.doc['Prior'],self.doc['Crash']]:
            for x in w.values():
                if x['issues']:
                    continue
                self.assertTrue(set(x['selected']['Filter'])<=set(x['selected']['Trend']))
                for run in x['runs']:
                    f = run['full']
                    for key in ['Filter','Trend']:
                        a = f[key].get('attribution')
                        if a:
                            self.assertAlmostEqual(a['delta'],a['stock']+a['index']+a['costs'])
                            self.assertAlmostEqual(a['delta'],v.CAPITAL*(f[key]['net']-f['Matched']['net']))
                            if not x['selected'][key]:
                                self.assertEqual(run['curves'][key],run['curves']['Matched'])

    def test_complete_export(self):
        table = pd.read_csv(StringIO(view.export(self.expanded)))
        self.assertEqual(len(table),8*4*4)
        self.assertIn('delta',table)
        self.assertIn('sortino',table)
        self.assertTrue(table.issues.str.contains('OCCL').any())
