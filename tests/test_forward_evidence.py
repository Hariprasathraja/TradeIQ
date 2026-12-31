import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import pandas as pd
from autonomous.store import PortfolioStore
from data.hybrid_quotes import local
from data.market import demo_data
from desk.forward_evidence import report, verify, digest, ledger_digest
from desk.model import UNIVERSE
from desk.trial_monitor import TrialMonitor
from desk.v52 import ETF, Limits
from desk.v52_data import paired
from desk.v52_forward import KEY, advance, record


class ForwardEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frames={n:demo_data(n,815) for n in [*UNIVERSE,ETF]}
        cls.m=paired(frames)
        cls.base=paired({n:f.iloc[:-42] for n,f in frames.items()})
        cls.now=local(cls.m.p.dates[-1])+pd.Timedelta(hours=19)
        cls.stamp=local(cls.base.p.dates[-1])+pd.Timedelta(hours=19)
        cls.cfg=Limits()

    def first(self):
        return json.loads(json.dumps(advance(self.base,self.cfg,self.stamp)))

    def test_receipt_and_ledger(self):
        s=self.first()
        self.assertEqual(report(s)['sessions'],0)
        self.assertIsNone(report(s)['performance'])
        self.assertEqual(len(s['observations'][0]['ranks']),32)
        self.assertEqual(advance(self.base,self.cfg,self.stamp,s),s)
        s['core']['cash']+=1
        with self.assertRaises(ValueError):
            verify(s)
        s=self.first()
        s['observations'][0]['ranks'][0]['price']+=1
        with self.assertRaises(ValueError):
            advance(self.m,self.cfg,self.now,s)
        s=self.first()
        s['trial']['protocol']['min_exits']=0
        with self.assertRaises(ValueError):
            report(s)

    def test_original_rankings_and_missed_reviews(self):
        s=self.first()
        later=advance(self.m,self.cfg,self.now,s)
        result=report(json.loads(json.dumps(later,allow_nan=False)))
        self.assertEqual(result['missed'],41)
        self.assertEqual(result['checkpoints'][0]['status'],'Missing')
        self.assertEqual(result['checkpoints'][1]['status'],'Pending')
        self.assertEqual(len(result['rankings']),1)
        p=self.m.p
        js=[p.names.index(r['symbol']) for r in s['observations'][0]['ranks'][:8]]
        self.assertAlmostEqual(result['rankings'][0]['top'],100*(p.c[-1,js]/p.o[-42,js]-1).mean())
        self.assertAlmostEqual(result['performance']['total'],100*(later['observations'][-1]['liquidation']['total']/self.cfg.capital-1))
        self.assertEqual(result['verdict'],'Collecting evidence')
        self.assertEqual(verify(s),later['observations'][1]['prior'])

    def test_resume_scoped_to_single_trial(self):
        with TemporaryDirectory() as tmp:
            db=PortfolioStore(Path(tmp)/'book.db')
            s=record(self.base,self.cfg,db,self.stamp)
            w=TrialMonitor(db)
            with patch.object(w,'start') as start:
                w.resume()
                start.assert_not_called()
                w.remember(s,True)
                self.assertFalse(w.enabled(dict(trial_id='other')))
                w.resume()
                start.assert_called_once_with(self.cfg)
                w.disable()
                self.assertFalse(TrialMonitor(db).enabled(s))
                self.assertEqual(w.tick(self.cfg),'Stopped')
            self.assertEqual(db.read(KEY)[0],0)

    def test_one_good_period_cannot_pass_and_verdict_stays_frozen(self):
        def simulate_closes(values):
            s=self.first()
            prior=s['observations'][0]['receipt']
            for i in range(1,254):
                s['curve'].append(dict(drawdown=0.,exposure=.7))
                s['last']=str(i)
                # Deliberately include a loss after the locked final date.
                net=values.get(i,95000.)
                row=dict(session=i,date=str(i),liquidation=dict(total=net,passive=100000.,basket=100000.,core_cash=100000.),
                         prior=prior,ledger=ledger_digest(s),stock_exits=20,account_halt=False,stock_halt=False,
                         fees=1.,order=s['order'],stocks=s['sat']['pending'],rank_result=None)
                prior=row['receipt']=digest(row)
                s['observations'].append(row)
            return report(s)
        bad=simulate_closes({63:98000.,126:97000.,189:96000.,252:120000.})
        self.assertEqual(bad['etf_wins'],1)
        self.assertEqual(bad['verdict'],'ETF consistency check failed')
        good=simulate_closes({63:103000.,126:102000.,189:104000.,252:110000.})
        self.assertEqual(good['etf_wins'],3)
        self.assertAlmostEqual(good['blocks'][1]['total'],100*(102/103-1))
        self.assertEqual(good['verdict'],'Ahead in this sample')
