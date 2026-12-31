import json
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from config import ROOT
from desk.v54 import CAPITAL,Panel,adaptive,charge,trade
from desk.v54_study import PLAN,REPORT,eligible,protocol
from desk.v54_extension import ADD,OUT,bounds,risk_weights,spec


class AdaptiveExposureTests(unittest.TestCase):
    def setUp(self):
        self.f=pd.DataFrame(100.,index=pd.bdate_range('2000-01-01',periods=830),columns=['equity','gold'])

    def test_weights_and_next_fill(self):
        self.f.iloc[300:,1]=120.
        p=Panel(self.f,self.f)
        t=next(i for i in range(300,340) if p.review[i])
        np.testing.assert_allclose(p.targets['Adaptive'][t-1],[1.,0.])
        np.testing.assert_allclose(p.targets['Adaptive'][t],[.4,.6])
        r=p.run('Adaptive',275,400,detail=True)
        self.assertEqual(r['fills'][1]['signal'],p.dates[t])
        self.assertEqual(r['fills'][1]['date'],p.dates[t+1])
        self.assertTrue(all(x['signal']<x['date'] for x in r['fills']))
        self.assertEqual(sum(x['quantity'] for x in r['fills']),0)

    def test_weak_trend_and_no_lookahead(self):
        self.f.iloc[340:,:]=80
        changed=self.f.copy()
        changed.iloc[410:,0]=160
        a,b=Panel(self.f,self.f),Panel(changed,changed)
        self.assertAlmostEqual(a.targets['Adaptive'][365,0],.65)
        np.testing.assert_allclose(adaptive(self.f)[:410],adaptive(changed)[:410],equal_nan=True)
        np.testing.assert_allclose(risk_weights(a)[:410],risk_weights(b)[:410],equal_nan=True)
        self.assertEqual(a.run('Adaptive',302,410,detail=True),b.run('Adaptive',302,410,detail=True))

    def test_volatility_limit_holds_cash(self):
        f=self.f.copy()
        f.iloc[::2,0]=108.
        p=Panel(f,f)
        w=risk_weights(p)
        self.assertTrue((w[252:].sum(axis=1)<1).all())
        self.assertTrue((w[252:]<=p.targets['Adaptive'][252:]).all())

    def test_constant_prices_and_stress(self):
        for region in ['US','IN']:
            p=Panel(self.f,self.f,region)
            for key in p.targets:
                x=p.run(key,270,500,detail=True)
                self.assertAlmostEqual(x['net'],-100*x['fees']/CAPITAL)
                self.assertLess(p.run(key,270,500,scale=2)['net'],x['net'])
                self.assertAlmostEqual(x['dd'],-x['net'])
                self.assertAlmostEqual(sum(t['charge'] for t in x['fills']),x['fees'])
        self.assertGreater(charge(20000.,True,0,1,'IN'),charge(20000.,True,1,1,'IN'))

    def test_budget(self):
        for region in ['US','IN']:
            units=[100,0]
            cash,orders=trade(0.,units,[100.,50.],[0.,1.],2,region)
            self.assertGreaterEqual(cash,0.)
            self.assertEqual(units[0],0)
            self.assertLess(orders[0][1],0)
            self.assertGreater(orders[-1][1],0)
            with self.assertRaises(ValueError):
                trade(10.,units,[100.,50.],[1.,.1],1,region)

    def test_price_validation(self):
        f=pd.DataFrame(100.,index=self.f.index,columns=['Open','Close','High','Low','Volume'])
        f.iloc[400,2]-=1e-12
        corrected,errors=bounds(f)
        self.assertEqual(len(errors),1)
        self.assertTrue(corrected.Close.equals(f.Close))
        self.assertTrue(corrected.Open.equals(f.Open))
        f.iloc[400,2]-=1
        with self.assertRaises(ValueError):
            bounds(f)
        with self.assertRaises(ValueError):
            eligible({'a':f,'b':corrected},['a','b'],2,str(f.index[-1].date()))

    @unittest.skipUnless(OUT.exists(),'Research archives missing')
    def test_frozen_rules_and_reproduction(self):
        self.assertEqual(protocol(),json.loads(PLAN.read_text())['protocol'])
        self.assertEqual(spec(),json.loads(ADD.read_text())['protocol'])
        original=json.loads(REPORT.read_text())
        extended=json.loads(OUT.read_text())
        for name in ['BANKBEES.NS','CPSEETF.NS']:
            for x,y in zip(original['groups'][name]['runs'],extended['groups']['Recent '+name]['runs']):
                for k in x['full']:
                    for metric in ('net','dd','fees','trades'):
                        self.assertEqual(x['full'][k][metric],y['full'][k][metric])
        for g in extended['groups'].values():
            self.assertEqual(len(g['runs']),4)
            for x in g['runs']:
                self.assertEqual(x['passed'],all(x['checks'].values()))
                self.assertEqual(x['tests']['Equity']['both'],sum(
                    b['Adaptive']['net']>b['Equity']['net'] and b['Adaptive']['dd']<b['Equity']['dd'] for b in x['blocks']))

    @unittest.skipUnless(OUT.exists(),'Research archives missing')
    def test_ui_research_only(self):
        from streamlit.testing.v1 import AppTest
        with patch('desk.v52_ui.worker') as worker,patch('desk.v52_ui.storage') as store:
            store.return_value.read.return_value=(None,None)
            app=AppTest.from_file(str(ROOT/'main.py'),default_timeout=30).run()
            app.segmented_control(key='v52_view').set_value('Results').run()
            app.radio(key='desk_study').set_value('V5.4 adaptive exposure').run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(len(app.dataframe[0].value),5)
            self.assertEqual(len(app.get('plotly_chart')),1)
            app.selectbox(key='v54_sample').set_value('US').run()
            app.selectbox(key='v54_scenario').set_value(3).run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(len(app.dataframe[1].value),8)
            worker.return_value.enable.assert_not_called()
            worker.return_value.disable.assert_not_called()
            store.return_value.save.assert_not_called()
