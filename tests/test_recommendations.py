from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import recommendations as r, recommendation_view as view

s = r.trial


def at(time):
    return pd.Timestamp(time,tz=r.IST)


class Recommendations(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.anchor=s.source.read()[:1]
        cls.doc=s.locked()
        cls.history=s.source.locked()[0]['warmup']

    def scenario(self,n=1):
        obs=deepcopy(self.anchor)
        for d in s.DAYS[:n]:
            bars=[[a[4]]*5+[a[5]] for a in obs[-1]['bars']]
            obs.append(dict(day=d,bars=bars,late=False,receipt=d,stamp=d+'T17:10:00+05:30'))
        return obs,s.compare(self.doc,self.history,obs)

    def test_before_signal_and_expiry(self):
        x=r.explain(at('2026-12-30 10:45'),*self.scenario(0),True)
        self.assertEqual(x['status'],'Wait')
        self.assertNotIn('orders',x)
        obs,data=self.scenario()
        for t in ('2026-12-30 17:11','2026-12-31 08:59'):
            y=r.explain(at(t),obs,data,True)
            self.assertEqual(y['status'],'Buy')
            self.assertGreaterEqual(y['orders']['cash'],0)
            self.assertEqual(y['next_day'],'2026-12-31')
        for t in ('2026-12-31 09:00','2026-12-31 17:00','2027-01-01 08:59'):
            y=r.explain(at(t),obs,data,True)
            self.assertEqual(y['status'],'Wait')
            self.assertNotIn('orders',y)

    def test_blocked_states(self):
        obs,data=self.scenario()
        t=at('2026-12-30 18:00')
        self.assertNotIn('prices',r.explain(t,obs,data,False))
        obs[-1]['late']=True
        self.assertNotIn('orders',r.explain(t,obs,data,True))
        obs[-1]['late']=False
        with self.assertRaises(ValueError):
            r.explain(at('2026-12-30 17:00'),obs,data,True)
        obs[-1]['receipt']='wrong'
        with self.assertRaises(ValueError):
            r.explain(t,obs,data,True)
        self.assertEqual(r.explain(at('2027-01-29 18:00'),*self.scenario(22),True)['status'],'Wait')

    def test_hold_and_sell(self):
        obs,data=self.scenario(2)
        x=r.explain(at('2026-12-31 18:00'),obs,data,True)
        self.assertEqual(x['status'],'Hold')
        self.assertNotIn('orders',x)
        b=data['rows'][-1]['values']['Base'][s.NAME]
        b.update(pending=[-20,10],action='Protect')
        saved=deepcopy(data)
        y=r.explain(at('2026-12-31 18:00'),obs,data,True)
        self.assertEqual(y['status'],'Rebalance')
        self.assertEqual([x['units'] for x in y['orders']['lines']],[-20,10])
        self.assertEqual(saved,data)
        b.update(pending=[-20,0])
        self.assertEqual(r.explain(at('2026-12-31 18:00'),obs,data,True)['status'],'Sell')

    def test_budget_and_reserve(self):
        for money in (1,100,1000,10000,100000,10000000):
            for weights in ((.7,.3),(.4,.4)):
                x=r.practice([287.34,102.52],[6553912,25067558],money,weights)
                self.assertAlmostEqual(x['cash']+x['buys']+x['fees'],money)
                self.assertGreaterEqual(x['cash']+1e-7,money*(1-sum(weights)))
                self.assertEqual(x['sales'],0)
        x=r.practice([287.34,102.52],[6553912,25067558],10000,[.70,.30])
        self.assertEqual([i['units'] for i in x['lines']],[24,29])
        self.assertAlmostEqual(x['cash'],118.79,places=2)
        self.assertTrue(r.practice([100,100],[100,100],5000,[.7,.3])['capped'])
        self.assertEqual(view.rupees(100000),'₹1,00,000')
        with self.assertRaises(ValueError):
            r.practice([287,103],[1000,1000],-1,[.7,.3])

    def test_ui_and_navigation(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'),patch('desk.v81_view.watch'), \
                patch('requests.get',side_effect=AssertionError('unexpected network')), \
                patch.object(s.source,'once',side_effect=AssertionError('paper write')), \
                patch.object(r,'current',return_value=r.explain(at('2026-12-30 10:45'),*self.scenario(0),True)):
            app=AppTest.from_file(str(s.source.BASE/'main.py'),default_timeout=35)
            app.query_params['study']='v81'
            app.run()
            self.assertFalse(app.exception,list(app.exception))
            app.button(key='rec_shortcut').click().run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertEqual(app.session_state['page'],'Recommendations')
            app.number_input(key='practice_budget').set_value(25000).run()
            self.assertEqual(app.number_input(key='practice_budget').value,25000)
            self.assertFalse(app.exception,list(app.exception))
            app.button(key='nav_link_donut_large').click().run()
            self.assertEqual(app.session_state['page'],'Portfolio desk')
            self.assertFalse(app.exception,list(app.exception))

    def test_platform_actions_follow_symbol_not_order(self):
        data=dict(status='Rebalance',orders={'lines':[
            dict(symbol='GOLDBEES',units=-7),dict(symbol='NIFTYBEES',units=1)]})
        rows=list(view.instrument_rows(data))
        self.assertEqual(rows,[('NIFTYBEES','Nippon India ETF Nifty 50 BeES','Paper buy · 1 unit'),
                               ('GOLDBEES','Nippon India ETF Gold BeES','Paper sell · 7 units')])
        data['status']='Wait'
        self.assertEqual([x[2] for x in view.instrument_rows(data)],['Watch only','Watch only'])
        data.update(status='Hold',held=[2,0])
        self.assertEqual([x[2] for x in view.instrument_rows(data)],['Hold','No order'])
        self.assertEqual(tuple(s.removesuffix('.NS') for s in r.trial.e.ASSETS),view.SYMBOLS)

    def test_unverified(self):
        with patch('desk.v81_view.watch'),patch.object(r,'current',side_effect=ValueError('bad prices')):
            app=AppTest.from_string('from desk.recommendation_view import panel\npanel()',default_timeout=30).run()
            self.assertFalse(app.exception,list(app.exception))
            self.assertFalse(app.number_input)
            html=''.join(x.proto.body for x in app.get('html'))
            self.assertEqual(html.count('Watch only'),2)
            for symbol in r.NAMES:
                self.assertIn('https://zerodha.com/markets/etf/NSE/'+symbol+'/',html)
                self.assertIn(view.FUNDS[symbol],html)
            self.assertTrue(any('could not be verified' in i.proto.body for i in app.get('html')))
