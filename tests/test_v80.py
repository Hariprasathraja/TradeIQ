from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import v80 as e, v80_study as s, v80_metrics as m


class Signals(TestCase):
    def test_faster_recovery_and_reentry_limit(self):
        c=pd.Series([100.]*200+[80.]*12+[85.,79.,77.])
        flags=e.signals(c)
        self.assertFalse(flags[199])
        self.assertTrue(flags[200])
        self.assertFalse(flags[212])
        self.assertTrue(e.signals(c,True)[212])
        self.assertFalse(flags[213])
        self.assertTrue(flags[214])

    def test_defense_and_passive(self):
        self.assertEqual(e.allocation(e.MODEL,True,3),(.4,.4,.2))
        self.assertEqual(e.allocation(e.MODEL,True,2),(.4,.4))
        for b in (e.HOLD,e.MATCH,e.MIX):
            self.assertEqual(e.allocation(b,False,3),e.allocation(b,True,3))

    def test_no_future_orders(self):
        frames,_=s.prepare(e.ARCHIVE)
        before=e.Panel(frames,'IN')
        for f in frames.values():
            f.loc['2017-06-01':,'Adj Close']*=.6
        after=e.Panel(frames,'IN')
        runs=[market.run(e.MODEL,2016,2017,detail=True) for market in [before,after]]
        self.assertEqual(*[[t for t in r['fills'] if t['day']<'2017-06-01'] for r in runs])
        self.assertEqual(*[[x for x in r['curve'] if x[0]<'2017-06-01'] for r in runs])

    def test_calendar_and_volume(self):
        frames,_=s.prepare(e.ARCHIVE)
        frames[e.ARCHIVE]=frames[e.ARCHIVE].iloc[:-1]
        with self.assertRaises(ValueError):
            e.Panel(frames,'IN')
        frames,_=s.prepare(e.ARCHIVE)
        for f in frames.values():
            f['Volume']=1
        self.assertFalse(e.Panel(frames,'IN').run(e.MODEL,2016,2017)['valid'])

    def test_loss_tie_invalid_cannot_pass(self):
        b=dict(net=-.3,dd=.2,valid=True)
        for a in [dict(net=-.1,dd=.1,valid=True),dict(net=.3,dd=.2,valid=True),
                  dict(net=.4,dd=.05,valid=False)]:
            self.assertFalse(e.verdict({e.MODEL:a,e.HOLD:b})['passed'])


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=s.read()
        cls.p=cls.data['panels']

    def test_replay(self):
        with patch('requests.get',side_effect=AssertionError('offline only')):
            self.assertEqual(self.data,s.compute())

    def test_totals_and_failures(self):
        self.assertFalse(self.data['passed'])
        self.assertEqual(s.counts(self.p,e.FRESH_IN)['total'],6)
        self.assertEqual(s.counts(self.p,e.FRESH_IN)['valid'],0)
        for mode in e.MODES:
            for group in (e.FRESH_IN,e.FOREIGN,[e.ARCHIVE]):
                count=s.counts(self.p,group,mode)
                rows=m.records(self.p,group,mode)
                self.assertEqual(len(rows),count['total'])
                self.assertEqual(rows.Valid.sum(),count['valid'])
                self.assertEqual(rows.Passed.sum(),count['passed'])
                self.assertFalse(rows.loc[~rows.Valid,'Passed'].any())
        self.assertEqual(s.counts(self.p,e.FOREIGN)['passed'],18)
        self.assertEqual(s.counts(self.p,[e.ARCHIVE])['passed'],2)

    def test_cash_fees_and_volume(self):
        for key in (e.ARCHIVE,*e.FOREIGN):
            region,first,last,names=e.PANELS[key]
            capital=100000 if region=='IN' else 10000
            for book,result in self.p[key]['scenarios']['Base']['full'].items():
                if book==e.OLD:
                    continue
                cash=capital
                positions=dict.fromkeys(names,0)
                for t in result['fills']:
                    self.assertLess(t['signal'],t['day'])
                    self.assertLessEqual(abs(t['units']),.01*t['median'])
                    cash-=t['units']*t['price']+t['fees']
                    self.assertAlmostEqual(cash,t['cash'])
                    self.assertGreaterEqual(cash,0)
                    positions[t['symbol']]+=t['units']
                    self.assertEqual(positions[t['symbol']],t['held'])
                    self.assertGreaterEqual(t['held'],0)
                self.assertEqual(sum(positions.values()),0)
                self.assertAlmostEqual(cash/capital-1,result['net'])
                self.assertAlmostEqual(sum(t['fees'] for t in result['fills']),result['fees'])
                self.assertAlmostEqual(max(x[2] for x in result['curve']),result['dd'])

    def test_rolling(self):
        run=self.p[e.ARCHIVE]['scenarios']['Base']['full']
        f=m.rolling(run,100000,e.MODEL)
        self.assertEqual(len(f),109)
        self.assertEqual(f.Profitable.sum(),102)
        self.assertEqual(f.Ahead.sum(),37)
        self.assertAlmostEqual(f.iloc[0]['Net %'],100*(max(x for x in run[e.MODEL]['curve'] if x[0]<'2017')[1]/100000-1))
        self.assertAlmostEqual(self.p[e.ARCHIVE]['up'][e.HOLD],1.)

    def test_dashboard(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'), \
             patch('requests.get',side_effect=AssertionError('unexpected network')):
            app=AppTest.from_file(str(s.BASE/'main.py'),default_timeout=35)
            app.query_params['study']='v80'
            app.run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertFalse(app.error,list(app.error))
            self.assertEqual(app.radio(key='desk_study').value,'V8.0 equity and gold')
            app.radio(key='v80_plot').set_value('Trailing year').run()
            self.assertEqual(len(app.get('plotly_chart')),1)
            menu=app.selectbox(key='v80_group')
            choices=menu.options
            menu.set_value(choices[1]).run()
            app.selectbox(key='v80_mode').set_value('Double costs').run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(len(app.dataframe[-1].value),10)
            app.selectbox(key='v80_group').set_value(choices[2]).run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(len(app.dataframe[0].value),3)
