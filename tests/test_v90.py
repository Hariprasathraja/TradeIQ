import json
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import v90_view as view,v90_forward as fw,v90_study as s

f,ml,book=s.f,s.ml,s.book


class TestV90(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r=view.load()
        cls.facts=json.loads(f.facts.FACTS.read_bytes())
        cls.m=f.market()

    def test_originals(self):
        self.assertEqual(len(self.facts['accepted']),994)
        self.assertEqual(len(self.facts['rejected']),23)
        self.assertEqual(sum(r['issuer_only'] for r in self.facts['accepted']),238)
        q=json.loads(f.prices.CLOSES.read_bytes())
        for row in self.facts['accepted']:
            self.assertLess(row['end'],row['published'][:10])
            self.assertEqual(f.src.digest(f.src.xml_path(row)),row['sha'])
            self.assertEqual(q[row['end']]['quotes'][row['name']][0],row['isin'])
        r=next(x for x in self.facts['accepted'] if x['name']=='MARICO.NS' and x['end']=='2024-09-30')
        self.assertAlmostEqual(r['revenue'],26640000000)
        with self.assertRaises(ValueError):
            f.facts.parse(dict(r,name='BHEL.NS'),f.src.xml_path(r).read_bytes(),[r['isin'],100])

    def test_release_boundary(self):
        hist=f.history(self.facts['accepted'])['MARICO.NS']
        item=next(x for x in hist if x['end']=='2026-09-30')
        day=item['published'][:10]
        self.assertLess(f.financial(hist,day)['period'],item['end'])
        after=str((pd.Timestamp(day)+pd.Timedelta(days=1)).date())
        self.assertEqual(f.financial(hist,after)['period'],item['end'])
        self.assertIsNone(f.financial(hist,'2028-01-01'))
        self.assertAlmostEqual(sum(f.WEIGHTS.values()),1.)

    def test_time_order(self):
        for case in self.r['cases'].values():
            for i,period in enumerate(case['coverage']):
                if period['through']:
                    self.assertLess(period['through'],period['day'])
                if period['active']:
                    before=[a for a in case['forecasts'] if a['end']<period['day']][-12:]
                    self.assertGreaterEqual(len(before),4)
                    for model in period['active']:
                        self.assertGreater(np.mean([r['scores'][model]['ic'] for r in before]),0)
                        self.assertGreater(np.mean([r['scores'][model]['top'] for r in before]),ml.HURDLE)
        rows=pd.read_csv(s.ROOT/'reports/v90-forecasts.csv')
        self.assertTrue((rows.published.str[:10]<rows.signal).all())
        self.assertTrue((rows.score.between(0,1)).all())

    def test_orders_and_balances(self):
        for k in ('daily','trades','pairs','forecasts'):
            self.assertEqual(self.r[k],s.digest(s.ROOT/'reports'/('v90-'+k+'.csv')))
        trades=pd.read_csv(s.ROOT/'reports/v90-trades.csv')
        days=pd.read_csv(s.ROOT/'reports/v90-daily.csv')
        self.assertTrue((trades.signal<trades.day).all())
        self.assertGreaterEqual(days.cash.min(),-.0001)
        np.testing.assert_allclose(days.etf+days.stocks+days.gold+days.cash,days.value)
        for (label,name,cost),rows in trades.groupby(['case','method','scale']):
            result=self.r['cases'][label]['windows']['Full']['costs'][str(cost)]['books'][name]
            self.assertTrue((rows.groupby('name').qty.sum()==0).all())
            self.assertAlmostEqual(rows.cost.sum(),result['fees'])
            self.assertAlmostEqual(-sum(rows.qty*rows.price+rows.cost)/book.CAPITAL,result['net'])
        self.assertFalse(self.r['passed'])

    def test_forward_only(self):
        fw.locked()
        self.assertEqual(fw.DATES[0],'2026-12-31')
        self.assertEqual(len(fw.DATES),7)
        self.assertIn('Paused',fw.collect(lambda:False))
        self.assertEqual(fw.outcomes(None,None,fw.DATES[0],[]),{})
        self.assertEqual(fw.outcomes(None,{'day':fw.DATES[0]},fw.DATES[2],[]),{})
        with patch.object(fw,'rules',return_value={}):
            with self.assertRaises(ValueError):
                fw.locked()

    def test_dashboard(self):
        app=AppTest.from_string('from desk.v90_view import show\nshow()',default_timeout=45).run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertEqual(len(app.dataframe[0].value),4)
        app.checkbox(key='v90_double').check()
        app.checkbox(key='v90_models').check()
        app.checkbox(key='v90_exact').check().run()
        self.assertEqual(len(app.dataframe),2)
        app.radio(key='v90_page').set_value('Company scores').run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertEqual(len(app.dataframe[0].value),26)
        app.radio(key='v90_page').set_value('Forward check').run()
        self.assertFalse(app.exception,list(app.exception))
