from unittest import TestCase
import json
import pandas as pd
from streamlit.testing.v1 import AppTest
from desk import core_view as view,core_stock as model,core_study as study,core_inputs as data,core_audit as audit


class Hybrid(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new,cls.audit=view.read()

    def test_bands_stops_fees(self):
        self.assertTrue(model.target_mode(96,100,False))
        self.assertTrue(model.target_mode(102,100,True))
        self.assertFalse(model.target_mode(104,100,True))
        self.assertEqual(model.exit_price(80,70,90),80)
        self.assertEqual(model.exit_price(100,90,95),95)
        self.assertIsNone(model.exit_price(100,98,95))
        self.assertGreater(model.fee('s',10000,True,1),model.fee('ETF',10000,True,1))
        self.assertEqual(model.fee('s',3000,False,2),2*model.fee('s',3000,False,1))

    def test_prior_dates_and_separate_baskets(self):
        doc=study.check()
        used=set()
        for key,p in self.new.items():
            self.assertEqual(len(p['basket']),32)
            self.assertFalse(used.intersection(p['basket']))
            used.update(p['basket'])
            self.assertGreaterEqual(p['sessions']/p['calendar'],.97)
            for n in [*p['basket'],p['fund']]:
                self.assertGreater(doc['earliest'].get(n,'9999'),str(p['end'])+'-12-31')

    def test_reconciliation(self):
        x=json.loads(data.OUTPUT.read_bytes())
        for suffix in ['daily','trades']:
            path=data.OUTPUT.with_name('core-stock-'+suffix+'.csv')
            self.assertEqual(x[suffix],data.digest(path))
        trades=pd.read_csv(path)
        self.assertTrue((trades.signal<trades.day).all())
        for (panel,mode,scale),f in trades.groupby(['panel','mode','cost']):
            self.assertTrue((f.groupby('name').qty.sum()==0).all())
            r=self.new[panel]['windows']['Full'][str(scale)]['books'][mode]
            self.assertAlmostEqual(r['fees'],f.fees.sum())
            self.assertAlmostEqual(r['net'],-(f.price*f.qty+f.fees).sum()/model.CAPITAL)

    def test_fair_control(self):
        rows=view.results(self.new,self.audit,'Staged','1')
        self.assertEqual(view.counts(rows,'Hold ETF'),(17,12,1,14,0))
        for key,p in rows.items():
            x=p['Full']['books']
            self.assertEqual(x['Hybrid'],self.new[key]['windows']['Full']['1']['books']['Hybrid'])
            self.assertLess(x['Hold ETF']['idle'],500)
            self.assertGreater(x['Hold ETF']['funding_days'],1)
            self.assertLess(x['Hybrid']['net'],x['Hold ETF']['net'])

    def test_past_only(self):
        m,d=study.panel(study.check(),'Later')
        a=m.p.dates.get_loc('2017-01-02')
        b=a+245
        earlier=model.run(m,a,b,'Hybrid',1)
        p=m.p
        frames={n:pd.DataFrame({field:values[:b+1,j] for field,values in
                    zip(data.COLUMNS,[p.o,p.h,p.l,p.c,p.v])},index=p.dates[:b+1])
                for j,n in enumerate(p.names)}
        m.p=study.Panel(frames,p.sectors)
        m.model=study.Signals(m.p)
        for field in ('close','op','ma','liq','gaps'):
            setattr(m,field,getattr(m,field)[:b+1])
        self.assertEqual(earlier,model.run(m,a,b,'Hybrid',1))

    def test_view(self):
        app=AppTest.from_string('from desk.core_view import show\nshow()',default_timeout=30).run()
        self.assertFalse(app.exception,list(app.exception))
        self.assertEqual(len(app.dataframe),2)
        app.selectbox(key='hyb_case').select('Original one-day cap').run()
        self.assertTrue(app.warning)
        app.checkbox(key='hyb_scale').check().run()
        self.assertFalse(app.exception,list(app.exception))
