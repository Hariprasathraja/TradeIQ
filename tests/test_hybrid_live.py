import unittest
from datetime import timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from autonomous.store import PortfolioStore
from config import ROOT
from data.hybrid_quotes import intraday_row, local, synchronized, row, YAHOO
from data.market import demo_data
from data.v4 import Market
from database.store import Preferences
from intelligence.hybrid import BASKETS
from paper_trading.hybrid import observe, preview
from strategies.hybrid import HYBRID


class LiveTrial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {s:demo_data(s,800) for s in BASKETS['A']}
        cls.ts = local('2025-12-31 15:30')
        cls.snap = dict(key='A',source=YAHOO,missing=[],retrieved=cls.ts.isoformat(),
                        rows=[row(s,cls.ts,200.,202.) for s in BASKETS['A']])

    def market(self,k):
        return Market.fixed({s:f.iloc[:k] for s,f in self.frames.items()},BASKETS['A'])

    def test_opening_zero_volume_and_incomplete_last_bar(self):
        bars = pd.DataFrame(dict(Open=[91,99,999],Close=[99,101,999],Volume=[0,10,20]),
                            index=pd.date_range('2026-12-15 09:15',periods=3,freq='5min',tz='Asia/Kolkata'))
        q = intraday_row('ABC.NS',bars,local('2026-12-15 09:27'))
        self.assertEqual((q['opening'],q['price']),(91,101))
        self.assertEqual(local(q['asof']).minute,25)
        with self.assertRaises(ValueError):
            intraday_row('ABC.NS',bars,local('2026-12-15 09:21'))

    def test_missing_and_stale_quotes_block_replay(self):
        self.assertTrue(synchronized(self.snap,self.ts))
        self.assertFalse(synchronized(self.snap,self.ts+timedelta(days=1)))
        self.assertFalse(synchronized(dict(self.snap,rows=self.snap['rows'][1:]),self.ts))
        self.assertFalse(synchronized(self.snap,self.ts-timedelta(minutes=1)))
        m = self.market(800)
        r = preview(self.snap,m,self.ts)
        self.assertEqual(r['signal'],'2025-12-30')
        self.assertEqual(len(r['results']),4)
        self.assertTrue(all(x['costs']>0 for x in r['results']))
        m.close[-1]*=3
        self.assertEqual(r,preview(self.snap,m,self.ts))

    def test_forward_excludes_observation_day(self):
        first = self.market(798)
        day = self.market(799).dates[-1]
        initial = observe(first,day+pd.Timedelta(hours=16))
        same = observe(self.market(799),day+pd.Timedelta(hours=18),initial)
        self.assertFalse(same['history'])
        updated = observe(self.market(800),'2025-12-31 18:30',same)
        self.assertEqual(len(updated['history']),1)
        self.assertTrue(updated['books'][HYBRID]['fills'])
        self.assertTrue(all(x['date']>'2025-12-30' for b in updated['books'].values() for x in b['fills']))
        self.assertEqual(observe(self.market(800),'2025-12-31 18:45',updated),updated)

    def test_pages(self):
        with TemporaryDirectory() as d:
            path = Path(d)/'temp.db'
            with patch('dashboard.ui.Preferences',return_value=Preferences(path)), patch('dashboard.hybrid.store',return_value=PortfolioStore(path)), patch('dashboard.hybrid.ist_now',return_value=self.ts), patch('dashboard.hybrid.recent_market',return_value=self.market(800)):
                a = AppTest.from_file(str(ROOT/'main.py'),default_timeout=20)
                a.session_state['page'] = 'Trading assistant'
                a.run()
                a.segmented_control(key='v4_section').set_value('Ridge blend').run()
                self.assertFalse(a.exception)
                self.assertEqual(len(a.get('plotly_chart')),1)
                a.session_state['quotes_A'+YAHOO] = self.snap,True
                a.segmented_control(key='v4_section').set_value('Live prices').run()
                self.assertFalse(a.exception)
                self.assertEqual(len(a.dataframe[-1].value),16)
