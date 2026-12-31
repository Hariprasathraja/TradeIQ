"""Post-test attribution and leave-one-stock-out sensitivity. Never tunes the strategy."""
from unittest.mock import patch
from collections import Counter
import json
import pandas as pd
from desk import index_study as s, index_core as engine

REPORT=s.REPORT.with_name('index-core-diagnostic.json')


def explain():
    doc=s.check()
    results=json.loads(s.REPORT.read_bytes())
    result=dict(engine=s.src.digest(s.src.ROOT/'desk/index_diagnostic.py'),source=s.src.digest(s.REPORT),groups={})
    for key,info in results['fresh'].items():
        m,_=s.panel(doc,key)
        w=info['windows']['Full']
        books=w['Staged']['1']['books']
        a,b=(int(m.p.dates.get_loc(w[name])) for name in ('first','last'))
        summary,trades,marks=engine.simulate(m,a,b)
        if summary!=books['Index core']:
            raise ValueError('Inconsistent reconstruction.')
        gates=Counter()
        failures=Counter()
        gross=engine.CAPITAL*engine.POSITION
        hurdle=sum(engine.fee(asset,gross,sell,1) for asset in (engine.CORE,'stock') for sell in (False,True))/gross
        for i,d in enumerate(marks,start=a):
            if not d['review']:
                continue
            gates['reviews']+=1
            for r in m.model.scan(i-1)[:5]:
                gates['shortlist']+=1
                failures.update(k for k,passed in r['checks'].items() if not passed)
                if r['status']=='Eligible':
                    gates['eligible']+=1
                    if min(r['forecast'],r['relative'])>hurdle:
                        gates['cleared_costs']+=1
        pnl={}
        t=pd.DataFrame(trades)
        select=engine.select
        for n,g in t[t.name!=engine.CORE].groupby('name'):
            # Exclude this symbol after normal selection. Do not backfill the slot.
            def omit(*args):
                return [symbol for symbol in select(*args) if symbol!=n]
            with patch.object(engine,'select',side_effect=omit):
                alt=engine.simulate(m,a,b)[0]
            pnl[n]=dict(direct=float(-(g.qty*g.price+g.fees).sum()),without=alt['net'],
                        excess_without=alt['net']-books['Hold ETF']['net'])
        result['groups'][key]=dict(gates=dict(gates),hurdle=hurdle,failed_checks=dict(failures),pnl=pnl)
    return result


if __name__=='__main__':
    r=explain()
    if REPORT.exists():
        if json.loads(REPORT.read_bytes())!=r:
            raise ValueError('Diagnostic replay changed.')
    else:
        s.src.exclusive(REPORT,r)
    for k,g in r['groups'].items():
        print(k,g)
