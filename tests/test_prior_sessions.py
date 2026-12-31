from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import pandas as pd

from desk import prior_sessions as r, v81_monitor as m


class PriorSessions(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.input = r.v77.initial()
        cls.path = next(r.audit.DIR.glob('20261229T170303871928-*.json'))
        cls.review = r.audit.read(cls.path)
        cls.stamp = pd.Timestamp(cls.review['stamp'])+pd.Timedelta(seconds=10)

    def test_exact_replay(self):
        result = r.prefix(self.input,self.path,self.stamp)
        r.verify_post(self.input,result)
        self.assertEqual(result['last'],'2026-12-28')
        self.assertEqual(len(result['curve']),1)
        self.assertTrue(result['curve'][0]['late'])
        self.assertTrue(result['fills'])
        self.assertTrue(all(t['late'] for t in result['fills']))
        self.assertEqual(result['observations'][0]['timestamp'],self.stamp.isoformat())
        self.assertEqual(self.input['curve'],[])
        self.assertEqual(m.locked()[1],'9c6ad1440488a1163499ef9238be4055c14f94953cdcd0926d1643046bd3fcf0')
        # Compare accounting to a reference replay of the original session in memory.
        data = {s:pd.DataFrame.from_dict(b,orient='index',columns=r.fw.COLUMNS)
                for s,b in self.review['provider'].items()}
        for f in data.values():
            f.index = pd.to_datetime(f.index)
        actual = r.fw.advance(self.input,data,pd.Timestamp(r.v77.verified(r.v77.REPORT)['stamp']),r.audit.archive_copy)
        for k in ('books','history','adjustments'):
            self.assertEqual(result[k],actual[k])
        for k in ('fills','curve'):
            self.assertEqual(result[k],[dict(a,late=True) for a in actual[k]])
        with self.assertRaises(ValueError):
            r.prefix(result,self.path,self.stamp)

    def test_wrong_clock(self):
        for t in (self.stamp.replace(hour=16),self.stamp-pd.Timedelta(minutes=1),
                  self.stamp+pd.Timedelta(days=1)):
            with self.assertRaises(ValueError):
                r.prefix(self.input,self.path,t)

    def test_cannot_ignore_one_bad_volume(self):
        bad = deepcopy(self.review)
        bad['provider'][r.fw.INDEX]['2026-12-28'][4] += 1
        with patch.object(r.audit,'read',return_value=bad):
            self.assertIsNone(r.prefix(self.input,self.path,self.stamp))

    def test_supplement_and_changed_inputs(self):
        bad = deepcopy(self.review)
        bad['checks'][0]['confirmed'] = 11
        with patch.object(r.audit,'read',return_value=bad):
            self.assertIsNone(r.prefix(self.input,self.path,self.stamp))
        with patch.object(r,'local',side_effect=ValueError('missing report')),self.assertRaises(ValueError):
            r.prefix(self.input,self.path,self.stamp)
        result = r.prefix(self.input,self.path,self.stamp)
        result['fills'][0]['late'] = False
        r.fw.seal(result)
        with self.assertRaises(ValueError):
            r.verify_post(self.input,result)

    def test_recovery_only_once(self):
        with TemporaryDirectory() as tmp, patch.object(r.paper,'ist_now',return_value=self.stamp), \
                patch.object(r.paper,'enabled',return_value=True),patch('requests.get',side_effect=AssertionError('network')):
            folder = Path(tmp)
            (folder/r.fw.INITIAL.name).write_bytes(r.fw.INITIAL.read_bytes())
            worker = r.paper.Observer()
            self.assertIn('Waiting',r.recover(worker,folder))
            with patch.object(worker,'active',return_value=True):
                with worker.review_lock:
                    self.assertIn('progress',r.recover(worker,folder))
                # Only use the first blocked attempt for this historical fixture.
                original = Path.glob
                def narrow(root,pattern):
                    if root==r.audit.DIR:
                        return iter([self.path])
                    return original(root,pattern)
                with patch.object(Path,'glob',narrow):
                    with patch.object(r.paper,'enabled',side_effect=[True,False]):
                        self.assertIn('interrupted',r.recover(worker,folder))
                    self.assertEqual(r.paper.read(folder),self.input)
                    self.assertIn('posted late',r.recover(worker,folder))
                    self.assertIn('No eligible',r.recover(worker,folder))
                result = r.paper.read(folder)
                r.verify_post(self.input,result)
                self.assertEqual(len(list(folder.glob('close-*.json'))),1)
