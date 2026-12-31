from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,MagicMock
import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import feed_retry as retry, price_recovery as p, v77, v81_monitor as f
from desk.v77_sources import DATES


class Missing(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ids = v77.initial()['ids']
        cls.raw = v77.verified(v77.ROOT/'sample.json')['provider']
        cls.days = list(DATES[DATES>=pd.Timestamp('2026-12-17')][:4])
        frame = v77.feed.parse(v77.blob(cls.days[0],'primary')[0],cls.days[0])
        cls.anchor = {s:p.fw.checked(frame,s,k)[0].tolist() for s,k in cls.ids.items()}

    def test_real_gap_and_following_session(self):
        original = deepcopy(self.raw)
        data,_,proof = p.resolve(self.ids,self.anchor,self.days,self.raw,v77.inputs)
        for day in self.days[1:3]:
            token = str(day.date())
            rows = proof['sessions'][token]['recovered']
            self.assertEqual(set(rows),set(p.ASSETS))
            for s in p.ASSETS:
                self.assertEqual(rows[s],data[s][token])
                self.assertNotIn(token,self.raw[s])
        self.assertEqual(data[p.fw.INDEX]['2026-12-18'][3],294.23)
        self.assertEqual(data[p.fw.GOLD]['2026-12-21'][3],102.40)
        self.assertEqual(self.raw,original)
        frame = v77.feed.parse(v77.blob(self.days[-2],'primary')[0],self.days[-2])
        last = {s:p.fw.checked(frame,s,k)[0].tolist() for s,k in self.ids.items()}
        _,_,x = p.resolve(self.ids,last,self.days[-2:],self.raw,v77.inputs)
        self.assertEqual(set(x['prior_from_ledger']),set(p.ASSETS))
        self.assertFalse(x['sessions']['2026-12-22']['recovered'])

    def test_no_missing_stock_or_conflicting_etf_replacement(self):
        bad = deepcopy(self.raw)
        del bad['HNDFDS.NS']['2026-12-18']
        with self.assertRaisesRegex(ValueError,'stock prices'):
            p.resolve(self.ids,self.anchor,self.days,bad,v77.inputs)
        bad = deepcopy(self.raw)
        bad[p.fw.INDEX]['2026-12-18'] = [291,295,289,291,1000]
        with self.assertRaises(ValueError):
            p.resolve(self.ids,self.anchor,self.days,bad,v77.inputs)
        bad[p.fw.INDEX]['2026-12-18'][3] = None
        with self.assertRaises(ValueError):
            p.resolve(self.ids,self.anchor,self.days,bad,v77.inputs)

    def test_wrong_chain_identity_or_volume(self):
        anchor = deepcopy(self.anchor)
        anchor[p.fw.GOLD][3] += .01
        with self.assertRaisesRegex(ValueError,'chain'):
            p.resolve(self.ids,anchor,self.days,self.raw,v77.inputs)
        with self.assertRaisesRegex(ValueError,'roster'):
            p.resolve(dict(self.ids,**{p.fw.GOLD:'wrong'}),self.anchor,self.days,self.raw,v77.inputs)
        def changed(day):
            raw,refs = v77.inputs(day)
            raw['delivery'] = raw['delivery'].replace(b'5481401,',b'5481402,')
            return raw,refs
        with self.assertRaises(ValueError):
            p.resolve(self.ids,self.anchor,self.days,self.raw,changed)

    def test_temporary_ledger_replay(self):
        # Omit two ETF rows from a copy of a complete sample. No change to the actual study.
        now = pd.Timestamp('2026-12-29 18:07',tz='Asia/Kolkata')
        worker = p.paper.Observer()
        source = p.audit.read(next(p.audit.DIR.glob('20261229T180311608012-*.json')))
        with TemporaryDirectory() as temp, patch.object(p.paper,'ist_now',return_value=now), \
                patch.object(worker,'active',return_value=True),patch.object(p.paper,'enabled',return_value=True), \
                patch('requests.get',side_effect=AssertionError('No network')):
            path = Path(temp)
            for name in [p.fw.INITIAL.name,'close-2026-12-28.json']:
                (path/name).write_bytes((p.paper.DIR/name).read_bytes())
            for ref in ['daily','delivery']:
                name = source['checks'][0]['sources'][ref]['url'].split('/')[-1]
                for suffix in ('','.sha256'):
                    (path/(name+suffix)).write_bytes((p.audit.DIR/(name+suffix)).read_bytes())
            for s in p.ASSETS:
                del source['provider'][s]['2026-12-29']
            old = p.paper.read(path)
            data = {s:pd.DataFrame.from_dict(rows,orient='index',columns=p.fw.COLUMNS)
                    for s,rows in source['provider'].items()}
            for frame in data.values():
                frame.index = pd.to_datetime(frame.index)
            review = p.audit.capture(old,data,now,'Blocked','Missing provider cross-check for '+p.fw.INDEX,folder=path)
            body = review.read_bytes()
            with worker.review_lock:
                self.assertIn('progress',p.recover(worker,path,path))
            with patch.object(p.paper,'enabled',side_effect=[True,True,False]):
                self.assertIsNone(p.recover(worker,path,path))
            self.assertEqual(p.paper.read(path),old)
            self.assertIn('Recorded',p.recover(worker,path,path))
            new = p.paper.read(path)
            self.assertIsNone(p.recover(worker,path,path))
            self.assertEqual(new['last'],'2026-12-29')
            actual = json.loads((p.paper.DIR/'close-2026-12-29.json').read_bytes())
            for k in ('books','history','curve','fills'):
                self.assertEqual(new[k],actual[k])
            p.replay(old,new,path)
            self.assertEqual(body,review.read_bytes())
            new['observations'][-1]['price_review']['prior_from_ledger']=['bad']
            p.fw.seal(new)
            with self.assertRaises(ValueError):
                p.replay(old,new,path)


class Delays(TestCase):
    def test_retry_frozen_real_inputs_in_isolation(self):
        watch = f.Watch()
        now = pd.Timestamp('2026-12-29 18:07',tz='Asia/Kolkata')
        original_read,original_collect = f.read,f.collect
        with TemporaryDirectory() as temp,patch.object(f,'ist_now',return_value=now), \
                patch.object(f.v70_monitor,'enabled',return_value=True),patch.object(watch,'active',return_value=True), \
                patch('requests.get',side_effect=AssertionError('No network')):
            root = Path(temp)
            with patch.object(f,'read',side_effect=lambda *a,**k:original_read(root)), \
                    patch.object(f,'collect',side_effect=lambda allow:original_collect(allow,root)):
                with patch.object(f.source,'fetch',side_effect=ValueError('Not yet published')):
                    with self.assertRaises(ValueError):
                        retry.retry_etfs(watch,now)
                self.assertFalse(original_read(root))
                retry.retry_etfs(watch,now)
                self.assertEqual(retry.retry_etfs(watch,now),'Current')
                rows = original_read(root,replay=True)
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['bars'],original_read()[0]['bars'])
                self.assertFalse(rows[0]['late'])

    def test_independent_backoff_and_pause(self):
        worker = retry.Retry(MagicMock(),MagicMock())
        one,two = MagicMock(side_effect=ValueError('delay')),MagicMock(return_value='Current')
        worker.jobs = [('one',None,one),('two',None,two)]
        now = pd.Timestamp('2026-12-29 18:00',tz='Asia/Kolkata')
        with patch.object(p.paper,'ist_now',return_value=now),patch.object(p.paper,'enabled',return_value=True):
            for t,gap in [(0,60),(60,120),(180,240),(420,300),(720,300)]:
                with patch.object(retry,'monotonic',return_value=t):
                    worker.cycle()
                    worker.cycle()
                self.assertEqual(worker.status['one'][1],gap)
            self.assertEqual(one.call_count,5)
            self.assertEqual(two.call_count,5)
            with patch.object(p.paper,'enabled',return_value=False):
                worker.cycle()
                self.assertFalse(worker.due)
            worker.done.set()
            worker.cycle()
            self.assertEqual(one.call_count,5)

    def test_no_fetch_when_paused_or_current(self):
        now = pd.Timestamp('2026-12-29 18:00',tz='Asia/Kolkata')
        worker = MagicMock()
        with patch.object(p.paper,'enabled',return_value=True),patch.object(p.paper,'read',return_value={'last':'2026-12-29','curve':[]}):
            self.assertEqual(retry.retry_paper(worker,now),'Current')
            self.assertIn('outside',retry.retry_paper(worker,now.replace(hour=16)))
            worker.active.return_value = False
            self.assertIn('Paused',retry.retry_paper(worker,now))
            self.assertIn('Paused',retry.retry_etfs(worker,now))
        worker.tick.assert_not_called()

    def test_guide(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'),patch('requests.get',side_effect=AssertionError('network')):
            page = AppTest.from_file(str(f.BASE/'main.py'),default_timeout=45)
            page.query_params['study']='v81'
            page.run()
            self.assertFalse(page.exception,list(page.exception))
            self.assertFalse(page.error,list(page.error))
            self.assertTrue(any('multiple versions' in e.label for e in page.expander))
            self.assertEqual(len(page.radio(key='desk_study').options),28)
