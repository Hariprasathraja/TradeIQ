from copy import deepcopy
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd
from desk import v75 as v, v75_plan as plan, v75_extra as extra, v75_view as view, v75_quotes as q
from desk.v70_forward import FIRST, START, FIELDS, COLUMNS


class Signal(TestCase):
    def test_six_intervals_cap_and_ties(self):
        names = list('ABCD')
        endpoints = {v.INDEX:[0]*6,'A':[1]*4+[0,0],'B':[1]*4+[-1,0],
                     'C':[1]*5+[0],'D':[1]*3+[0]*3}
        h = {s:pd.DataFrame({'Close':np.interp(np.arange(127),np.arange(0,127,21),
                np.cumprod([100,*[1+a*.01 for a in z]]))}) for s,z in endpoints.items()}
        with patch.object(v.v72,'decide',return_value={'selected':{'Trend':names}}), patch.object(
            v.v74,'downside',return_value=(40,[dict(symbol=s,keep=True) for s in names])):
            picks,scores = v.decide(h,names)
        self.assertEqual([r['wins'] for r in scores],[4,4,5,3])
        self.assertEqual(picks['Focus'],['C','A'])
        self.assertEqual(picks['Cap'],['A','B'])

    def test_no_lookahead(self):
        dates = pd.bdate_range('2021-01-01',periods=383)
        names = list('abcdefghij')
        data = {}
        for i,s in enumerate([v.INDEX,v.GOLD,*names]):
            p = 100*np.cumprod(1+np.tile([-.01+.0005*i,.009+.001*i],192)[:383])
            data[s]=pd.DataFrame(dict(Open=p,High=p,Low=p,Close=p,Volume=2e6),index=dates)
        def run():
            return v.window(data,names,dates[:131],dates[131:])
        a = run()
        self.assertEqual(len(a['selected']['Focus']),2)
        data[a['selected']['Focus'][0]].iloc[160:,:4] *= .9
        b = run()
        self.assertEqual(a['selected'],b['selected'])
        self.assertEqual(a['audit'],b['audit'])
        self.assertNotEqual(a['runs'][0]['curves']['Focus'],b['runs'][0]['curves']['Focus'])
        data.pop('a')
        absent = run()
        self.assertFalse(absent['runs'][0]['full']['Focus']['feasible'])
        self.assertIn('Matched',absent['runs'][0]['curves'])


class Diagnostics(TestCase):
    def setUp(self):
        self.x = dict(last=START,curve=[],ids={'X.NS':'ABC'},history={'X.NS':[[10,11,9,10,800]]})
        self.day = pd.Timestamp(FIRST)
        self.frame = pd.DataFrame([[10,11,9,10,1000,10,'ABC']],index=['X'],
                                  columns=FIELDS+['PrvsClsgPric','ISIN'])
        self.provider = {'X.NS':pd.DataFrame([[10,11,9,10,800],[10,11,9,10,1000]],
                                              index=pd.to_datetime([START,FIRST]),columns=COLUMNS)}

    def status(self):
        return q.compare(self.x,self.day,self.frame,self.provider)[0]['Status']

    def test_one_share_difference_matters(self):
        self.assertEqual(self.status(),'Matched')
        before = deepcopy(self.x)
        self.provider['X.NS'].loc[self.day,'Volume'] -= 1
        self.assertEqual(self.status(),'Volume conflict')
        self.assertEqual(before,self.x)
        self.assertEqual(self.provider['X.NS'].loc[self.day,'Volume'],999)
        self.assertEqual(self.frame.TtlTradgVol.iloc[0],1000)

    def test_price_mismatch_missing_or_unverified(self):
        self.provider['X.NS'].loc[self.day,'High'] += 1
        self.assertEqual(self.status(),'Price conflict')
        self.provider.clear()
        self.assertEqual(self.status(),'Missing data')
        self.frame.loc['X','ISIN']='XYZ'
        with self.assertRaises(ValueError):
            self.status()

    def test_pending_calendar(self):
        def day(t):
            return q.pending(self.x,pd.Timestamp(t,tz='Asia/Kolkata'))
        self.assertIsNone(day(FIRST+' 16:59'))
        self.assertEqual(day(FIRST+' 17:00'),self.day)
        self.assertEqual(day('2026-12-29 18:00'),self.day)
        self.x['last']=FIRST
        self.assertIsNone(day(FIRST+' 18:00'))


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=v.read()
        cls.w=cls.doc['windows']
        cls.expanded={**cls.w,**extra.read()['windows']}

    def test_disjoint_issuers(self):
        def codes(p):
            return {m['isin'][:7] for c in json.loads(p.read_text())['lists'].values() for m in c['members']}
        new=codes(plan.PLAN)
        self.assertEqual(len(new),110)
        self.assertFalse(new & (codes(plan.last.PLAN)|codes(plan.prior.PLAN)))

    def test_denominators_and_missing(self):
        self.assertEqual(v.summary(self.w,0,'Matched','Focus')['invalid'],6)
        self.assertFalse(self.doc['passed'])
        self.assertFalse(v.qualifies(self.expanded))
        r=v.summary(self.expanded,0,'Matched','Focus')
        self.assertEqual([r[k] for k in ['total','higher','lower','both','ties','invalid']],[11,3,3,2,2,2])
        self.assertEqual(v.summary(self.expanded,0,'ETF','Focus')['both'],4)

    def test_reconciling_attribution_and_ties(self):
        for x in self.expanded.values():
            if x['issues']:
                continue
            self.assertLessEqual(len(x['selected']['Focus']),2)
            self.assertTrue(set(x['selected']['Focus'])<=set(x['selected']['Filter']))
            for r in x['runs']:
                focus = r['full']['Focus']
                if not focus['feasible']:
                    continue
                a = focus['attribution']
                self.assertAlmostEqual(a['delta'],a['stock']+a['costs']+a['index'])
                self.assertAlmostEqual(a['delta'],(focus['net']-r['full']['Matched']['net'])*100000)
                if not x['selected']['Focus']:
                    self.assertEqual(r['curves']['Focus'],r['curves']['Matched'])

    def test_common_cases_only(self):
        rows=view.common(self.expanded,0)
        self.assertEqual([r['Baskets'] for r in rows],[7,7,7])
        self.assertEqual([list(r.values())[-1] for r in rows],[-770.06,-423.42,20.57])
        self.assertEqual(len(pd.read_csv(StringIO(view.export(self.expanded)))),11*4*5)
