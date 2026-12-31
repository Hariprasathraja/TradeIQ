import os
import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from autonomous.store import PortfolioStore
from config import ROOT
from data.broker import market_check
from data.filings import disclosures, official
from data.market import demo_data
from data.v4 import SECTORS
from database.store import Preferences
from paper_trading.forward import forward, performance
from strategies.v4 import RULES, PASSIVE


class Paper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {s:demo_data(s,900) for s in SECTORS}

    def mark(self,k,prior=None):
        frames = {s:f.iloc[:k] for s,f in self.frames.items()}
        return forward(frames,next(iter(frames.values())).index[-1]+pd.Timedelta(hours=18),prior)

    def test_first_review_is_future_only(self):
        first = self.mark(710)
        self.assertEqual(first['history'],[])
        self.assertEqual(len(first['reviews']),4)
        self.assertEqual(self.mark(710,first),first)
        second = self.mark(711,first)
        for rule in (*RULES,PASSIVE):
            self.assertFalse(first['books'][rule]['fills'])
            for fill in second['books'][rule]['fills']:
                self.assertGreater(fill['date'],first['last'])
        self.assertEqual(len(performance(second)),4)

    def test_late_reviews_are_not_backfilled(self):
        a = self.mark(700)
        b = self.mark(790,a)
        self.assertEqual(b['delayed'],2)
        self.assertEqual(len(b['reviews']),6)
        self.assertEqual(len(b['history']),90)
        self.assertEqual(len({f['date'] for v in b['books'].values() for f in v['fills']}),1)

    def test_historical_unit_restatement_preserves_forward_value(self):
        saved = self.mark(700)
        expected = self.mark(702,saved)
        changed = {s:f.iloc[:702].copy() for s,f in self.frames.items()}
        changed['CIPLA.NS'][['Open','Close']] *= .5
        revised = forward(changed,changed['CIPLA.NS'].index[-1]+pd.Timedelta(hours=18),saved)
        self.assertEqual(expected['history'],revised['history'])
        self.assertEqual(expected['books'],revised['books'])

    def test_missing_bar_pauses_books(self):
        a = self.mark(700)
        copies = dict(self.frames)
        copies['CIPLA.NS'] = copies['CIPLA.NS'].drop(copies['CIPLA.NS'].index[-2])
        with self.assertRaises(ValueError):
            forward(copies,'2025-12-31 18:00',a)
        with self.assertRaises(ValueError):
            forward(self.frames,'2025-12-31 15:00',a)


class LiveData(unittest.TestCase):
    def test_reject_wrong_issuer_and_future_disclosures(self):
        now = pd.Timestamp('2026-01-02 18:00')
        item = dict(symbol='ABC',desc='Quarterly results',an_dt='02-Jan-2026 16:45:03',
                    attchmntFile='https://nsearchives.nseindia.in.evil.invalid/x')
        rows = disclosures('ABC','Filings',[item,dict(item,symbol='DEF'),dict(item,an_dt='03-Jan-2026 16:45:03')],now)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['Type'],'Earnings')
        self.assertIsNone(rows[0]['NSE file'])
        self.assertTrue(official('https://nsearchives.nseindia.in/corporate/report.pdf'))
        self.assertFalse(official('http://nsearchives.nseindia.com/abc'))
        self.assertFalse(official('https://www.nseindia.com@other.site/abc'))

    @patch.dict(os.environ,{'KITE_API_KEY':'dummy','KITE_ACCESS_TOKEN':'secret'})
    @patch('data.broker.requests.get')
    def test_read_only_daily_and_spread(self,get):
        quote = {'NSE:ABC':dict(last_price=100,instrument_token=121,timestamp='2025-12-31 15:30:00',
                                 depth=dict(buy=[{'price':99.95}],sell=[{'price':100.05}]))}
        bars = [[x.isoformat()+'T00:00:00+05:30',90,101,80,100,50]
                for x in pd.bdate_range(end='2025-12-31', periods=100).date]
        get.side_effect = [Mock(status_code=200,json=Mock(return_value=dict(status='success',data=obj)))
                           for obj in [quote,dict(candles=bars)]]
        q = market_check('ABC','2025-12-31 16:00')
        self.assertEqual(len(q['history']),99)
        self.assertAlmostEqual(q['spread_bps'],10)
        for call in get.call_args_list:
            self.assertFalse(call.kwargs['allow_redirects'])
            self.assertNotIn('secret',call.args[0])

    @patch.dict(os.environ,{'KITE_API_KEY':'dummy','KITE_ACCESS_TOKEN':'secret'})
    @patch('data.broker.requests.get',return_value=Mock(status_code=403))
    def test_dont_echo_credentials(self,_):
        with self.assertRaisesRegex(ValueError,'Kite data unavailable') as e:
            market_check('ABC')
        self.assertNotIn('secret',str(e.exception))


class Workspace(unittest.TestCase):
    def test_real_result_views_and_paper_controls(self):
        with TemporaryDirectory() as d:
            db = Path(d)/'test.db'
            with patch('dashboard.ui.Preferences',return_value=Preferences(db)), patch('dashboard.monitor.store',return_value=PortfolioStore(db)):
                app = AppTest.from_file(str(ROOT/'main.py'),default_timeout=15)
                app.session_state['page'] = 'Trading assistant'
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual(len(app.get('plotly_chart')),1)
                self.assertEqual(app.selectbox(key='strategy').options,['Trend pullback','Momentum'])
                if (ROOT/'reports/stock-coverage.json').exists():
                    app.segmented_control(key='v4_dates').set_value('Other 12 stocks · diagnostic').run()
                    self.assertFalse(app.exception)
                    self.assertTrue(any('Strict test rejected' in msg.value for msg in app.warning))
                app.segmented_control(key='v4_dates').set_value('2008–2015').run()
                self.assertFalse(app.exception)
                app.selectbox(key='savedfocus').select(RULES[0]).run()
                for section in ['Forward paper','Market checks','Custom test','Validation']:
                    app.segmented_control(key='v4_section').set_value(section).run()
                    self.assertFalse(app.exception,list(app.exception))
                    self.assertFalse(app.error,list(app.error))
