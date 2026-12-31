from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import numpy as np
import pandas as pd
from desk import stock_trial as t, stock_study as study, stock_account as book, stock_protocol as spec


def small():
    price = np.full((48,2),100.)
    p = SimpleNamespace(names=['A.NS','B.NS'],o=price.copy(),h=price+1,l=price-1,c=price.copy(),v=price*10000,
                        dates=pd.bdate_range('2026-12-30',periods=len(price)))
    return SimpleNamespace(p=p,op=price[:,0],close=price[:,0],data_id='fixture')


def order():
    return dict(symbol='A.NS', low=99,high=101,stop=95,target=116,qty=3,
                signal='2026-12-30',sector='Industry')


class StockEvaluation(TestCase):
    def test_skip_or_stop(self):
        for opening,valid in [(110,True),(100,False),(100,True)]:
            m,s = small(),book.initial()
            s['pending'] = [order()]
            m.p.o[1,0] = opening
            m.p.h[1,0],m.p.l[1,0] = 130,90
            row = book.step(m,1,s,valid=valid)
            if opening==100 and valid:
                self.assertEqual(s['fills'][0]['reason'],'Stop')
                self.assertEqual(s['fills'][0]['exit'],95)
                self.assertAlmostEqual(row['values']['strategy'],book.CASH-15-row['fees']['strategy'])
            else:
                self.assertEqual(s['misses'],1)
                self.assertEqual(row['values']['strategy'],book.CASH)

    def test_exits_and_benchmark_costs(self):
        for case in ('Time','Gap','Target'):
            m,s = small(),book.initial()
            s['pending'] = [order()]
            if case=='Gap':
                m.p.o[2,0]=80
            if case=='Target':
                m.p.h[2,0]=120
            for i in range(1,44):
                r = book.step(m,i,s,final=i==43)
            h, = s['fills']
            self.assertEqual(h['reason'],case)
            self.assertEqual(h['age'],42 if case=='Time' else 2)
            self.assertEqual(h['exit'],{'Time':100,'Target':116,'Gap':80}[case])
            for key in ['basket','fund']:
                self.assertGreater(r['fees'][key],0)
                self.assertAlmostEqual(book.CASH-r['values'][key],r['fees'][key])
            self.assertAlmostEqual(h['pnl'],s['cash']-book.CASH)

    def test_trial_integrity_and_missed_date(self):
        m = small()
        first,pin = t.locked()
        def add(i,prior):
            market = deepcopy(m)
            market.p.dates = m.p.dates[:i+1]
            stamp = market.p.dates[-1].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=18)
            return t.advance(market,prior,stamp,first,pin,{})
        with patch.object(book,'reserve') as reserve:
            r0 = add(0,None)
            self.assertFalse(r0['daily'])
            r2 = add(2,r0)
            self.assertEqual(reserve.call_count,2)
            self.assertEqual([x['late'] for x in r2['daily']],[True,False])
            with self.assertRaises(ValueError):
                add(2,r2)
        with TemporaryDirectory() as folder:
            for row in (r0,r2):
                path = Path(folder)/('close-'+row['day']+'.json')
                path.write_bytes(t.encode(row))
            self.assertEqual(len(t.read(Path(folder))),2)
            r2['state']['cash']+=100
            path.write_bytes(t.encode(r2))
            with self.assertRaises(ValueError):
                t.read(Path(folder))

    def test_adjustment(self):
        m = small()
        s = book.initial()
        s.update(holdings={'A.NS':dict(order(),entry=100)},mark=[110,100])
        t.adjust(m.p,s,0)
        h = s['holdings']['A.NS']
        self.assertAlmostEqual(h['target']*h['qty'],116*3)
        self.assertAlmostEqual(h['stop']*h['qty'],95*3)
        s['mark']=[200,100]
        with self.assertRaises(ValueError):
            t.adjust(m.p,s,0)

    def test_starts_from_initial_cash(self):
        self.assertAlmostEqual(study.metric([90000,95000],0)['drawdown'],.10)
        self.assertEqual(t.collect(lambda:False),'Paused with paper reviews.')

    def test_prior_only_scan(self):
        _,m,_ = next(study.datasets())
        p = m.p
        i = p.dates.get_loc(pd.Timestamp('2010-07-01'))
        # Independently rebuild signals with all future bars removed.
        arrays = {s:pd.DataFrame({field:values[:i+1,j] for field,values in
                  zip(spec.COLUMNS,[p.o,p.h,p.l,p.c,p.v])},index=p.dates[:i+1])
                  for j,s in enumerate(p.names)}
        subset = study.Signals(study.Panel(arrays,p.sectors))
        a,b = subset.scan(i),m.model.scan(i)
        self.assertEqual([r['symbol'] for r in a],[r['symbol'] for r in b])
        np.testing.assert_allclose([r['forecast'] for r in a],[r['forecast'] for r in b])
        self.assertTrue(all(r['through']<'2010-07-01' for r in b))

    def test_saved_results(self):
        t.locked()
        report = json.loads(spec.RESULT.read_bytes())
        self.assertEqual(report['inputs'],spec.digest(spec.SEAL))
        for name in ['daily','trades']:
            self.assertEqual(report[name],spec.digest(spec.RESULT.with_name('stock-validation-'+name+'.csv')))
        f = report['panels']['Fresh']
        self.assertEqual(len(f['names']),32)
        self.assertFalse(set(f['names'])&set(spec.registered()['current']))
        for mode in ['flat','continuous']:
            r = f[mode]['Full']
            self.assertAlmostEqual(r['gross']-r['base']['strategy']['cost'],r['base']['strategy']['end']-book.CASH)
            self.assertFalse(r['base']['pass'])
            self.assertLess(r['stress']['strategy']['net'],r['base']['strategy']['net'])
            self.assertNotIn('fund',r['base'])
