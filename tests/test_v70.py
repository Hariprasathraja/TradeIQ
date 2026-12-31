import json
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import pandas as pd
from data.market import COLUMNS
from desk import v70,v70_study as study,v70_extra as extra,v70_forward as fw,v70_monitor as monitor
from desk.v70_plan import PLAN,prices,locked,universe
from desk.v70_view import export,checkpoints,differences
from desk.v69 import run as prior
from desk.v64 import Trial


class Strategy(TestCase):
    def test_rosters(self):
        doc = json.loads(PLAN.read_text())
        self.assertEqual(universe(doc['excluded']),locked())
        ms = [m for c in doc['lists'].values() for m in c['members']]
        self.assertEqual(len({m['isin'][:7] for m in ms}),120)
        self.assertFalse(set(doc['excluded']).intersection(m['symbol'][:-3] for m in ms))

    def test_weights(self):
        self.assertEqual(v70.weights(np.ones(10)).tolist(),[.2]*5+[0.]*5)
        with self.assertRaises(ValueError):
            v70.weights(np.full(10,np.nan))

    def test_controls_and_no_lookahead(self):
        dates = pd.bdate_range('2021-01-01',periods=631)
        names = list('abcdefghij')
        def bar(i):
            x = np.linspace(100,100+i*3,len(dates))
            return pd.DataFrame(dict(Open=x,Close=x,Volume=1e6),index=dates)
        t = Trial({s:bar(i) for i,s in enumerate(['idx','gold',*names])},'idx','gold',names)
        s = v70.SETTINGS[0]
        r = v70.run(t,{},127,631,s)
        prev = prior(t,{},127,631,s)
        for name in ('Price','Combined','ETF','GoldMix','Select'):
            self.assertEqual(r['full'][name],prev['full'][name])
        t.m.price['Close'][127:,1] *= 5
        self.assertEqual(r['audit'],v70.run(t,{},127,631,s)['audit'])

    def test_integrity(self):
        with patch.object(study,'hashes',return_value={}):
            with self.assertRaises(ValueError):
                study.read()

    def test_no_reclassification(self):
        raw = study.read()
        self.assertFalse(raw['passed'])
        p = raw['panels']
        more = extra.verified()
        self.assertFalse(more['eligible'])
        for k in more['panels']:
            self.assertFalse(p[k]['complete'])
        self.assertEqual(sum(x['complete'] for x in p.values()),2)

    def test_gate(self):
        p = {k:dict(complete=True,runs=[dict(passed=True) for s in v70.SETTINGS]) for k in range(12)}
        self.assertTrue(v70.qualify(p))
        p[3]['runs'][1]['passed'] = False
        self.assertFalse(v70.qualify(p))
        del p[3]
        self.assertFalse(v70.qualify(p))

    def test_export_and_deltas(self):
        m = {k:p for k,p in study.read()['panels'].items() if p['complete']}
        table = pd.read_csv(StringIO(export(m,extra.verified()['panels'])))
        self.assertEqual(len(table),4*4*len(v70.LABELS))
        for p in m.values():
            values = list(differences(p['runs'][0]).values())
            self.assertAlmostEqual(sum(values[:3]),values[-1],delta=.021)

    def test_split_blocks_wrong_volume(self):
        f = study.load(prices('2023'))['GPIL.NS']
        f.loc['2024-01-01','Volume'] += 5
        with self.assertRaises(ValueError):
            extra.split(f)

    def test_rename_no_overwrite(self):
        f = study.load(prices('2024'))['IIFLCAPS.NS']
        f.loc['2024-12-03','Volume'] = 1
        with self.assertRaises(ValueError):
            extra.rename(f,study.funds()[1][study.INDEX])


class Forward(TestCase):
    def setUp(self):
        self.x = json.loads(fw.INITIAL.read_text())
        self.days = fw.dates_between(pd.Timestamp(fw.START),pd.Timestamp('2028-01-15'))
        self.data = {s:pd.DataFrame([v[-1]]*len(self.days),index=self.days,columns=COLUMNS)
                     for s,v in self.x['history'].items()}
        self.frame = pd.DataFrame([dict(**dict(zip(fw.FIELDS,v[-1])),PrvsClsgPric=v[-1][3],
            ISIN=self.x['ids'][s]) for s,v in self.x['history'].items()],
            index=[s[:-3] for s in self.x['history']])

    def reader(self,day):
        return self.frame,dict(date=str(day.date()))

    def advance(self,i,x=None,hour=17):
        stamp = self.days[i].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=hour)
        return fw.advance(x or self.x,self.data,stamp,self.reader)

    def test_signal_locked(self):
        fw.verify(self.x)
        self.assertEqual(self.x['receipt'],monitor.START_RECEIPT)
        self.assertFalse(self.x['fills'])
        self.assertEqual(sum(q>0 for q in self.x['books']['Stocks']['requested']),4)
        with self.assertRaises(ValueError):
            fw.initialize(pd.Timestamp('2026-12-28',tz='Asia/Kolkata'))

    def test_before_close(self):
        with self.assertRaises(ValueError):
            self.advance(1,hour=16)

    def test_missing_bar(self):
        del self.data[fw.GOLD]
        with self.assertRaises(ValueError):
            self.advance(1)
        fw.verify(self.x)

    def test_identity_mismatch(self):
        self.frame.loc['NIFTYBEES','ISIN']='wrong'
        with self.assertRaises(ValueError):
            self.advance(1)

    def test_adjustment(self):
        self.data[fw.INDEX].loc[self.days[0],'Close'] /= 1.01
        x = self.advance(1)
        self.assertEqual(len(x['adjustments']),1)
        self.data[fw.INDEX].loc[self.days[0],'Close'] *= .8
        with self.assertRaises(ValueError):
            self.advance(1)

    def test_history_gap_and_duplicate(self):
        y = self.advance(4)
        self.assertEqual(sum(row['late'] for row in y['curve']),3)
        self.assertIs(self.advance(4,y),y)
        with self.assertRaises(ValueError):
            self.advance(40)
        self.assertEqual(len(self.x['curve']),0)

    def test_chain(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)
            (p/fw.INITIAL.name).write_bytes(fw.INITIAL.read_bytes())
            y = self.advance(1)
            path = p/('close-'+y['last']+'.json')
            path.write_text(json.dumps(y))
            self.assertEqual(monitor.read(p),y)
            y['observations'][0]['prior'] = 'different'
            path.write_text(json.dumps(fw.seal(y)))
            with self.assertRaises(ValueError):
                monitor.read(p)

    def test_full_observation(self):
        y = self.x
        for n in (5,21,43,63,89,115,126,153,180,205,226,247,252):
            y = self.advance(n,y)
            fw.verify(y)
        self.assertEqual(len(y['curve']),252)
        self.assertTrue(all(sum(b['qty'])==0 and b['cash']>=0 for b in y['books'].values()))
        self.assertEqual(checkpoints(y)[-1]['Status'],'Late records')
        self.assertTrue(all(row['net']<fw.CAPITAL for row in y['curve'][-1]['values'].values()))
        self.assertIs(self.advance(253,y),y)

    def test_no_weekend_fetch(self):
        w = monitor.Observer()
        with patch.object(monitor,'enabled',return_value=True),patch.object(monitor,'ist_now',
                return_value=pd.Timestamp('2026-12-26 19:00',tz='Asia/Kolkata')),patch.object(monitor,'historical_many') as fetch:
            self.assertIn('Waiting',w.tick(None))
            fetch.assert_not_called()
