from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import stock_plans as plans, stock_plan_view as view


DAY = pd.Timestamp('2026-12-29')


def at(time):
    return pd.Timestamp(time, tz='Asia/Kolkata')


def market(regime='Defensive'):
    names = ['ONE.NS', 'TWO.NS', 'THREE.NS']
    panel = SimpleNamespace(dates=pd.bdate_range(end=DAY, periods=63), names=names, regime=lambda i: regime,
                            daily=np.random.default_rng(12).normal(size=(63, 3)))

    def scan(i):
        return [dict(symbol=name, sector='Auto' if index<2 else 'Tech',
                     rank=index+1, status='Eligible' if regime!='Risk off' else 'Avoid',
                     price=500., atr=10., forecast=.07, strength=.12, sector_return=.04,
                     checks={'Market permits entries': regime!='Risk off'})
                for index, name in enumerate(names)]
    return SimpleNamespace(p=panel, model=SimpleNamespace(p=panel, scan=scan))


def display(stamp, budget):
    scan = dict(plans.screen(market(), budget), differences=0)
    return plans.timed(scan, DAY, at(stamp))


class StockPlans(TestCase):
    def test_timing_and_rollover(self):
        early = display('2026-12-30 08:59:59', 100000)
        self.assertEqual(len(early['active']), 2)
        self.assertEqual(early['entry'], pd.Timestamp('2026-12-30'))
        self.assertEqual(early['exit'], pd.Timestamp('2027-02-26'))
        self.assertEqual(display('2026-12-30 09:00', 100000)['active'], [])
        with self.assertRaises(ValueError):
            display('2026-12-30 17:00', 100000)
        with self.assertRaises(ValueError):
            display('2026-12-29 16:00', 100000)

    def test_holiday_weekend(self):
        result = plans.timed({'rows':[]}, pd.Timestamp('2026-12-24'), at('2026-12-27 12:00'))
        self.assertEqual(result['entry'], pd.Timestamp('2026-12-28'))
        self.assertFalse(result['expired'])

    def test_risk_prices_and_costs(self):
        for regime, limit, exposure in [('Defensive', .0025, .40), ('Trend', .005, .75)]:
            s = plans.screen(market(regime), 100000)
            self.assertLessEqual(s['amount'], exposure*100000)
            self.assertLessEqual(s['loss'], 2000)
            self.assertIn('Sector', view.reason(s['rows'][1]))
            self.assertIsNone(s['rows'][1]['plan'])
            for row in s['rows']:
                self.assertNotIn('scenario', row)
                p = row['plan']
                if p:
                    self.assertEqual((p['low'], p['high'], p['stop'], p['target']),
                                     (497.5, 502.5, 480., 558.75))
                    self.assertLessEqual(p['loss'], limit*100000)
                    self.assertLessEqual(p['basis'], 15000)
                    self.assertGreater(p['basis'], p['high']*p['qty'])
                    self.assertGreater(p['gap'], p['loss'])
                    self.assertGreaterEqual(p['rr'], 1.8)

    def test_no_forced_pick(self):
        for m, cash in [(market('Risk off'), 100000), (market(), 10000)]:
            self.assertEqual(plans.screen(m, cash)['amount'], 0)
        with self.assertRaises(ValueError):
            plans.screen(market(), -10)

    def test_unverified_or_paused(self):
        with patch.object(plans.source.forward_evidence, 'verify'), \
                patch.object(plans.source, 'snapshot') as read, \
                patch.object(plans.source, 'version', return_value='v'), \
                patch.object(plans.source, 'DAILY'):
            book = dict(last='2026-12-29', halted=True, sat={'halted':False},
                        observations=[{'data':'recorded'}], version='v')
            with self.assertRaises(ValueError):
                plans.verified(DAY, book)
            read.assert_not_called()
            book['halted'] = False
            read.return_value.p.dates = [DAY]
            read.return_value.p.names = list(plans.source.UNIVERSE)
            read.return_value.data_id = 'revised'
            with self.assertRaises(ValueError):
                plans.verified(DAY, book)

    def test_exchange_mismatch(self):
        panel = SimpleNamespace(names=['ONE.NS'], o=np.array([[98]]), h=np.array([[105]]),
                                l=np.array([[96]]), c=np.array([[100]]), v=np.array([[120]]))
        with patch.object(plans, 'archive_path') as path, patch.object(plans.feed, 'parse'), \
                patch.object(plans.feed, 'official', return_value=('id', 97, [98,105,96,100,119])):
            path.return_value.read_bytes.return_value = b'archive'
            pin = path.return_value.with_suffix.return_value
            pin.read_text.return_value = plans.sha256(b'archive').hexdigest()
            self.assertEqual(plans.exchange_check(panel, DAY), 1)
            panel.c[0,0] = 101
            with self.assertRaises(ValueError):
                plans.exchange_check(panel, DAY)
            panel.c[0,0] = 100
            pin.read_text.return_value = 'changed'
            with self.assertRaises(ValueError):
                plans.exchange_check(panel, DAY)

    def test_cards_expire_and_resize(self):
        with patch.object(view, 'current') as read, patch('requests.get', side_effect=AssertionError):
            read.side_effect = lambda cash: display('2026-12-29 18:00', cash)
            app = AppTest.from_string('from desk.recommendation_view import panel\npanel()', default_timeout=30)
            app.query_params['asset'] = 'stocks'
            app.run()
            self.assertFalse(app.exception, list(app.exception))
            html = lambda: ''.join(x.proto.body for x in app.get('html'))
            self.assertIn('Conditional paper buy', html())
            self.assertIn('Stop-loss per share', html())
            self.assertNotIn('TWO', html())
            read.side_effect = lambda cash: display('2026-12-30 09:00', cash)
            app.run()
            self.assertIn('Expired example', html())
            self.assertNotIn('Conditional paper buy', html())
            app.number_input(key='stock_budget').set_value(10000).run()
            self.assertNotIn('Expired example', html())
            read.side_effect = ValueError('incomplete')
            app.run()
            self.assertTrue(app.warning)
            self.assertFalse(app.exception, list(app.exception))
            self.assertNotIn('Stop-loss', html())
