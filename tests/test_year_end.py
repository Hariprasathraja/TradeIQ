import unittest
from unittest.mock import patch
from copy import deepcopy
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import year_end as y
from desk.year_end_history import e,trial


def at(day):
    return pd.Timestamp(day+' 18:00',tz='Asia/Kolkata')


def example():
    rows = [dict(day=d,late=False,refs={'primary':d},stamp=at(d).isoformat()) for d in y.DAYS]
    state = dict(observations=[dict(timestamp=r['stamp'],sources={r['day']:r['day']}) for r in rows],
                 curve=[dict(date=d,late=False,values={}) for d in y.DAYS])
    return rows,state


class Deadline(unittest.TestCase):
    def test_cutoff_and_late(self):
        rows,state = example()
        self.assertEqual(y.snapshot(rows,state,at(y.DAYS[0]))['scored'],0)
        self.assertEqual(y.snapshot(rows,state,at(y.END))['scored'],2)
        rows[1].update(stamp=at(y.END).isoformat(),late=True)
        rows[2].update(stamp=at('2027-01-01').isoformat(),late=True)
        state['observations'][2]['timestamp']=rows[2]['stamp']
        report = y.snapshot(rows,state,at('2027-01-02'))
        self.assertEqual(report['scored'],1)
        self.assertEqual(report['dates'][1]['V8.1'],'Late')
        self.assertEqual(report['dates'][2]['V8.1'],'Missed deadline')
        self.assertEqual(report['dates'][2]['V7.0'],'Missed deadline')
        self.assertEqual(len(report['paper']),2)

    def test_reject_gap_and_changed_file(self):
        rows,state = example()
        with self.assertRaises(ValueError):
            y.snapshot(rows[1:],state,at(y.END))
        rows[2]['refs']['primary']='different'
        with self.assertRaises(ValueError):
            y.snapshot(rows,state,at(y.END))

    def test_periods_and_checks(self):
        periods = y.historical(trial.locked()[1])
        self.assertEqual(len(periods),9)
        self.assertEqual(len(y.comparison(periods)),18)
        self.assertEqual(y.summarize(periods),dict(total=9,valid=8,profit=8,ahead=3,safer=7,
                                                  joint=3,final=1,all_checks=0))
        for a,b in zip(periods,periods[1:]):
            self.assertLess(a['end'],b['start'])
            self.assertEqual(a['end'],b['signal'])
        for p in periods:
            self.assertEqual([c['session'] for c in p['checks']],list(e.CHECKS))
        with self.assertRaises(ValueError):
            y.historical('wrong plan')

    def test_replay_matches_evidence(self):
        with patch('requests.get',side_effect=AssertionError('network')):
            self.assertEqual(y.history.replay()['periods'],y.historical(trial.locked()[1]))

    def test_no_automatic_promotion(self):
        rows,state = example()
        doc = y.snapshot(rows,state,at(y.END))
        self.assertTrue(doc['decision'].startswith('Paper only'))
        periods = deepcopy(y.historical(trial.locked()[1]))
        for p in periods:
            p['checks'][-1]['costs']['Double costs']['valid']=False
        self.assertEqual(y.summarize(periods)['joint'],0)

    def test_dashboard_with_two_simulated_closes(self):
        with patch('requests.get',side_effect=AssertionError('network')):
            report = y.review()
            seed = report['forward'][0]
            report['forward'] = [seed]
            for n in (1,2):
                prev = report['forward'][-1]
                bars = [[r[4]]*5+[r[5]] for r in prev['bars']]
                history = trial.locked()[0]['warmup']+[r['bars'] for r in report['forward']]
                values = e.step(history,prev['values'],n,y.DAYS[n],bars)
                report['forward'].append(dict(day=y.DAYS[n],bars=bars,values=values))
            report['scored']=2
            with patch.object(y,'review',return_value=report):
                app = AppTest.from_string('from desk.year_end import panel\npanel()',default_timeout=30).run()
                self.assertFalse(app.exception,list(app.exception))
                self.assertEqual(len(app.get('download_button')),1)
                self.assertEqual(len(app.dataframe[1].value),8)
                self.assertTrue(any('2 of 2' in c.value for c in app.caption))
