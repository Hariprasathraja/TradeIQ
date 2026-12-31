from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import v79 as e, v79_study as v, v79_india as india, v79_view as ui


class Engine(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = pd.read_csv(v.path('SPY'),index_col='Date',parse_dates=['Date'])

    def test_future_change_does_not_change_signals_or_fills(self):
        cutoff = pd.Timestamp('1996-06-01')
        other = self.frame.copy()
        other.loc[cutoff:,'Adj Close'] *= .60
        a,b = (e.Market(f,'US') for f in (self.frame,other))
        n = a.index.searchsorted(cutoff)
        self.assertEqual(a.signal[:n],b.signal[:n])
        runs = [m.run('Adaptive',1995,1996,detail=True) for m in (a,b)]
        self.assertEqual(*[[f for f in r['fills'] if f['day']<'1996-06-01'] for r in runs])

    def test_prior_liquidity_and_price(self):
        m = e.Market(self.frame,'US')
        order = m.run('Buy and hold',1995,1996,detail=True)['fills'][0]
        start = m.dates.index(order['day'])
        self.assertEqual(order['signal'],m.dates[start-1])
        self.assertEqual(order['price'],m.open[start])
        history = self.frame.iloc[start-20:start]
        self.assertAlmostEqual(order['median'],(history.Volume*history.Close/history['Adj Close']).median())

    def test_regime_and_limits(self):
        f = pd.Series([100.]*220+[80.]*20+[120.]*30,index=pd.bdate_range('1990-01-01',periods=270))
        states = e.signals(f)
        self.assertEqual(states[220][0],'Defensive')
        self.assertLessEqual(states[220][1],.30)
        self.assertNotEqual(states[-1][0],'Defensive')
        self.assertTrue(all(.20<=r[1]<=1 for r in states[199:]))

    def test_filter(self):
        self.assertFalse(e.worth(1,100,100000,1,'US',10000,.1))
        self.assertTrue(e.worth(10,100,100000,1,'US',10000,.05))
        self.assertFalse(e.worth(10,100,100000,2,'US',10000,.005))

    def test_fail_closed(self):
        f = self.frame.copy()
        f.iloc[300,f.columns.get_loc('Volume')]=0
        with self.assertRaises(ValueError):
            e.Market(f,'US')
        with self.assertRaises(ValueError):
            e.Market(self.frame.iloc[::-1],'US')
        with self.assertRaises(ValueError):
            e.Market(self.frame,'US').bounds(1993,1995)
        f.Volume = 1
        self.assertFalse(e.Market(f,'US').run('Buy and hold',1995,1996)['valid'])

    def test_no_tie_or_loss_qualifies(self):
        for n,d,ok in [(.10,.10,False),(-.10,.07,True),(.15,.10,True)]:
            trial = {'Adaptive':dict(net=n,dd=d,valid=ok),'Buy and hold':dict(net=-.20,dd=.10,valid=True)}
            self.assertFalse(e.compare(trial)['passed'])


class Evidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = v.read()
        cls.aux = india.read()

    def test_offline_reproduction(self):
        with patch('requests.get',side_effect=AssertionError('unexpected network')):
            self.assertEqual(v.compute(),self.data)
            self.assertEqual(india.compute(),self.aux)

    def test_accounting(self):
        for key,panel in [(k,self.data['panels'][k]) for k in ui.US]+[('India',self.aux['replay'])]:
            capital = 100000 if key=='India' else 10000
            for b,book in panel['scenarios']['Base']['full'].items():
                cash = capital
                units = 0
                for trade in book['fills']:
                    self.assertLess(trade['signal'],trade['day'])
                    self.assertLessEqual(abs(trade['units']),trade['median']*.01)
                    cash -= trade['units']*trade['price']+trade['fees']
                    units += trade['units']
                    self.assertAlmostEqual(cash,trade['cash'])
                    self.assertGreaterEqual(cash,0)
                    self.assertGreaterEqual(units,0)
                self.assertEqual(units,0)
                self.assertAlmostEqual(cash/capital-1,book['net'])
                self.assertAlmostEqual(sum(f['fees'] for f in book['fills']),book['fees'])
                self.assertAlmostEqual(max(row[2] for row in book['curve']),book['dd'])

    def test_declared_windows_and_outcomes(self):
        self.assertFalse(self.data['passed'])
        self.assertIn('error',self.data['panels']['Nifty early'])
        self.assertIn('error',self.data['panels']['Nifty recent'])
        self.assertEqual(len(self.aux['edits']),5)
        panels = {k:self.data['panels'][k] for k in ui.US}
        for mode in e.MODES:
            df = ui.comparison(panels,mode,'Buy and hold')
            self.assertEqual(len(df),10)
            self.assertEqual(df['Both and profitable'].sum(),0)
        df = ui.comparison(panels,'Base','Buy and hold')
        self.assertEqual(df.Both.sum(),2)
        self.assertEqual(df['Lower drawdown'].sum(),8)
        self.assertFalse(self.aux['replay']['passed'])

    def test_live_page_is_research_only(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'), \
             patch('requests.get',side_effect=AssertionError('no downloads')):
            page = AppTest.from_file(str(v.BASE/'main.py'),default_timeout=35)
            page.query_params['study']='v79'
            page.run()
            self.assertFalse(page.exception,list(page.exception))
            self.assertFalse(page.error,list(page.error))
            self.assertEqual(page.radio(key='desk_study').value,'V7.9 adaptive ETF exposure')
            self.assertEqual(len(page.get('plotly_chart')),1)
            page.radio(key='v79_path').set_value('Drawdown %').run()
            page.selectbox(key='v79_market').set_value('SPY').run()
            page.selectbox(key='v79_mode').set_value('Double costs').run()
            self.assertFalse(page.exception,list(page.exception))
            self.assertEqual(len(page.dataframe[-1].value),5)
            self.assertFalse(page.get('plotly_chart'))
