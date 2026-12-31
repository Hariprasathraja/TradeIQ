from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from desk import v78 as r


class Recovery(TestCase):
    def setUp(self):
        self.s = 'NIFTYBEES.NS'
        self.days = ['2026-12-17','2026-12-18','2026-12-21','2026-12-22','2026-12-23']
        self.bars = {d:{self.s:[100+i,100+i,102+i,99+i,101+i,500]} for i,d in enumerate(self.days)}
        self.quotes = {self.s:{d:self.bars[d][self.s][1:] for d in self.days}}

    def hide(self,*idx):
        for i in idx:
            del self.quotes[self.s][self.days[i]]

    def evaluate(self,**kw):
        return r.recover(self.days,self.bars,self.quotes,**kw)

    def test_late_only_no_lookahead(self):
        self.hide(1,2)
        original = deepcopy(self.quotes)
        self.assertFalse(r.recover(self.days[:3],self.bars,self.quotes))
        fixed = self.evaluate()
        self.assertEqual([a['date'] for a in fixed],self.days[1:3])
        self.assertTrue(all(a['late'] and a['available']==self.days[3] for a in fixed))
        self.assertEqual(self.quotes,original)
        stamps = {d:d for d in self.days}
        stamps[self.days[1]] = self.days[-1]
        self.assertEqual(self.evaluate(stamps=stamps)[0]['available'],self.days[-1])

    def test_absent_boundaries_and_long_gap(self):
        self.hide(1,2,3)
        self.assertEqual(self.evaluate(),[])
        self.hide(4)
        self.assertEqual(self.evaluate(),[])

    def test_missing_calendar_day_and_duplicate(self):
        for dates in [self.days[:2]+self.days[3:],self.days+[self.days[-1]]]:
            with self.assertRaises(ValueError):
                r.recover(dates,self.bars,self.quotes)

    def test_conflicting_or_invalid_anchors(self):
        self.hide(1)
        for value in (None,[],[100,102,99,101,0],[100,102,99,101,0.5],
                      [100,102,99,101.01,500],[100,float('nan'),99,101,500]):
            self.quotes[self.s][self.days[0]]=value
            self.assertFalse(self.evaluate())

    def test_no_repair_of_partial_or_stock(self):
        self.quotes[self.s][self.days[1]] = None
        self.assertFalse(self.evaluate())
        self.hide(1)
        self.assertFalse(r.recover(self.days,self.bars,{'KDDL.NS':self.quotes[self.s]}))

    def test_broken_chain_and_missing_source(self):
        self.hide(1,2)
        self.bars[self.days[2]][self.s][0] += .01
        self.assertFalse(self.evaluate())
        del self.bars[self.days[2]]
        self.assertFalse(self.evaluate())

    def test_later_contradiction(self):
        self.hide(1,2)
        key = (self.s,self.days[1])
        self.assertFalse(self.evaluate(revisions={key:[[100,105,98,101,20]]}))

    def test_forward_uses_captured_inputs_only(self):
        dates = ['2026-12-28','2026-12-29','2026-12-30']
        first = r.v.verified(r.v.ROOT/'sample.json')['provider'][self.s][dates[0]]
        bars = {d:{self.s:[first[3],*first]} for d in dates}
        docs = [dict(check=dict(day=d,sources={}),stamp=d+'T18:00:00+05:30',
                     provider={s:({} if s==self.s and i==1 else {d:first}) for s in r.ETFS})
                for i,d in enumerate(dates) if i]
        def exchange(day,*args):
            return bars[r.token(day)],{}
        with patch.object(r.v77_monitor,'records',return_value=docs[:1]) as records, \
             patch.object(r,'exchange',side_effect=exchange),patch.object(r.v.fw,'historical_many') as fetch:
            self.assertEqual(r.forward(),([(self.s,dates[1])],[]))
            records.return_value = docs
            _,found = r.forward()
            self.assertEqual(len(found),1)
            self.assertEqual(found[0]['available'],docs[-1]['stamp'])
            self.assertTrue(found[0]['late'])
            fetch.assert_not_called()


class Evidence(TestCase):
    def test_replay_and_isolation(self):
        doc = r.read(r.REPORT)
        original = r.v.verified(r.v.REPORT)
        with patch('requests.get',side_effect=AssertionError('unexpected network')):
            actual = r.study()
        self.assertEqual({k:doc[k] for k in actual},actual)
        self.assertEqual(original,r.v.verified(r.v.REPORT))
        self.assertEqual(sum(a['before']==12 for a in actual['sessions']),7)
        self.assertEqual(sum(a['after']==12 for a in actual['sessions']),10)
        self.assertEqual(sum(a['prior'] for a in actual['sessions']),2)
        self.assertEqual(len(actual['found']),4)
        self.assertTrue(all(a['mirror'] for a in actual['found']))
        self.assertEqual(len(actual['cases']),38)
        self.assertEqual(sum(a['matched'] for a in actual['cases']),56)
        self.assertEqual(sum(a['volume'] for a in actual['cases']),56)

    def test_holdout_cannot_affect_inference(self):
        sample = r.read(r.ROOT/'sample.json')['provider']
        s = 'GOLDBEES.NS'
        market = {r.token(d):{s:[100,100,101,99,100,200]} for d in r.DAYS}
        for d in market:
            sample[s][d] = [100,101,99,100,200]
        sample[s][r.token(r.DAYS[1])][3]=104
        case = next(a for a in r.challenge(market,sample) if a['symbol']==s)
        self.assertEqual(case['recovered'],1)
        self.assertFalse(case['passed'])

    def test_dashboard(self):
        with patch('desk.v52_ui.worker'),patch('desk.v60_view.worker'), \
             patch('requests.get',side_effect=AssertionError('unexpected network')):
            page = AppTest.from_file(str(r.v.fw.ROOT/'main.py'),default_timeout=35)
            page.query_params['study']='v78'
            page.run()
            self.assertFalse(page.exception,list(page.exception))
            self.assertFalse(page.error,list(page.error))
            self.assertEqual(page.radio(key='desk_study').value,'V7.8 ETF recovery')
            self.assertEqual([len(a.value) for a in page.dataframe],[4,10,38])
            self.assertTrue(all(page.dataframe[0].value.Timing=='Late'))
