import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pandas as pd
from streamlit.runtime import Runtime
from streamlit.testing.v1 import AppTest

from desk import v77 as v, v77_monitor as monitor
from desk.v77_sources import inputs,blob


class Archives(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = v.initial()
        cls.raw,cls.meta = inputs(v.KNOWN)
        cls.provider = v.verified(v.ROOT/'sample.json')['provider']
        cls.prev = {s:round(q[-1][3],2) for s,q in cls.x['history'].items()}

    def assess(self,provider=None,raw=None,prev=None):
        return v.evaluate(v.KNOWN,self.x['ids'],prev or self.prev,
                          provider or self.provider,raw or self.raw)

    def test_replay_whole_sample(self):
        actual = v.study()
        doc = v.verified(v.REPORT)
        self.assertEqual(actual,{k:doc[k] for k in actual})
        self.assertEqual(len(actual['history']),10)
        self.assertEqual(sum(r['accepted'] for r in doc['history']),114)
        self.assertEqual(sum(bool(r['bars']) for r in doc['history']),7)
        self.assertEqual([r['day'] for r in doc['history'] if not r['bars']],
                         ['2026-12-18','2026-12-21','2026-12-22'])

    def test_volume_only_disagreement_is_separate(self):
        provider = deepcopy(self.provider)
        check = self.assess(provider)
        self.assertEqual(check['exact'],5)
        self.assertEqual(check['differences'],7)
        self.assertEqual(check['accepted'],12)
        self.assertEqual(check['bars']['NIFTYBEES.NS'][-1],11825544)
        self.assertEqual(provider,self.provider)
        self.assertEqual(self.x,v.initial())
        self.assertEqual(self.x['fills'],[])

    def test_volume_and_delivery_conflicts(self):
        for tag in ('daily','delivery'):
            raw = dict(self.raw)
            raw[tag] = raw[tag].replace(b'11825544',b'11825545')
            check = self.assess(raw=raw)
            self.assertEqual(check['confirmed'],11)
            self.assertFalse(check['bars'])
        raw = dict(self.raw)
        line = next(x for x in raw['delivery'].splitlines() if b',NIFTYBEES,EQ,' in x)
        fields = line.split(b',')
        fields[5] = str(int(fields[5])-1).encode()
        raw['delivery'] = raw['delivery'].replace(line,b','.join(fields))
        self.assertFalse(self.assess(raw=raw)['bars'])

    def test_price_prior_and_adjustments(self):
        s = 'NIFTYBEES.NS'
        for date,index,scale in [('2026-12-28',0,1.02),('2026-12-24',3,0.99),('2026-12-28',4,0)]:
            p = deepcopy(self.provider)
            p[s][date][index] *= scale
            self.assertFalse(self.assess(p)['bars'])
        self.assertFalse(self.assess(prev={**self.prev,s:self.prev[s]+.01})['bars'])

    def test_independent_parser_fail_closed(self):
        with patch.object(v,'independent',return_value={s:([1]*6,True) for s in self.x['ids']}):
            with self.assertRaisesRegex(ValueError,'Independent'):
                self.assess()
        with self.assertRaises(ValueError):
            v.independent(self.raw,v.KNOWN,{**self.x['ids'],'NIFTYBEES.NS':'bad'})
        raw = dict(self.raw,daily=self.raw['daily'].replace(b'28-Dec-2026',b'27-Dec-2026'))
        with self.assertRaises(ValueError):
            self.assess(raw=raw)

    def test_cache_and_result_tampering(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            path = root/'test.json'
            v.save(path,x='original')
            with self.assertRaises(ValueError):
                v.save(path,x='replacement')
            path.write_bytes(path.read_bytes().replace(b'original',b'modified'))
            with self.assertRaises(ValueError):
                v.verified(path)
            f = root/'raw'/'MTO_28122026.DAT'
            f.parent.mkdir()
            f.write_bytes(self.raw['delivery'])
            f.with_name(f.name+'.sha256').write_text('invalid')
            with self.assertRaises(ValueError):
                blob(v.KNOWN,'delivery',root,online=True)


class Observation(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = pd.Timestamp('2026-12-30 18:00',tz='Asia/Kolkata')
        x = v.initial()
        self.data = {s:pd.DataFrame([q[-1]]*3,columns=v.fw.COLUMNS,
                     index=[v.KNOWN,*v.FORWARD[:2]]) for s,q in x['history'].items()}

    def test_isolation_and_calendar(self):
        self.assertEqual(len(v.FORWARD),21)
        self.assertEqual(str(v.FORWARD[0].date()),'2026-12-29')
        self.assertNotIn(pd.Timestamp('2027-01-26'),v.FORWARD)
        worker = monitor.Watch(MagicMock())
        with patch.object(Runtime,'exists',return_value=True),patch.object(Runtime,'instance',return_value=MagicMock(spec=Runtime)),patch.object(worker,'start') as start:
            worker.resume()
            start.assert_not_called()
        with patch.object(v.fw,'historical_many') as fetch:
            monitor.collect(self.now,lambda:False,self.root)
            monitor.collect(self.now.replace(hour=16),lambda:True,self.root)
            monitor.collect(self.now-pd.Timedelta(days=2),lambda:True,self.root)
            fetch.assert_not_called()

    def test_first_check_preserved_late_and_blocked(self):
        def fake(day,*args,**kwargs):
            return dict(day=str(day.date()),bars={'ABC':[1]} if day==v.FORWARD[0] else {})
        with patch.object(v.fw,'historical_many',return_value=(self.data,{})) as fetch, \
             patch.object(v.fw,'ist_now',return_value=self.now),patch.object(v,'assess',side_effect=fake):
            monitor.collect(self.now,lambda:True,self.root)
            rows = monitor.records(self.root,True)
            self.assertEqual([d['late'] for d in rows],[True,False])
            self.assertEqual(monitor.status(rows),(0,'Criteria missed'))
            monitor.collect(self.now,lambda:True,self.root)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(rows,monitor.records(self.root))
        self.assertEqual(monitor.status([dict(late=False,check=dict(bars={'ABC':[1]}))]*21),
                         (21,'Ready for review'))

    def test_provider_outage_or_pause(self):
        with patch.object(v.fw,'historical_many',return_value=({},dict(error=True))):
            monitor.collect(self.now,lambda:True,self.root)
        with patch.object(v.fw,'historical_many',return_value=(self.data,{})), \
             patch.object(v.fw,'ist_now',return_value=self.now),patch.object(v,'assess',return_value={}):
            monitor.collect(self.now,iter([True,True,False]).__next__,self.root)
        self.assertFalse(monitor.records(self.root))

    def test_dashboard(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'), \
             patch.object(v.fw,'historical_many',side_effect=AssertionError('unexpected network')):
            page = AppTest.from_file(str(v.fw.ROOT/'main.py'),default_timeout=35)
            page.query_params['study']='v77'
            page.run()
            self.assertFalse(page.exception,list(page.exception))
            self.assertFalse(page.error,list(page.error))
            self.assertEqual(page.radio(key='desk_study').value,'V7.7 NSE validation')
            # The forward summary appears above the quote table once data arrives.
            quotes, = [item.value for item in page.dataframe
                       if 'V7.7 decision' in item.value.columns]
            self.assertEqual(len(quotes),12)
            self.assertEqual(set(quotes['Symbol']),set(v.initial()['ids']))
            if monitor.records():
                summary, = [item.value for item in page.dataframe
                            if {'Checked','Timing','Accepted'} <= set(item.value.columns)]
                self.assertEqual(len(summary),len(monitor.records()))
            page.selectbox(key='v77_date').set_value('2026-12-21').run()
            self.assertFalse(page.exception,list(page.exception))
            self.assertTrue(any('Incomplete session' in m.value for m in page.warning))
