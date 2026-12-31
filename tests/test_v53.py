import json
import unittest
import numpy as np
import pandas as pd
from desk.v53 import CAPITAL,Study,execute,signals,FundCosts,GoldCosts
from desk.v53_study import protocol,RESULT
from desk.v53_replication import YEARS,inputs,spec,secondary


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f=pd.DataFrame(100.,index=pd.bdate_range('2020-01-01',periods=600),columns=['eq','gold'])

    def test_no_future_leak(self):
        prices=self.f.copy()
        prices.iloc[451:,0]=200.
        prices.iloc[451:,1]=40.
        for name,weights in signals(prices).items():
            np.testing.assert_allclose(weights[:451],signals(self.f)[name][:451],equal_nan=True)
        result=Study(prices,prices).run('Recovery',300,450,details=True)
        self.assertEqual(result,Study(self.f,self.f).run('Recovery',300,450,details=True))
        self.assertTrue(all(t['signal']<t['date'] for t in result['orders']))

    def test_only_damaged_sleeve_reduced_and_recovers(self):
        self.f.iloc[301:304,0]=85.
        self.f.iloc[304,0]=102.
        s=signals(self.f)
        self.assertAlmostEqual(s['Recovery'][301,0],s['Rotation'][301,0]/4)
        self.assertEqual(s['Recovery'][301,1],s['Rotation'][301,1])
        self.assertAlmostEqual(s['Recovery'][304,0],s['Rotation'][304,0])
        fills=Study(self.f,self.f).run('Recovery',299,326,details=True)['orders']
        self.assertTrue(any(x['units']<0 and x['date']==str(self.f.index[302].date()) for x in fills))

    def test_flat_prices_lose_only_costs(self):
        study=Study(self.f,self.f)
        for name in study.targets:
            for mode in ['open','close']:
                base=study.run(name,299,560,execution=mode,details=True)
                stress=study.run(name,299,560,scale=2,execution=mode)
                self.assertAlmostEqual(base['net'],-100*base['costs']/CAPITAL)
                self.assertLess(stress['net'],base['net'])
                self.assertAlmostEqual(base['dd'],-base['net'])
                self.assertEqual(sum(t['units'] for t in base['orders']),0)
                self.assertEqual(len(base['curve']),261)

    def test_fees_and_sales(self):
        fees=[FundCosts(),GoldCosts()]
        self.assertGreater(fees[0].bill(1000,True)['stt'],0)
        self.assertEqual(fees[1].bill(1000,True)['stt'],0)
        q=[0,40]
        cash,fills=execute(0.,q,[10.,10.],[1.,0.],fees,1)
        self.assertLess(fills[0][1],0)
        self.assertGreaterEqual(cash,0)
        self.assertEqual(q[1],0)
        self.assertGreater(q[0],0)
        with self.assertRaises(ValueError):
            execute(100,q,[10.,10.],[1.,1.],fees,1)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            signals(self.f.iloc[:199])
        bad=self.f.copy()
        bad.iloc[300,0]=np.nan
        with self.assertRaises(ValueError):
            Study(self.f,bad)
        with self.assertRaises(ValueError):
            Study(self.f,self.f).run('Recovery',252,500)

    @unittest.skipUnless(RESULT.exists(),'Research archive missing')
    def test_research_page(self):
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        from config import ROOT
        with patch('desk.v52_ui.worker') as w,patch('desk.v52_ui.storage') as db:
            db.return_value.read.return_value=(None,None)
            a=AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            a.segmented_control(key='v52_view').set_value('Results').run()
            a.radio(key='desk_study').set_value('V5.3 drawdown research').run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[1].value),11)
            self.assertEqual(len(a.get('plotly_chart')),1)
            a.selectbox(key='v53_pair').set_value('HDFC').run()
            a.radio(key='v53_fill').set_value('open').run()
            a.radio(key='v53_scale').set_value(2).run()
            self.assertFalse(a.exception,list(a.exception))
            self.assertEqual(len(a.dataframe[1].value),2)
            w.return_value.enable.assert_not_called()
            w.return_value.disable.assert_not_called()
            db.return_value.save.assert_not_called()

    def test_staggered_windows(self):
        from desk.v53_windows import roll
        f=pd.DataFrame(100.,index=pd.bdate_range('2015-01-01',periods=800),columns=['eq','gold'])
        z=roll(Study(f,f),2,252)
        self.assertEqual(z['count'],13)
        self.assertEqual(z['rows'][-1]['end'],str(f.index[-1].date()))
        self.assertEqual(z['joint'],0)

    @unittest.skipUnless(RESULT.exists(),'Research archive missing')
    def test_frozen_study(self):
        r=json.loads(RESULT.read_text(encoding='utf8'))
        self.assertEqual(r['plan']['protocol'],protocol())
        self.assertEqual(len(r['restart']),4)
        self.assertEqual(r['addendum']['protocol'],spec())
        self.assertEqual(set(r['groups']),set(YEARS))
        for label,g in r['groups'].items():
            _,qa=inputs(label)
            self.assertEqual(g['qa'],qa)
            self.assertEqual(len(g['runs']),4)
            for run in g['runs']:
                n=YEARS[label]
                self.assertEqual(secondary(run),run['rotation'])
                self.assertEqual(len(run['blocks']),n)
                self.assertEqual(run['wins']['Equity'],sum(x['Recovery']['net']>x['Equity']['net'] for x in run['blocks']))
                self.assertEqual(run['long']['Equity']['trades'],2)
                self.assertEqual(run['long']['Static']['trades'],4)
