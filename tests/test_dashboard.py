"""Streamlit smoke checks, isolated from the user's portfolio and local network."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

from config import ROOT
from database.ledger import Ledger
from database.store import Journal, Preferences
from autonomous.store import PortfolioStore
from autonomous.worker import Worker
from data.market import demo_data
from autonomous.engine import new_state
from risk.manager import Settings
from strategies.rotation import DEFENSIVE
from intelligence.research import schema_for


class DashboardTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        db = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'test.db'
        self.ledger = Ledger(db)
        self.history = Journal(db)
        self.worker = Worker(PortfolioStore(db))
        stack.enter_context(patch('dashboard.ui.Preferences',return_value=Preferences(db)))
        stack.enter_context(patch('dashboard.book.Ledger',return_value=self.ledger))
        for mod in ('dashboard.book','dashboard.research','dashboard.simulations','dashboard.app'):
            stack.enter_context(patch(mod+'.Journal',return_value=self.history))
        stack.enter_context(patch('autonomous.page.get_worker',return_value=self.worker))
        stack.enter_context(patch('dashboard.research.requests.get',side_effect=requests.ConnectionError))
        stack.enter_context(patch('dashboard.app.quotes',side_effect=AssertionError('unexpected provider request')))
        self.app = AppTest.from_file(str(ROOT/'main.py'),default_timeout=30)
        self.app.session_state['source'] = 'Offline demo'
        self.app.run()
        self.check_page()

    def check_page(self):
        self.assertFalse(self.app.exception,list(self.app.exception))
        self.assertFalse(self.app.error,list(self.app.error))

    def click(self,label):
        next(b for b in self.app.button if b.label==label).click().run()
        self.check_page()

    def test_research_scan_and_planning(self):
        self.assertEqual(len(self.app.get('plotly_chart')),1)
        self.app.selectbox(key='instrument').select('TCS.NS').run()
        self.click('Watchlist scanner')
        self.click('Save scan')
        self.click('AI research')
        self.click('Trade planner')
        self.click('Save scenario to research history')
        self.assertEqual(self.history.recent()[0]['symbol'],'TCS.NS')
        self.click('Trade journal')
        self.assertFalse(self.ledger.rows())
        self.click('Paper portfolio')
        self.assertFalse(self.worker.info()[0])
        self.click('Strategy lab')
        self.click('Market overview')
        self.assertEqual(self.app.selectbox(key='instrument').value,'TCS.NS')

    def test_backtest_and_replay(self):
        self.click('Backtest')
        self.click('Run backtest')
        self.assertEqual(self.history.recent()[0]['kind'],'backtest')
        self.click('Paper replay')
        self.click('Start replay')
        self.click('Next 10 candles')
        self.assertEqual(self.app.session_state.replay.cursor,70)
        self.click('Save replay snapshot')
        self.click('Reset replay')
        self.assertNotIn('replay',self.app.session_state)

    def test_saved_portfolio_and_fill_display(self):
        state = new_state(Settings(),['ABC.NS'],'Momentum')
        self.worker.store.save('demo',None,state)
        self.click('Paper portfolio')
        self.assertTrue(any(b.label=='Resume paper agent' for b in self.app.button))
        self.assertFalse(self.worker.info()[0])
        self.ledger.record('2025-01-01','ABC.NS','Buy',3,25)
        self.click('Trade journal')
        self.assertTrue(any(b.label=='Void fill' and b.disabled for b in self.app.button))

    def test_portfolio_review_and_draft_do_not_start_worker(self):
        self.click('Trading assistant')
        self.app.selectbox(key='rotation_rule').select(DEFENSIVE).run()
        self.check_page()
        self.assertTrue(any(t.label=='Compare strategies' for t in self.app.tabs))
        self.app.session_state['rotation_draft'] = (DEFENSIVE,'15 additional stocks')
        self.click('Paper portfolio')
        self.assertEqual(self.app.selectbox(key='paper_strategy').value,DEFENSIVE)
        self.assertEqual(self.app.selectbox(key='paper_group').value,'15 additional stocks')
        self.assertFalse(self.worker.info()[0])

    def test_imported_history_and_bad_replacement(self):
        self.app.selectbox(key='source').select('Import CSV').run()
        self.app.session_state['imported'] = ('RELIANCE.NS',demo_data('DEMO',630).to_csv(index_label='Date').encode(),'example.csv')
        self.app.run()
        self.check_page()
        self.click('Strategy lab')
        self.click('Run strategy lab')
        self.assertTrue(self.app.session_state.lab_report['results'])
        self.app.session_state['imported'] = ('RELIANCE.NS',b'bad,file','example.csv')
        self.app.run()
        self.assertTrue(self.app.error)

    def test_failed_feed_blocks_current_sizing(self):
        f = demo_data('RELIANCE.NS',250)
        with patch('dashboard.app.load',return_value=({'RELIANCE.NS':f},{'RELIANCE.NS':'Offline'},
                                                        {'RELIANCE.NS':'yesterday'},'today')):
            self.app.selectbox(key='source').select('Yahoo historical').run()
            self.check_page()
            self.click('Trade planner')
            self.assertTrue(any('Sizing is paused' in w.value for w in self.app.warning))
            self.assertFalse(any(b.label.startswith('Save scenario') for b in self.app.button))


class EvidenceSchemaTests(unittest.TestCase):
    def test_news_and_rule_constraints_before_generation(self):
        samples = {'T_rsi':'RSI', 'R1':'Volume: failed','R2':'EMA: passed'}
        props = schema_for(samples)['properties']
        self.assertEqual(props['uncertain_news'],{'const':[]})
        self.assertNotIn('R1',props['support']['items']['enum'])
        self.assertNotIn('R2',props['risk']['items']['enum'])
        props = schema_for(dict(samples,N1='Unverified headline'))['properties']
        self.assertEqual(props['uncertain_news']['items']['enum'],['N1'])
        self.assertNotIn('N1',props['support']['items']['enum'])
