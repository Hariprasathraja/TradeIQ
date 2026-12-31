import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from desk import verified_volume as v, v81_monitor as forward, v77_monitor as quotes


class Volume(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = next(v.audit.DIR.glob('20261229T180311608012-*.json'))
        cls.review = v.audit.read(cls.path)
        cls.old = json.loads((v.paper.DIR/'close-2026-12-28.json').read_bytes())
        cls.now = pd.Timestamp(cls.review['stamp'])+pd.Timedelta(seconds=25)
        cls.day = pd.Timestamp('2026-12-29')
        cls.raw,cls.refs = v.evidence(cls.day,cls.review['checks'][0],v.audit.DIR,v.SUPPLEMENT,False)
        cls.previous = {s:b[-1][3] for s,b in cls.old['history'].items()}

    def validated(self,provider=None,raw=None,prior=None):
        return v.validate(self.day,self.old['ids'],prior or self.previous,
                          provider or self.review['provider'],raw or self.raw)

    def test_actual_sources_and_replay(self):
        before = self.path.read_bytes()
        old = deepcopy(self.old)
        new = v.reconcile(old,self.path,self.now)
        v.replay(old,new)
        self.assertEqual(self.old,old)
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(new['last'],'2026-12-29')
        self.assertEqual([r['late'] for r in new['curve']],[True,False])
        self.assertEqual(new['fills'],old['fills'])
        obs = new['observations'][-1]
        self.assertEqual(obs['timestamp'],self.now.isoformat())
        proof = obs['volume_review']['sessions']['2026-12-29']
        self.assertEqual(len(proof['changes']),7)
        self.assertEqual(proof['reports'],self.refs)
        self.assertEqual(self.refs,forward.read()[0]['refs'])
        self.assertEqual(forward.locked()[1],'9c6ad1440488a1163499ef9238be4055c14f94953cdcd0926d1643046bd3fcf0')
        batch = quotes.records()[0]['check']['bars']
        for s,bar in batch.items():
            self.assertEqual(new['history'][s][-1],bar[1:])
        self.assertEqual(v.audit.replay(self.path,old),'Blocked')
        proof['changes'][v.fw.INDEX]['nse'] += 1
        v.fw.seal(new)
        with self.assertRaises(ValueError):
            v.replay(old,new)

    def test_missing_or_invalid_yahoo(self):
        for k,bad in ((0,1.),(4,None),(4,0.),(4,1.5)):
            provider = deepcopy(self.review['provider'])
            provider[v.fw.INDEX]['2026-12-29'][k] = bad
            with self.assertRaises(ValueError):
                self.validated(provider)
        data = deepcopy(self.review['provider'])
        del data[v.fw.GOLD]['2026-12-28']
        with self.assertRaises(ValueError):
            self.validated(data)

    def test_adjustment_and_prior_mismatch(self):
        data = deepcopy(self.review['provider'])
        data[v.fw.GOLD]['2026-12-28'][3] *= .99
        with self.assertRaises(ValueError):
            self.validated(data)
        prior = self.previous.copy()
        prior[v.fw.INDEX] += .01
        with self.assertRaises(ValueError):
            self.validated(prior=prior)

    def test_exchange_disagreement(self):
        raw = self.raw.copy()
        raw['delivery'] = raw['delivery'].replace(b'11547427,',b'11547428,')
        self.assertNotEqual(raw,self.raw)
        with self.assertRaises(ValueError):
            self.validated(raw=raw)
        check = deepcopy(self.review['checks'][0])
        check['sources']['daily']['sha256'] = 'changed'
        with self.assertRaises(ValueError):
            v.evidence(self.day,check,v.audit.DIR,v.SUPPLEMENT,False)

    def test_missing_file_then_publication(self):
        early = next(v.audit.DIR.glob('20261229T171806044652-*.json'))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(FileNotFoundError):
                v.reconcile(self.old,early,self.now,root)
            def populate(day,key,target,online):
                self.assertEqual(day,self.day)
                self.assertTrue(online)
                url = v.FILES[key].format(day)
                path = target/'raw'/url.split('/')[-1]
                v.once(path,self.raw[key])
                v.once(path.with_name(path.name+'.sha256'),self.refs[key]['sha256'].encode())
                return self.raw[key],self.refs[key]
            with patch.object(v,'blob',side_effect=populate) as get:
                new = v.reconcile(self.old,early,self.now,root,online=True)
                self.assertTrue(get.called)
            v.replay(self.old,new,backup=root)

    def test_time_and_staleness(self):
        for t in [self.now.replace(hour=16),self.now-pd.Timedelta(minutes=1),self.now+pd.Timedelta(days=1)]:
            with self.assertRaises(ValueError):
                v.reconcile(self.old,self.path,t)
        for fields in [dict(outcome='Recorded'),dict(prior='other'),dict(reason='Missing prices')]:
            self.assertFalse(v.eligible_review(self.old,dict(self.review,**fields),self.now))

    def test_saved_dashboard_decision(self):
        new = json.loads((v.paper.DIR/'close-2026-12-29.json').read_bytes())
        v.replay(self.old,new)
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'),patch('desk.v76_view.gap_view'), \
                patch.object(v.paper,'read',return_value=new),patch('requests.get',side_effect=AssertionError('network')):
            for study in ('v76','v81'):
                app = AppTest.from_file(str(forward.BASE/'main.py'),default_timeout=45)
                app.query_params['study'] = study
                app.run()
                self.assertFalse(app.exception,list(app.exception))
                self.assertFalse(app.error,list(app.error))
                tables = [t.value for t in app.dataframe if 'NSE units used' in t.value.columns]
                self.assertEqual(len(tables),1)
                self.assertEqual(len(tables[0]),7)
                self.assertTrue(any('amended volume rule' in c.value for c in app.caption))

    def test_publish_exactly_once(self):
        worker = v.paper.Observer()
        with TemporaryDirectory() as tmp,patch.object(v.paper,'ist_now',return_value=self.now), \
                patch.object(v,'latest',return_value=self.path),patch.object(v.paper,'enabled',return_value=True), \
                patch('requests.get',side_effect=AssertionError('No network')):
            folder = Path(tmp)
            for name in [v.fw.INITIAL.name,'close-2026-12-28.json']:
                (folder/name).write_bytes((v.paper.DIR/name).read_bytes())
            with patch.object(worker,'active',return_value=True):
                with worker.review_lock:
                    self.assertIn('progress',v.post(worker,folder))
                with patch.object(v.paper,'enabled',side_effect=[True,True,False]):
                    self.assertIn('interrupted',v.post(worker,folder))
                self.assertEqual(v.paper.read(folder),self.old)
                self.assertIn('verified NSE',v.post(worker,folder))
                self.assertIn('Recorded through',v.post(worker,folder))
                self.assertEqual(len(list(folder.glob('close-*.json'))),2)
                v.replay(self.old,v.paper.read(folder))
