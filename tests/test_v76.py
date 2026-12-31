import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pandas as pd
from desk import v76 as v, v70_forward as fw, v70_monitor as monitor


class Sources(TestCase):
    d = pd.Timestamp('2026-12-28')
    csv = (b'SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, CLOSE_PRICE, TTL_TRD_QNTY, DELIV_QTY\n'
           b'ABC, EQ, 28-Dec-2026, 10, 10, 11, 9, 10, 100, 50\n')
    dat = (b'Security Wise Delivery Position - Compulsory Rolling Settlement\n10,MTO,28122026,123,0000001\n'
           b'Trade Date <28-DEC-2026>,Settlement Type <N>\n'
           b'Record Type,Sr No,Name of Security,Quantity Traded,Deliverable Quantity,Percent\n20,1,ABC,EQ,100,50,50.0\n')

    def test_three_reports_never_override_provider(self):
        row = {'Symbol':'ABC.NS','NSE volume':100,'Status':'Volume conflict'}
        raw = {'ABC.NS':[10,10,11,9,10,100]}
        cash = v.cash_file(self.csv,self.d,raw)
        delivery = v.delivery_file(self.dat,self.d,raw)
        for key,val,status in [('volume',100,'Confirmed'),('volume',101,'Volume mismatch'),
                               ('volume',100,'Confirmed'),('delivery',49,'Delivery mismatch')]:
            delivery['ABC.NS'][key] = val
            v.corroborate([row],raw,cash,delivery)
            self.assertEqual(row['NSE checks'],status)
            self.assertEqual(row['Status'],'Volume conflict')
        cash['ABC.NS']['prices'][2] += .01
        v.corroborate([row],raw,cash,delivery)
        self.assertEqual(row['NSE checks'],'Price mismatch')
        v.corroborate([row],raw,cash,{})
        self.assertEqual(row['NSE checks'],'Incomplete')

    def test_reject_duplicate_dates_and_quantities(self):
        for blob in [self.csv+self.csv.splitlines()[-1],self.csv.replace(b'28-Dec',b'29-Dec'),
                     self.csv.replace(b'100, 50',b'100, 150'),self.csv.replace(b'100, 50',b'100.1, 50')]:
            with self.assertRaises(ValueError):
                v.cash_file(blob,self.d,{'ABC.NS'})
        for blob in [self.dat.replace(b'28122026',b'28122025'),self.dat.replace(b'0000001',b'0000002'),
                     self.dat.replace(b'28-DEC',b'29-DEC'),self.dat.replace(b'20,1,ABC',b'20,2,ABC')]:
            with self.assertRaises(ValueError):
                v.delivery_file(blob,self.d,{'ABC.NS'})

    def test_changed_archive_not_overwritten(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder/v.CASH.format(self.d).split('/')[-1]
            path.write_bytes(self.csv)
            path.with_suffix('.csv.sha256').write_text('bad')
            with patch.object(v.requests,'get') as get,self.assertRaises(ValueError):
                v.side_source(folder,self.d,v.CASH,v.cash_file,{'ABC.NS'})
            get.assert_not_called()


class Review(TestCase):
    def setUp(self):
        self.x = json.loads(fw.INITIAL.read_text())
        self.dates = pd.to_datetime([fw.START,fw.FIRST,'2026-12-29'])
        self.now = pd.Timestamp('2026-12-28 19:00',tz='Asia/Kolkata')
        self.data = {s:pd.DataFrame([q[-1]]*3,index=self.dates,columns=fw.COLUMNS)
                     for s,q in self.x['history'].items()}
        self.frame = pd.DataFrame([dict(**dict(zip(fw.FIELDS,q[-1])),PrvsClsgPric=q[-1][3],
            ISIN=self.x['ids'][s]) for s,q in self.x['history'].items()],
            index=[s[:-3] for s in self.x['history']])
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.worker = monitor.Observer()

    def primary(self,day):
        return self.frame,dict(date=str(day.date()))

    def side(self,folder,day,url,parser,symbols):
        table = {}
        for s in symbols:
            a,prev = fw.checked(self.frame,s,symbols[s])
            table[s] = dict(volume=int(a[-1]),delivery=5,prices=[prev,*a[:-1]])
        return table,dict(url=url.format(day))

    def test_one_share_blocks_then_recovery_once(self):
        ledger = [self.x]
        def save(path,value):
            ledger.append(value)
        def run(x,data,stamp):
            return fw.advance(x,data,stamp,self.primary)
        capture = v.capture
        def record(*args):
            return capture(*args,folder=self.root,reader=self.primary,source=self.side)
        with patch.object(monitor,'DIR',self.root),patch.object(monitor,'read',side_effect=lambda:ledger[-1]), \
             patch.object(monitor,'enabled',return_value=True),patch.object(monitor,'ist_now',side_effect=lambda:self.now), \
             patch.object(monitor,'historical_many',return_value=(self.data,{})) as fetch, \
             patch.object(monitor,'advance',side_effect=run),patch.object(monitor,'publish',side_effect=save), \
             patch.object(v,'capture',side_effect=record):
            self.data[fw.INDEX].loc[self.dates[1],'Volume'] += 1
            with self.assertRaisesRegex(ValueError,'Conflicting'):
                self.worker.tick(None)
            self.assertEqual(len(ledger),1)
            self.assertEqual(self.x['fills'],[])
            blocked = v.history(self.root)[0]
            self.assertEqual(blocked['outcome'],'Blocked')
            self.assertEqual(blocked['checks'][0]['confirmed'],12)
            self.assertEqual(blocked['checks'][0]['matched'],11)
            self.data[fw.INDEX].loc[self.dates[1],'Volume'] -= 1
            self.now += pd.Timedelta(minutes=15)
            self.assertEqual(self.worker.tick(None),'Recorded '+fw.FIRST)
            self.worker.tick(None)
            self.assertEqual(len(ledger),2)
            fw.verify(ledger[1])
            self.assertEqual(len(ledger[1]['curve']),1)
            self.assertFalse(ledger[1]['curve'][0]['late'])
            self.assertEqual(fetch.call_count,2)
            history = v.history(self.root)
            self.assertEqual([a['outcome'] for a in history],['Recorded','Blocked'])
            self.assertEqual(history[0]['recorded'],ledger[1]['receipt'])
            self.assertEqual(history[1],blocked)

    def test_catchup_keeps_late_flags(self):
        stamp = self.now+pd.Timedelta(days=1)
        new = fw.advance(self.x,self.data,stamp,self.primary)
        path = v.capture(self.x,self.data,stamp,'Recorded',recorded=new['receipt'],
                         folder=self.root,reader=self.primary,source=self.side)
        self.assertEqual([r['late'] for r in new['curve']],[True,False])
        self.assertEqual([a['matched'] for a in v.read(path)['checks']],[12,12])
        self.assertEqual(self.x['curve'],[])

    def test_missing_supplement_and_tampered_history(self):
        def unavailable(*args):
            raise OSError()
        unchanged = deepcopy(self.x)
        path = v.capture(self.x,self.data,self.now,'Blocked','test',
                         folder=self.root,reader=self.primary,source=unavailable)
        self.assertEqual(self.x,unchanged)
        doc = v.read(path)
        self.assertEqual(doc['checks'][0]['confirmed'],0)
        self.assertEqual(doc['checks'][0]['matched'],12)
        doc['reason']='edited'
        path.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            v.history(self.root)

    def test_no_overlap_or_disabled_fetch(self):
        with patch.object(monitor,'historical_many') as fetch:
            with self.worker.review_lock:
                self.assertIn('already running',self.worker.tick(None))
            with patch.object(monitor,'enabled',return_value=False):
                self.assertEqual(self.worker.tick(None),'Paused')
            fetch.assert_not_called()

    def test_quote_log_failure_cannot_unlock(self):
        self.data[fw.INDEX].loc[self.dates[1],'Volume'] -= 1
        with patch.object(monitor,'read',return_value=self.x),patch.object(monitor,'enabled',return_value=True), \
             patch.object(monitor,'ist_now',return_value=self.now),patch.object(monitor,'publish') as save, \
             patch.object(monitor,'historical_many',return_value=(self.data,{})), \
             patch.object(monitor,'advance',side_effect=lambda x,d,t:fw.advance(x,d,t,self.primary)), \
             patch.object(v,'capture',side_effect=OSError()):
            with self.assertRaisesRegex(ValueError,'Conflicting'):
                self.worker.tick(None)
            save.assert_not_called()
            self.assertIn('unavailable',self.worker.audit_error)

    def test_streamlit_test_runtime_must_not_start_live_checks(self):
        from streamlit.runtime import Runtime
        with patch.object(Runtime,'exists',return_value=True),patch.object(Runtime,'instance',return_value=MagicMock(spec=Runtime)), \
             patch.object(self.worker,'start') as start,patch.object(monitor,'read') as read:
            self.worker.resume()
            start.assert_not_called()
            read.assert_not_called()

    def test_dashboard_runtime_resumes_enabled_observer(self):
        from streamlit.runtime import Runtime
        with patch.object(Runtime,'exists',return_value=True),patch.object(Runtime,'instance',return_value=object.__new__(Runtime)), \
             patch.object(self.worker,'start') as start,patch.object(monitor,'read',return_value=self.x), \
             patch.object(monitor,'enabled',return_value=True):
            self.worker.resume()
            start.assert_called_once_with(None)
