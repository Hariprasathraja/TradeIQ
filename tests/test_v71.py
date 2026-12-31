from io import StringIO
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd

from desk import v71 as study, v71_history as hist
from desk.v64 import Trial
from desk.v71_view import export, paper_rows


class ArchiveTests(TestCase):
    def test_split_and_dividend_units(self):
        days = pd.to_datetime(['2017-03-08','2017-03-09','2017-11-07','2018-04-18',
                               '2018-04-19','2018-07-18','2019-01-28'])
        x = pd.DataFrame(120.,index=days,columns=hist.FIELDS71+['PREV_CLOSE'])
        corrected = hist.adjusted(x,'PHILIPCARB')
        self.assertAlmostEqual(corrected.Close.iloc[0]/corrected.Close.iloc[1],.95)
        self.assertAlmostEqual(corrected.Close.iloc[3]/corrected.Close.iloc[4],.2)
        self.assertEqual(corrected.Volume.iloc[3],600.)
        self.assertEqual(corrected.Volume.iloc[4],120.)
        self.assertTrue(x.eq(120).all().all())

    def test_change_of_identity_after_ex_date(self):
        def code(day):
            return hist.identity('PHILIPCARB','INE602A01015',pd.Timestamp(day))[1]
        self.assertEqual(code('2018-04-19'),'INE602A01015')
        self.assertEqual(code('2018-04-20'),'INE602A01023')

    def test_incorrect_id_and_previous_close(self):
        x = pd.DataFrame(100.,index=pd.bdate_range('2021-02-01',periods=3),
                         columns=hist.FIELDS71+['PREV_CLOSE'])
        x['ISIN'] = 'abc'
        x['SYMBOL'] = 'ABC'
        with patch.object(hist,'official',return_value=np.full(6,100.)):
            hist.validate(x,'ABC','abc')
            with self.assertRaises(ValueError):
                hist.validate(x,'ABC','wrong')
            x.loc[x.index[1],'PREV_CLOSE'] = 99.
            with self.assertRaisesRegex(ValueError,'close break'):
                hist.validate(x,'ABC','abc')
            with self.assertRaises(ValueError):
                hist.validate(pd.concat([x,x]),'ABC','abc')

    def test_missing_anchor(self):
        with self.assertRaises(ValueError):
            hist.official(pd.Timestamp('2021-02-15'),'CIGNITITEC','invalid')


class ResearchTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.read()
        cls.group = cls.report['groups']['V7.0']

    def test_expanded_sample(self):
        self.assertEqual([k for k,p in self.group.items() if p['complete'] and p['source']=='V7.1 archive'],
                         ['2017 A','2021 A','2022 A'])
        self.assertIn('SPICEJET.NS',self.group['2021 B']['issues'])
        self.assertEqual(sum(p['complete'] for p in self.group.values()),7)
        self.assertFalse(study.qualifies(self.group))
        self.assertTrue(self.report['paper_only'])

    def test_summary(self):
        a = study.summarize(self.group,0)
        self.assertEqual(a['counts']['Matched']['both'],0)
        self.assertEqual(a['counts']['Equal']['higher'],6)
        self.assertAlmostEqual(a['median']['total']*100,-1.96,places=2)
        self.assertEqual(study.summarize(self.group,0,True)['counts']['Matched']['total'],14)

    def test_infeasible(self):
        a = study.summarize(self.group,2)['counts']['Matched']
        self.assertEqual((a['total'],a['invalid'],a['passed']),(7,1,False))
        full = {k:{'feasible':False} for k in ('V70','Matched','Equal')}
        self.assertTrue(all(x is None for x in study.attribution(full).values()))

    def test_distribution_and_attribution(self):
        n = 0
        for group in self.report['groups'].values():
            for p in group.values():
                if not p['complete']:
                    continue
                d = p['distribution']
                self.assertEqual(d['valid'],252)
                self.assertLess(d['beaten'],252)
                n += 1
                for runs in p['scenarios']:
                    for r in runs:
                        a = study.attribution(r['full'])
                        if all(x is not None for x in a.values()):
                            self.assertAlmostEqual(a['picking']+a['basket'],a['total'])
                        self.assertLess(r['signal'],r['entry'])
                        self.assertEqual(len(r['picks']),5)
        self.assertEqual(n,18)

    def test_picks_do_not_see_future(self):
        dates = pd.bdate_range('2015-01-01',periods=631)
        symbols = list('abcdefghij')
        frames = {}
        for i,k in enumerate(['idx','gold',*symbols]):
            p = np.linspace(100,100+i*5,631)
            frames[k] = pd.DataFrame(dict(Open=p,Close=p,Volume=1e7),index=dates)
        t = Trial(frames,'idx','gold',symbols)
        def run():
            return study.bookset(t,127,631,study.SETTINGS[0])[0]
        before = run()
        t.m.price['Close'][130:,1:] *= 1.25
        after = run()
        self.assertEqual(before['picks'],after['picks'])
        self.assertEqual(before['full']['Matched'],after['full']['Matched'])
        self.assertGreater(after['full']['V70']['net'],before['full']['V70']['net'])

    def test_exports(self):
        df = pd.read_csv(StringIO(export(self.report['groups'])))
        self.assertEqual(len(df),18*4*3)
        self.assertEqual(len(df.drop_duplicates(['roster','basket','execution','year_restart'])),len(df))

    def test_tamper(self):
        with patch.object(study,'receipt',return_value={}):
            with self.assertRaises(ValueError):
                study.read()

    def test_forward_timing(self):
        row = dict(date='2027-02-01',late=False,values={
            'V70':dict(ret=.03,dd=.01,valid=True),'Matched':dict(ret=.02,dd=.02,valid=True)})
        state = dict(curve=[row]*21)
        self.assertEqual(paper_rows(state)[0]['Review'],'Ahead on both')
        self.assertEqual(paper_rows(state)[1]['Review'],'Pending')
        row['late'] = True
        self.assertEqual(paper_rows(state)[0]['Review'],'Late observations')
        row['values']['Matched']['valid'] = False
        self.assertEqual(paper_rows(state)[0]['Review'],'Invalid')
        self.assertEqual(paper_rows(state)[0]['Return gap (pp)'],'—')
